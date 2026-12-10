"""Write a trip plan from the request and the research, then check it in code."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from pydantic import field_validator

from core.exceptions import InvalidLLMOutput, LLMUnavailable
from core.prompts import budget_cut_prompt, planner_prompt
from domain.budget import over_budget_vnd, total_cost_vnd
from domain.currency import Currencies
from domain.fixed_choices import fixed_stay, fixed_transport_options
from domain.plan import (
    MAX_TIP_CHARS,
    MAX_TIPS,
    Accommodation,
    Plan,
    PlanItem,
    PlanWarning,
    TransportOption,
    assign_ids,
    transport_item,
)
from domain.plan_rules import RuleResult, check_plan
from domain.trip_request import LegChoice, TripRequest, budget_total_vnd
from models.model_router import CallContext, ModelRouter, call_json, compact_schema
from planning.plan_editor import LANGUAGE_NAMES, compact_plan
from research.research_service import ResearchBundle

logger = logging.getLogger(__name__)

# Fields set by code that the model must not see in the schema
HIDDEN_FIELDS = {
    "Plan": {"currencies", "warnings"},
    "Day": {"weather"},
    "PlanItem": {"id", "option_id"},
    "TransportOption": {"id"},
    "Accommodation": {"id"},
    "ChecklistItem": {"id"},
}


# What the model writes: a plan without the parts that code sets from research
class DraftPlan(Plan):
    currencies: Currencies = Currencies()

    # Tips are an optional extra, so a long or extra tip is trimmed rather than failing the plan
    @field_validator("tips", mode="before")
    @classmethod
    def _trim_tips(cls, value: object) -> object:
        if not isinstance(value, list | tuple):
            return value
        kept = [t.strip()[:MAX_TIP_CHARS] for t in value if isinstance(t, str) and t.strip()]
        return kept[:MAX_TIPS]


# The checked plan with the model that wrote it, its cost and whether it is over the budget
@dataclass(frozen=True)
class GeneratedPlan:
    plan: Plan
    model_id: str
    total_cost_vnd: Decimal
    over_budget: bool


# A whole number of VND for a message
def _vnd(amount: Decimal) -> str:
    return f"{amount:,.0f}"


# Source text as data: angle brackets are replaced so it cannot close or open a tag
def _data(text: str | None) -> str:
    return (text or "").replace("<", "(").replace(">", ")").strip()


# A visitor's price for a line of <trip>
def _price_text(price: Decimal | None) -> str:
    return "price unknown" if price is None else f"{_vnd(price)} VND"


# The transport line of <trip>: what the visitor fixed, or a free choice
def _transport_line(request: TripRequest) -> str:
    transport = request.transport
    if transport is None:
        return "transport: choose exactly one option per leg"

    def leg(name: str, choice: LegChoice) -> str:
        return (
            f"{name} {choice.mode} departs {choice.depart_time or 'time unknown'}, "
            f"{_price_text(choice.price_per_person)}"
        )

    return (
        "transport: fixed by the visitor, do not write outbound or return options of your own "
        "except one per leg carrying your price estimate; "
        f"{leg('outbound', transport.outbound)}; {leg('return', transport.return_)}; "
        f"getting around: {transport.local_mode}"
    )


# The stay line of <trip>: none on a same-day trip, the visitor's hotel, or a free choice
def _stay_line(request: TripRequest) -> str:
    if request.start_date == request.end_date:
        return "stay: none, same-day trip"
    if request.stay is None:
        return "stay: choose one"
    return (
        f"stay: fixed by the visitor: {_data(request.stay.text)}, "
        f"{_price_text(request.stay.price_per_night)} per night; "
        "write one stay with your price estimate"
    )


# The user message: request, money rules, weather, numbered sources and the earlier plan
def _prompt_content(request: TripRequest, research: ResearchBundle, previous: Plan | None) -> str:
    local = research.currencies.local
    if local:
        currency = (
            f"Prices are in VND or {local}. 1 {local} = {research.currencies.local_to_home_rate} "
            f"VND on {research.currencies.rate_date}. Flights from Vietnam are usually quoted "
            f"in VND, things at the destination in {local}."
        )
    else:
        currency = "The trip is inside Vietnam. Every price is in VND."
    trip = (
        f"destination: {request.destination.name} ({request.destination.country_code})\n"
        f"origin: {request.origin}\n"
        f"dates: {request.start_date.isoformat()} to {request.end_date.isoformat()}\n"
        f"travelers: {request.travelers}\n"
        f"travel styles: {', '.join(request.travel_styles)}\n"
    )
    budget = budget_total_vnd(request)
    if budget is None or request.budget_amount is None or request.budget_scope is None:
        trip += "budget: none given, suggest one"
    else:
        trip += (
            f"budget: {_vnd(budget)} VND for the whole group, "
            f"{request.budget_scope.replace('_', ' ')} amount {_vnd(request.budget_amount)} VND"
        )
    trip += f"\n{_transport_line(request)}\n{_stay_line(request)}"
    if request.notes:
        trip += f"\nnotes from the visitor: {_data(request.notes)}"
    weather = "\n".join(
        f"{day.isoformat()}: {w.summary}, {w.temp_min_c:g} to {w.temp_max_c:g} C, "
        f"rain {w.precip_mm:g} mm ({w.basis})"
        for day, w in sorted(research.weather.items())
    )
    sources = "\n".join(
        f'<source id="{s.id}" kind="{s.kind}" title="{_data(s.title)}" url="{_data(s.url)}">'
        f"{_data(s.snippet)}</source>"
        for s in research.sources
    )
    parts = [
        f"<trip>\n{trip}\n</trip>",
        f"<currency>\n{currency}\n</currency>",
        f"<weather>\n{weather or 'none'}\n</weather>",
        f"<sources>\n{sources or 'none'}\n</sources>",
    ]
    if previous is not None:
        parts.append(f"<previous_plan>\n{_data(compact_plan(previous))}\n</previous_plan>")
    return "\n\n".join(parts)


# Put an item among a day's items by start time; one without a time goes first or last
def _place(items: tuple[PlanItem, ...], item: PlanItem, first: bool) -> tuple[PlanItem, ...]:
    if item.start_time is None:
        return (item, *items) if first else (*items, item)
    for pos, other in enumerate(items):
        if other.start_time is not None and other.start_time > item.start_time:
            return (*items[:pos], item, *items[pos:])
    return (*items, item)


# The model's draft as a full plan: ids, currencies and weather set by code, the visitor's fixed
# transport and stay put over the model's, linked transport items added
def _assemble(draft: DraftPlan, request: TripRequest, research: ResearchBundle) -> Plan:
    # Only the visitor's own price is "visitor"; the model's claim of one is an estimate
    def demote[T: PlanItem | TransportOption | Accommodation](part: T) -> T:
        if part.price_basis == "visitor":
            return part.model_copy(update={"price_basis": "estimate"})  # type: ignore[return-value]
        return part

    draft = draft.model_copy(
        update={
            "transport_options": tuple(demote(o) for o in draft.transport_options),
            "accommodation": tuple(demote(a) for a in draft.accommodation),
            "days": tuple(
                d.model_copy(update={"items": tuple(demote(i) for i in d.items)})
                for d in draft.days
            ),
        }
    )
    options = draft.transport_options
    if request.transport is not None:
        options = fixed_transport_options(request, {o.leg: o for o in options})
    stays = draft.accommodation
    if request.stay is not None:
        estimate = next((a for a in stays if a.chosen), stays[0] if stays else None)
        stays = tuple(s for s in (fixed_stay(request, estimate),) if s is not None)
    days = tuple(
        day.model_copy(
            update={
                "weather": research.weather.get(day.date),
                "items": tuple(
                    i.model_copy(update={"id": "", "option_id": None}) for i in day.items
                ),
            }
        )
        for day in draft.days
    )
    plan = Plan(**dict(draft)).model_copy(
        update={
            "currencies": research.currencies,
            "days": days,
            "transport_options": tuple(o.model_copy(update={"id": ""}) for o in options),
            "accommodation": tuple(a.model_copy(update={"id": ""}) for a in stays),
            "checklist": tuple(c.model_copy(update={"id": ""}) for c in draft.checklist),
            "warnings": (),
            # Tips only stand on a tips search; without one the model's tips are its own memory
            "tips": draft.tips if any(s.kind == "tips" for s in research.sources) else (),
        }
    )
    plan = assign_ids(plan)

    # Every leg with exactly one chosen option gets that option's item; others are rule errors
    days_list = list(plan.days)
    for leg, when in (("outbound", request.start_date), ("return", request.end_date)):
        chosen: list[TransportOption] = [
            o for o in plan.transport_options if o.leg == leg and o.chosen
        ]
        index = next((n for n, d in enumerate(days_list) if d.date == when), None)
        if len(chosen) == 1 and index is not None:
            items = _place(
                days_list[index].items, transport_item(chosen[0], when), leg == "outbound"
            )
            days_list[index] = days_list[index].model_copy(update={"items": items})
    return assign_ids(plan.model_copy(update={"days": tuple(days_list)}))


# A warning for every research kind that returned nothing; tips have no prices or names, and an
# empty tips list already shows on the plan
def _missing_research(research: ResearchBundle) -> tuple[PlanWarning, ...]:
    return tuple(
        PlanWarning(
            code="missing_research",
            message=f"No web research was found for {kind}; its prices and names are estimates.",
        )
        for kind in research.failed_kinds
        if kind != "tips"
    )


# Plan the trip: one call, plus one to cut the cost when the plan is over the budget
def generate_plan(
    router: ModelRouter,
    request: TripRequest,
    research: ResearchBundle,
    previous: Plan | None,
    ctx: CallContext,
) -> GeneratedPlan:
    known_ids = frozenset(s.id for s in research.sources)
    system = planner_prompt.format(
        language=LANGUAGE_NAMES[request.language],
        schema=compact_schema(DraftPlan, HIDDEN_FIELDS),
    )
    first_message = {"role": "user", "content": _prompt_content(request, research, previous)}

    # The assembled draft checked as a new plan: one option per leg and one stay
    def checked(draft: DraftPlan) -> RuleResult:
        return check_plan(
            _assemble(draft, request, research), request, known_ids, strict_counts=True
        )

    # The rule errors of the assembled plan, so the model sees them as it would see the final plan
    def check(draft: DraftPlan) -> list[str]:
        return checked(draft).errors

    result = call_json(
        router, "generate_plan", system, [first_message], DraftPlan, check, ctx, HIDDEN_FIELDS
    )
    plan = checked(result.value).plan
    model_id = result.model_id

    budget = budget_total_vnd(request)
    over = over_budget_vnd(plan, request)
    if budget is not None and over > 0:
        total = total_cost_vnd(plan, request.travelers)
        cut_message = budget_cut_prompt.format(
            total=_vnd(total),
            travelers=request.travelers,
            budget=_vnd(budget),
            over=_vnd(over),
        )
        messages = [
            first_message,
            {"role": "assistant", "content": result.value.model_dump_json(exclude_defaults=True)},
            {"role": "user", "content": cut_message},
        ]
        try:
            cut = call_json(
                router, "generate_plan", system, messages, DraftPlan, check, ctx, HIDDEN_FIELDS
            )
        except (InvalidLLMOutput, LLMUnavailable) as exc:
            logger.warning("budget cut failed, keeping the first plan: %s", exc)
        else:
            # A cut answer that leaves the tips out keeps the first answer's
            draft = (
                cut.value
                if cut.value.tips
                else cut.value.model_copy(update={"tips": result.value.tips})
            )
            plan = checked(draft).plan
            model_id = cut.model_id
            over = over_budget_vnd(plan, request)

    warnings = _missing_research(research)
    if budget is not None and over > 0:
        warnings += (
            PlanWarning(
                code="over_budget",
                message=f"The plan is {_vnd(over)} VND over the budget of {_vnd(budget)} VND.",
            ),
        )
    plan = plan.model_copy(update={"warnings": warnings})
    return GeneratedPlan(plan, model_id, total_cost_vnd(plan, request.travelers), over > 0)
