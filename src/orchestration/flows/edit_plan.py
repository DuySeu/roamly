"""The edit_plan flow: run the functions the orchestrator called on the open trip.

Travelers, transport, stay and dates are changed by code and saved by SQL. Only the itinerary and the
checklist need a model, which may touch just the days it was asked for. A new origin or language
queues a re-plan of the whole trip."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from core.exceptions import (
    Conflict,
    EditRejected,
    InvalidLLMOutput,
    LLMBudgetExceeded,
    LLMUnavailable,
    QuotaExhausted,
    ResearchFailed,
)
from db.repositories import jobs
from db.repositories.trip_edits import save_edit
from domain.budget import over_budget_vnd, total_cost_vnd
from domain.plan import Leg, Plan, PlanWarning, TimeOfDay
from domain.plan_edit import Change, EditScope, apply_edit, find_day
from domain.plan_rules import check_plan
from domain.trip_edits import (
    EditRefused,
    TripEdit,
    dates_of,
    dates_without_weather,
    remove_days,
    replan_request,
    set_dates,
    set_stay,
    set_transport,
    set_travelers,
    start_edit,
    synced_request,
    with_weather,
)
from domain.trip_request import (
    Language,
    PlaceText,
    TransportMode,
    TripRequest,
    budget_total_vnd,
    today_in_vietnam,
)
from models.model_router import CallContext
from orchestration.edit_replies import (
    ASK_WHAT,
    CANNOT_APPLY,
    NOTHING_CHANGED,
    OPEN_TRIP,
    edit_reply,
    refusal,
    without_ids,
)
from orchestration.events import ChatEvent, progress_event, token_events
from orchestration.prompt_text import localized
from orchestration.routing_schema import CallsParams, FunctionCall, FunctionSpec
from orchestration.state_manager import ChatContext
from planning.plan_editor import propose_edit

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from orchestration.orchestrator import ChatDeps
    from orchestration.state_manager import ChatTurn

logger = logging.getLogger(__name__)


# Base of the params of every function: immutable, and each field may be left out
class _Params(BaseModel):
    model_config = ConfigDict(frozen=True)


class SetTravelers(_Params):
    travelers: int | None = Field(default=None, ge=1, le=50, description="the new total")


class SetTransport(_Params):
    leg: Leg | None = Field(default=None, description="local is getting around at the destination")
    mode: TransportMode | None = None
    company: PlaceText | None = Field(
        default=None, description="the airline, train or bus company the visitor names"
    )
    depart_time: TimeOfDay | None = Field(default=None, description="HH:MM")
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2, description="VND per person"
    )

    # Nobody walks to another city
    @field_validator("mode")
    @classmethod
    def _walk_only_there(cls, value: str | None, info: ValidationInfo) -> str | None:
        return None if value == "walk" and info.data.get("leg") in ("outbound", "return") else value


class SetStay(_Params):
    name: PlaceText | None = Field(default=None, description="the new hotel, name or address")
    price: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2, description="VND per room per night"
    )


class SetDates(_Params):
    start_date: date | None = None
    end_date: date | None = None
    fill_new_days: Literal["yes"] | None = Field(
        default=None, description="only when the visitor already says what to do on the added days"
    )


class DayNumbers(_Params):
    days: tuple[int, ...] = Field(default=(), description="day numbers, the first day is 1")


class Replan(_Params):
    origin: PlaceText | None = None
    language: Language | None = None


# The functions the orchestrator may call, with the descriptions it sees
EDIT_FUNCTIONS: tuple[FunctionSpec, ...] = (
    FunctionSpec(
        name="set_travelers",
        description="The number of people changes.",
        params=SetTravelers,
    ),
    FunctionSpec(
        name="set_transport",
        description="How the visitor travels on one leg changes, or its company, departure time or "
        "ticket price. One call per leg.",
        params=SetTransport,
    ),
    FunctionSpec(
        name="set_stay",
        description="Another hotel, or the price of the hotel.",
        params=SetStay,
    ),
    FunctionSpec(
        name="set_dates",
        description="The trip starts or ends on another date: longer, shorter or moved. Give only "
        "the date that changes; give both when the whole trip moves.",
        params=SetDates,
    ),
    FunctionSpec(
        name="remove_days",
        description="Drop whole days the visitor names by number or date.",
        params=DayNumbers,
    ),
    FunctionSpec(
        name="edit_days",
        description="Change what happens on some days: redo a day, or add, move, replace, retime, "
        "reprice or remove a place or a meal. Also an answer that says what to add to a day. Not "
        "for tickets, hotels or the number of people.",
        params=DayNumbers,
    ),
    FunctionSpec(
        name="edit_checklist",
        description="Change the list of things to prepare before leaving.",
    ),
    FunctionSpec(
        name="replan",
        description="The trip starts from another city, or the plan should be in another language.",
        params=Replan,
    ),
)
FUNCTION_PARAMS: dict[str, type[BaseModel]] = {spec.name: spec.params for spec in EDIT_FUNCTIONS}


# Apply the visitor's changes and save them together before any text is streamed
def run(
    data: ChatContext, turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext, params: CallsParams
) -> Iterator[ChatEvent]:
    message = turn.message.content
    trip, request, plan = data.trip, data.request, data.plan
    if turn.plan_revision is None or trip is None or request is None or plan is None:
        yield from token_events(localized(message, OPEN_TRIP))
        return

    # Edits wait while a re-plan runs
    with deps.pool.connection() as conn:
        busy = jobs.active_job(conn, trip.id) is not None
    if busy:
        raise Conflict("plan is being regenerated")

    # The last step: a closed stream stops at a yield, so none may sit between the model and the save
    yield progress_event("editing_plan")

    # A message without a usable call may still name a place of the plan, which tells its day
    given = _parse(params.calls)
    named_day = None if any(given.values()) else find_day(plan, message)
    if not any(given.values()) and named_day is None:
        yield from token_events(localized(message, ASK_WHAT))
        return
    replan = {
        key: value
        for call in given["replan"]
        for key, value in call.model_dump(exclude_none=True).items()
        if value != getattr(request, key)
    }

    # The changes code can make; one that is refused refuses the whole message. Tickets are named
    # with the new origin, which the trip itself gets only with its new plan
    named = request.model_copy(update={"origin": replan.get("origin", request.origin)})
    try:
        edit = _apply_functions(start_edit(plan, named), given, today_in_vietnam(deps.now()))
        asked = dates_of(edit, [n for call in given["edit_days"] for n in call.days])
    except EditRefused as refused:
        logger.info("edit refused: %s", refused)
        yield from token_events(refusal(refused.problems, message))
        return
    if "set_trip_dates" in edit.queries:
        edit = _with_new_weather(edit, deps)

    # The days and the checklist the model may write; a re-plan writes every day anyway
    if named_day is not None:
        asked |= {named_day}
    if any(call.fill_new_days for call in given["set_dates"]):
        asked |= set(edit.new_days)
    scope = EditScope(asked, bool(given["edit_checklist"]), asked & set(edit.new_days))
    explanation, failed = "", False
    if (scope.days or scope.checklist) and not replan:
        try:
            proposal = propose_edit(
                deps.router, edit.request, edit.plan, scope, data.history, message, call_ctx
            ).value
            result = apply_edit(edit.plan, proposal, edit.request, scope)
        except (
            InvalidLLMOutput,
            EditRejected,
            LLMUnavailable,
            QuotaExhausted,
            LLMBudgetExceeded,
        ) as exc:
            logger.info("itinerary edit failed: %s", exc)
            # What code changed is still worth saving; alone, the failure is the answer
            if not edit.queries:
                if not isinstance(exc, InvalidLLMOutput | EditRejected):
                    raise
                yield from token_events(localized(message, CANNOT_APPLY))
                return
            failed = True
        else:
            # The ids are those of the plan the model saw, which still names what it removed
            explanation = without_ids(proposal.explanation, edit.plan)
            edit = replace(
                edit,
                plan=result.plan,
                changes=(*edit.changes, *result.changed),
                kept_prices=(*edit.kept_prices, *result.kept_prices),
                queries=(*edit.queries, "set_trip_days") if result.changed else edit.queries,
            )
    if not edit.queries and not replan:
        parts = (explanation, localized(message, NOTHING_CHANGED))
        yield from token_events("\n\n".join(p for p in parts if p))
        return

    # Rule-check the final plan against the final request, and refresh the budget warning
    if edit.queries:
        edit = synced_request(edit)
        checked = check_plan(edit.plan, edit.request, frozenset(s.id for s in data.sources))
        if checked.errors:
            logger.info("edited plan breaks rules: %s", checked.errors)
            yield from token_events(localized(message, CANNOT_APPLY))
            return
        edit = replace(edit, plan=_with_budget_warning(checked.plan, edit.request))

    # One transaction: every part of the edit, its totals, and the re-plan job
    with deps.pool.connection() as conn:
        saved = None
        if edit.queries:
            saved = save_edit(
                conn,
                trip.id,
                turn.plan_revision,
                edit.queries,
                edit.plan.model_dump(mode="json"),
                edit.request.model_dump(mode="json", by_alias=True),
                total_cost_vnd(edit.plan, edit.request.travelers),
                over_budget_vnd(edit.plan, edit.request) > 0,
            )
        if replan:
            wanted = replan_request(edit).model_copy(update=replan)
            jobs.enqueue(conn, trip.id, request=wanted.model_dump(mode="json", by_alias=True))
            change = Change("update_request", fields=tuple(sorted(replan)))
            edit = replace(edit, changes=(*edit.changes, change))
    if saved is not None:
        yield ChatEvent("plan", {"plan_revision": saved.plan_revision})
    yield from token_events(
        edit_reply(
            edit,
            message,
            written=frozenset() if failed else scope.days,
            explanation=explanation,
            failed=failed,
            replanned=bool(replan),
        )
    )


# The params of the calls by function; a transport call that names no leg or no change says nothing
def _parse(calls: Sequence[FunctionCall]) -> dict[str, list[Any]]:
    given: dict[str, list[Any]] = {name: [] for name in FUNCTION_PARAMS}
    for call in calls:
        params = FUNCTION_PARAMS[call.name].model_validate(call.params)
        if isinstance(params, SetTransport) and (
            params.leg is None or not params.model_dump(exclude={"leg"}, exclude_none=True)
        ):
            continue
        given[call.name].append(params)
    return given


# Run the functions code can do, in a fixed order whatever the order of the calls
def _apply_functions(edit: TripEdit, given: Mapping[str, Sequence[Any]], today: date) -> TripEdit:
    for dates in given["set_dates"]:
        edit = set_dates(edit, dates.start_date, dates.end_date, today)
    edit = remove_days(edit, [n for call in given["remove_days"] for n in call.days])
    for people in given["set_travelers"]:
        edit = set_travelers(edit, people.travelers)
    for leg in given["set_transport"]:
        edit = set_transport(edit, leg.leg, leg.mode, leg.depart_time, leg.price, leg.company)
    for stay in given["set_stay"]:
        edit = set_stay(edit, stay.name, stay.price)
    return edit


# Look up the weather of the days that moved or are new; without an answer they stay without it
def _with_new_weather(edit: TripEdit, deps: ChatDeps) -> TripEdit:
    missing = dates_without_weather(edit)
    if not missing:
        return edit
    place = edit.request.destination
    try:
        found = deps.weather(
            place.lat, place.lon, missing[0], missing[-1], today_in_vietnam(deps.now())
        )
    except (httpx.HTTPError, ResearchFailed) as exc:
        logger.warning("weather for the new dates failed: %s", exc)
        return edit
    return with_weather(edit, found)


# The plan with the over_budget warning matching the request
def _with_budget_warning(plan: Plan, request: TripRequest) -> Plan:
    over, budget = over_budget_vnd(plan, request), budget_total_vnd(request)
    warnings = tuple(w for w in plan.warnings if w.code != "over_budget")
    if budget is not None and over > 0:
        warnings += (
            PlanWarning(
                code="over_budget",
                message=f"The plan is {over:,.0f} VND over the budget of {budget:,.0f} VND.",
            ),
        )
    return plan.model_copy(update={"warnings": warnings})
