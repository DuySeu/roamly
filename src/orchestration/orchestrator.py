"""One chat turn: guard the message, plan its task, run its flow, stream the reply."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast

from psycopg_pool import ConnectionPool

from core.settings import Settings
from domain.booking import BookingKind
from domain.plan import Weather
from domain.trip_request import Language
from guardrail import Action
from models.model_router import CallContext, ModelRouter
from orchestration.events import (
    REPLY_ERRORS,
    ChatEvent,
    event_for_error,
    progress_event,
    token_events,
)
from orchestration.flows import advice, booking, create_trip, discover, edit_plan, normal_answer
from orchestration.flows.booking import FlightParams, HotelParams
from orchestration.flows.create_trip import CreateTripParams
from orchestration.flows.discover import DiscoverParams
from orchestration.guard import OFF_TOPIC, check_message
from orchestration.prompt_text import localized
from orchestration.routing_schema import CallsParams
from orchestration.state_manager import (
    ChatContext,
    ChatTurn,
    Reply,
    load_context,
    reopen_on_failure,
    save_reply,
)
from orchestration.task_planner import (
    FLOW_INTENT,
    FLOW_WORK,
    REST_NOTE,
    Task,
    classify,
    plan_task,
)
from research.places import Place
from service.tavily.search import WebSearch

logger = logging.getLogger(__name__)


# What a chat turn needs from the outside; the API builds it once and shares it
@dataclass(frozen=True)
class ChatDeps:
    pool: ConnectionPool
    router: ModelRouter
    search: WebSearch
    settings: Settings
    now: Callable[[], datetime]
    places: Callable[[str, Language], list[Place]]
    # The guardrail config a typed message is checked against before the orchestrator; None skips it
    guardrail_config: Mapping[str, Any] | None = None
    # The weather of a place for the dates from start to end, given today; for days an edit adds
    weather: Callable[[float, float, date, date, date], dict[date, Weather]] = lambda *_: {}


# Stream the reply: tokens, a plan or metadata event, then done. The assistant message is
# saved with the text sent so far when the stream ends, fails or is closed by the client.
def stream_reply(turn: ChatTurn, deps: ChatDeps) -> Iterator[ChatEvent]:
    reply = Reply()
    try:
        for event in _dispatch(turn, deps, reply):
            if event.type == "token":
                reply.parts.append(event.data["text"])
            yield event
    except REPLY_ERRORS as exc:
        yield event_for_error(exc)
    finally:
        save_reply(reply, turn, deps)
    yield ChatEvent("done", {})


# Classify the message and run its flow
def _dispatch(turn: ChatTurn, deps: ChatDeps, reply: Reply) -> Iterator[ChatEvent]:
    call_ctx = CallContext(
        trip_id=turn.trip_id,
        conversation_id=turn.conversation_id,
        message_id=turn.message.id,
        chat_model=turn.chat_model,
    )
    with deps.pool.connection() as conn:
        data = load_context(conn, turn)
    if turn.follow_up is not None:
        # The card's id says what to run; these turns save their own assistant message
        if turn.follow_up.kind == "discover":
            follow = discover.run_follow_up(turn, deps, call_ctx)
        else:
            follow = booking.run_follow_up(data, turn, deps, call_ctx)
        yield from reopen_on_failure(follow, turn.follow_up, deps)
        return

    # A typed message that is not about travel (or is harmful or an injection) gets a fixed reply
    if deps.guardrail_config is not None:
        yield progress_event("checking_message")
        verdict = check_message(
            deps.guardrail_config, deps.router, call_ctx, turn.message.content, data.history
        )
        if verdict.action is Action.BLOCK:
            # The pipeline stops at the first block, so the last result is the blocking guard's
            category = verdict.results[-1].category
            logger.info("chat flow: blocked by guard %s (%s)", verdict.blocked_by, category)
            reply.intent = "advice"
            reply.metadata = {"blocked": True, "guard": verdict.blocked_by, "category": category}
            yield from token_events(localized(turn.reply_language, OFF_TOPIC))
            return

    yield progress_event("understanding_request")
    decision = classify(data, turn, deps, call_ctx)

    if decision.status == "needs_clarification":
        reply.intent, reply.metadata = "advice", {"clarify": True}
        yield from token_events(decision.clarification or "")
        return

    task = plan_task(decision, turn.message.content)
    flow = task.flow
    logger.info(
        "chat flow: %s (classifier picked %s, %s): %s",
        flow,
        task.picked,
        decision.status,
        decision.reasoning,
    )

    yield from _run_flow(task, data, turn, deps, call_ctx, reply)
    if task.has_more:
        # A flow that saved its own message left no intent: the note becomes a message after it
        if reply.intent is None:
            reply.intent, reply.parts = "advice", []
        language = turn.reply_language
        work = localized(language, FLOW_WORK[flow])
        yield from token_events(f"\n\n{localized(language, REST_NOTE).format(work=work)}")


# Run the task's flow; reply gets an intent only when the flow leaves the saving to save_reply
def _run_flow(
    task: Task,
    data: ChatContext,
    turn: ChatTurn,
    deps: ChatDeps,
    call_ctx: CallContext,
    reply: Reply,
) -> Iterator[ChatEvent]:
    flow = task.flow
    # These flows save their own assistant message
    if flow == "discover":
        yield from discover.run(turn, deps, call_ctx, cast(DiscoverParams, task.params))
        return
    if flow == "create_trip":
        yield from create_trip.run(turn, deps, cast(CreateTripParams, task.params))
        return
    if flow in ("hotel_search", "flight_search"):
        kind: BookingKind = "hotel" if flow == "hotel_search" else "flight"
        params = cast(HotelParams | FlightParams, task.params)
        yield from booking.run(data, turn, deps, call_ctx, kind, task.text, params)
        return

    reply.intent = FLOW_INTENT[flow]
    match flow:
        case "edit_plan":
            yield from edit_plan.run(data, turn, deps, call_ctx, cast(CallsParams, task.params))
        case "advice":
            yield from advice.run(data, turn, deps, call_ctx, task.text, reply)
        case _:
            yield from normal_answer.run(data, turn, deps, call_ctx)
