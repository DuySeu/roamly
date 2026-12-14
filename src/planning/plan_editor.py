"""Turn one chat message into a validated edit of the trip plan."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from core.prompts import plan_editor_prompt
from db.repositories.messages import MessageRow
from domain.plan import Plan, PlanItem
from domain.plan_edit import EditRejected, EditScope, PlanEdit, apply_edit
from domain.plan_rules import check_plan
from domain.trip_request import TripRequest
from models.model_router import CallContext, JsonResult, ModelRouter, call_json, compact_schema
from orchestration.state_manager import message_for_model

HISTORY_MESSAGES = 10
# Fields set by code that the model must not see in the schema
HIDDEN_FIELDS = {"PlanItem": {"option_id"}}
LANGUAGE_NAMES = {"en": "English", "vi": "Vietnamese"}


# An amount without trailing zeros, such as 350 or 12.5
def _amount(value: Decimal) -> str:
    return format(value.normalize(), "f")


# One line for a priced thing: "350 THB source#7" or "0 VND estimate"
def _price(amount: Decimal, currency: str, basis: str, source_id: int | None) -> str:
    cited = f"source#{source_id}" if basis == "source" and source_id is not None else basis
    return f"{_amount(amount)} {currency} {cited}"


# One line for an itinerary item
def _item_line(item: PlanItem) -> str:
    times = f"{item.start_time or '--:--'}-{item.end_time or '--:--'}"
    where = f" @ {item.location}" if item.location else ""
    link = f" [option {item.option_id}]" if item.option_id else ""
    price = _price(item.price_per_person, item.price_currency, item.price_basis, item.source_id)
    return (
        f"  {item.id} {times} [{item.category}] {item.title}{where} | {price} | {item.status}{link}"
    )


# The currencies line: VND, and the local one with its rate
def _currencies_line(plan: Plan) -> str:
    local = plan.currencies.local
    if not local:
        return "currencies: VND"
    return f"currencies: VND, local {local} (1 {local} = {plan.currencies.local_to_home_rate} VND)"


# One line per checklist entry, with its id
def _checklist_lines(plan: Plan) -> list[str]:
    return [
        f"  {c.id} [{'x' if c.done else ' '}] {c.label} "
        f"({c.category}, {_amount(c.price_per_person)} {c.price_currency})"
        for c in plan.checklist
    ]


# The part of the plan an edit may touch: its days in full with ids, the other days as titles only
# so nothing is repeated, and the tickets and stay the days are planned around
def compact_days(plan: Plan, scope: EditScope) -> str:
    lines = [_currencies_line(plan), "days you may change:"]
    for day in plan.days:
        if day.date not in scope.days:
            continue
        lines.append(f"day {day.date.isoformat()}: {day.theme}")
        if day.weather:
            w = day.weather
            lines.append(f"  weather: {w.summary}, {w.temp_min_c:g} to {w.temp_max_c:g} C")
        lines += [_item_line(item) for item in day.items] or ["  (empty)"]
    lines.append("other days, for context only:")
    lines += [
        f"  {day.date.isoformat()}: {', '.join(i.title for i in day.items) or '(empty)'}"
        for day in plan.days
        if day.date not in scope.days
    ]
    lines += [
        f"{o.leg}: {o.mode}, {o.summary}, depart {o.depart}"
        for o in plan.transport_options
        if o.chosen
    ]
    lines += [f"stay: {a.name} ({a.area})" for a in plan.accommodation if a.chosen]
    if scope.checklist:
        lines += ["checklist:", *_checklist_lines(plan)]
    return "\n".join(lines)


# The plan as text, one line per item, option, stay and checklist entry, each with its id
def compact_plan(plan: Plan) -> str:
    lines = [f"title: {plan.title}", _currencies_line(plan)]
    for day in plan.days:
        lines.append(f"day {day.date.isoformat()}: {day.theme}")
        lines += [_item_line(item) for item in day.items]
    lines.append("transport options:")
    for o in plan.transport_options:
        price = _price(o.price_per_person, o.price_currency, o.price_basis, o.source_id)
        mark = " chosen" if o.chosen else ""
        lines.append(f"  {o.id} {o.leg} {o.mode}{mark}: {o.summary} | depart {o.depart} | {price}")
    lines.append("accommodation:")
    for a in plan.accommodation:
        price = _price(a.price_per_night, a.price_currency, a.price_basis, a.source_id)
        mark = " chosen" if a.chosen else ""
        lines.append(
            f"  {a.id}{mark}: {a.name} ({a.area}) {a.check_in.isoformat()} to "
            f"{a.check_out.isoformat()} | {price} per night x {a.rooms} rooms"
        )
    lines += ["checklist:", *_checklist_lines(plan), "tips:"]
    lines += [f"  {tip}" for tip in plan.tips]
    return "\n".join(lines)


# The budget as the visitor gave it; none when the planner suggested it
def _budget(request: TripRequest) -> str:
    if request.budget_amount is None:
        return "none given"
    return f"{_amount(request.budget_amount)} VND {request.budget_scope}"


# The trip request as short lines for the prompt
def _request_text(request: TripRequest) -> str:
    return (
        f"destination: {request.destination.name} ({request.destination.country_code})\n"
        f"origin: {request.origin}\n"
        f"dates: {request.start_date.isoformat()} to {request.end_date.isoformat()}\n"
        f"travelers: {request.travelers}\n"
        f"styles: {', '.join(request.travel_styles)}\n"
        f"budget: {_budget(request)}\n"
        f"language: {request.language}"
    )


# Ask for an edit of the days in scope; it is applied to a copy and rule-checked, and a bad one gets one repair round
def propose_edit(
    router: ModelRouter,
    request: TripRequest,
    plan: Plan,
    scope: EditScope,
    history: Sequence[MessageRow],
    message: str,
    ctx: CallContext,
) -> JsonResult[PlanEdit]:
    system = plan_editor_prompt.format(
        language=LANGUAGE_NAMES[request.language],
        schema=compact_schema(PlanEdit, HIDDEN_FIELDS),
    )
    turns = "\n".join(f"{m.role}: {message_for_model(m)}" for m in history[-HISTORY_MESSAGES:])
    parts = [
        f"<trip>\n{_request_text(request)}\n</trip>",
        f"<plan>\n{compact_days(plan, scope)}\n</plan>",
        f"<conversation>\n{turns}\n</conversation>" if turns else "",
        f"<request>\n{message}\n</request>",
    ]
    content = "\n\n".join(p for p in parts if p)

    # Edit errors, or the rule errors of the edited plan
    def check(edit: PlanEdit) -> list[str]:
        try:
            result = apply_edit(plan, edit, request, scope)
        except EditRejected as rejected:
            return rejected.errors
        # Source ids are cleaned by check_plan, not errors, so an empty set is enough here
        return check_plan(result.plan, request, frozenset()).errors

    return call_json(
        router,
        "edit_plan",
        system,
        [{"role": "user", "content": content}],
        PlanEdit,
        check,
        ctx,
        HIDDEN_FIELDS,
    )
