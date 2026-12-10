"""The edit_plan flow: change the plan of the open trip, or queue a re-plan when the request changes."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from core.exceptions import Conflict, EditRejected, InvalidLLMOutput
from db.repositories import jobs, trips
from domain.budget import over_budget_vnd, total_cost_vnd
from domain.fixed_choices import choices_from_plan
from domain.plan import PlanWarning
from domain.plan_edit import apply_edit
from domain.plan_rules import check_plan
from domain.trip_request import TripRequest, budget_total_vnd, today_in_vietnam, validate_request
from models.model_router import CallContext
from orchestration.events import ChatEvent, progress_event, token_events
from orchestration.prompt_text import localized
from orchestration.state_manager import ChatContext
from planning.plan_editor import propose_edit

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from collections.abc import Iterator

    from orchestration.orchestrator import ChatDeps
    from orchestration.state_manager import ChatTurn

logger = logging.getLogger(__name__)

# Replies written by code, as (English, Vietnamese)
OPEN_TRIP = (
    "Open the trip you want to change first, then ask me again.",
    "Hãy mở chuyến đi bạn muốn thay đổi rồi nhắn lại cho mình nhé.",
)
CANNOT_APPLY = (
    "I could not turn that into a valid change to the plan. Please say which item to change and how.",
    "Mình chưa thể biến yêu cầu đó thành một thay đổi hợp lệ. Hãy nói rõ mục nào cần đổi và đổi thế nào nhé.",
)
CANNOT_REQUEST = (
    "I cannot make that change: {errors}",
    "Mình không thể thay đổi như vậy: {errors}",
)
REPLAN_STARTED = (
    "Re-planning has started. The current plan stays here until the new one is ready.",
    "Đã bắt đầu lập lại kế hoạch. Kế hoạch hiện tại vẫn ở đây cho tới khi bản mới xong.",
)
CHANGED = ("Changed:", "Đã đổi:")


# Apply the visitor's change: save the new plan (or queue a re-plan) before any text is streamed
def run(
    data: ChatContext, turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext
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

    # Ask for the edit and apply it to a copy; a bad one is answered in words, never saved
    # The last step: a closed stream stops at a yield, so none may sit between the model and the save
    yield progress_event("editing_plan")
    try:
        proposal = propose_edit(deps.router, request, plan, data.history, message, call_ctx)
        result = apply_edit(plan, proposal.value, request)
    except (InvalidLLMOutput, EditRejected) as exc:
        logger.info("edit refused: %s", exc)
        yield from token_events(localized(message, CANNOT_APPLY))
        return
    explanation = proposal.value.explanation

    # A change of the request queues a re-plan; the trip keeps its request until the new plan lands
    if result.request_changes is not None:
        changes = result.request_changes.model_dump(exclude_none=True)
        new_request = TripRequest.model_validate({**request.model_dump(), **changes})
        today = today_in_vietnam(deps.now())
        if "start_date" not in changes:
            today = min(today, request.start_date)
        errors = validate_request(new_request, today)
        if errors:
            text = localized(message, CANNOT_REQUEST).format(errors="; ".join(errors))
            yield from token_events(text)
            return
        with deps.pool.connection() as conn:
            jobs.enqueue(conn, trip.id, request=new_request.model_dump(mode="json", by_alias=True))
        yield from token_events(f"{explanation}\n\n{localized(message, REPLAN_STARTED)}")
        return

    # Rule-check the edited plan, refresh the budget warning, then save it with the client's revision
    checked = check_plan(result.plan, request, frozenset(s.id for s in data.sources))
    if checked.errors:
        logger.info("edited plan breaks rules: %s", checked.errors)
        yield from token_events(localized(message, CANNOT_APPLY))
        return
    over = over_budget_vnd(checked.plan, request)
    budget = budget_total_vnd(request)
    warnings = tuple(w for w in checked.plan.warnings if w.code != "over_budget")
    if budget is not None and over > 0:
        warnings += (
            PlanWarning(
                code="over_budget",
                message=f"The plan is {over:,.0f} VND over the budget of {budget:,.0f} VND.",
            ),
        )
    new_plan = checked.plan.model_copy(update={"warnings": warnings})

    # The visitor's fixed transport and stay follow the plan's chosen options
    new_request = choices_from_plan(new_plan, request)
    changed_request = (
        new_request.model_dump(mode="json", by_alias=True) if new_request != request else None
    )
    with deps.pool.connection() as conn:
        saved = trips.save_plan(
            conn,
            trip.id,
            turn.plan_revision,
            new_plan.model_dump(mode="json"),
            total_cost_vnd(new_plan, request.travelers),
            over > 0,
            trip.model_id,
            request=changed_request,
        )
    yield ChatEvent("plan", {"plan_revision": saved.plan_revision})
    changed = "\n".join(f"- {line}" for line in result.changed)
    yield from token_events(f"{explanation}\n\n{localized(message, CHANGED)}\n{changed}")
