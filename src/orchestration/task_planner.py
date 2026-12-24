"""Decide what a chat turn runs: the flows the orchestrator may pick, its call, and the one task
taken from its decision."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel

from agents.orchestrator_agent import OrchestratorAgent
from db.repositories import conversations
from domain.trip_request import today_in_vietnam
from models.model_router import CallContext
from orchestration.flows.booking import FlightParams, HotelParams
from orchestration.flows.create_trip import CreateTripParams
from orchestration.flows.discover import DiscoverParams
from orchestration.flows.edit_plan import EDIT_FUNCTIONS
from orchestration.routing_schema import AgentSpec, CallsParams, NoParams, RoutingDecision
from orchestration.state_manager import ChatContext, ChatTurn, message_for_model

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from orchestration.orchestrator import ChatDeps

# The flows the orchestrator may pick, with the descriptions it sees. Several flows may share an
# intent: the flow decides what runs, the intent decides how the frontend shows it
CATALOG: tuple[AgentSpec, ...] = (
    AgentSpec(
        name="normal_answer",
        description="Greetings, thanks, goodbyes, small talk, questions about what the assistant "
        "can do, and questions about the plan of the open trip that the plan already answers, "
        'such as "what do we do on day 2?" or "how much does the trip cost?". Also "no" to an '
        "offer to add something. No web search.",
    ),
    AgentSpec(
        name="advice",
        description="Any other travel question: general tips (what to pack, how to avoid motion "
        "sickness), facts about a place (which area to stay in, what to see, how to get around, "
        "festivals, visa rules), or advice for a trip whose destination is named. Also a "
        "question about a place in the open plan that the plan does not answer. Not for hotels "
        "or flights (hotel_search and flight_search do those) and not for ideas of where to go "
        "(discover does that). The step task is the web search query.",
    ),
    AgentSpec(
        name="discover",
        description="The visitor wants ideas for WHERE to go on a new trip, or says they want "
        'to travel but has no destination yet, such as "I want a beach trip" or "gợi ý chỗ đi '
        'chơi cuối tuần". Also "give me other ideas".',
        params=DiscoverParams,
    ),
    AgentSpec(
        name="hotel_search",
        description="Find hotels or places to stay in a named place, or what they cost per "
        'night, such as "4-star hotels in Hai Phong" or "khách sạn gần biển Đồ Sơn giá rẻ". '
        "The step task is a short web search query of keywords, not a sentence: the hotel or "
        'area name, the place, the stars or budget and the word price, such as "khách sạn Sun '
        'World Phú Quốc giá". No dates and no verb such as "find" or "tìm"; code adds the month.',
        params=HotelParams,
    ),
    AgentSpec(
        name="flight_search",
        description="Find flights, trains or buses between two places, or what a ticket costs, "
        'such as "vé máy bay Hà Nội đi Đà Nẵng" or "train from Hanoi to Hue". The step task '
        "is a short web search query of keywords, not a sentence: the origin, the destination, "
        'the mode and the word price, such as "vé máy bay Hà Nội Phú Quốc giá". No dates and no '
        'verb such as "find" or "tìm"; code adds the month.',
        params=FlightParams,
    ),
    AgentSpec(
        name="create_trip",
        description="Only when the visitor directly asks the app to make the day-by-day plan "
        'or itinerary of a new trip now, such as "make the plan for me" or "tạo plan trip cho '
        'tôi", or answers yes ("có", "ok", "yes") right after the assistant asked whether to '
        "make the plan. Asking a question while planning a trip is advice, not this. Not to "
        "change the open trip.",
        params=CreateTripParams,
    ),
    AgentSpec(
        name="edit_plan",
        description="Change the open trip: what happens on its days, its dates, number of "
        "travelers, tickets, transport, hotel, checklist, origin or language. Also an answer that "
        "says what to add to an empty or longer day. One step holds every change of the message.",
        params=CallsParams,
        functions=EDIT_FUNCTIONS,
    ),
)
# The intent saved for each flow; a flow the catalog does not have runs normal_answer
FLOW_INTENT: Mapping[str, str] = {
    "normal_answer": "advice",
    "advice": "advice",
    "discover": "discover",
    "hotel_search": "booking_search",
    "flight_search": "booking_search",
    "create_trip": "create_trip",
    "edit_plan": "edit_plan",
}
# The params model of each flow
FLOW_PARAMS: Mapping[str, type[BaseModel]] = {spec.name: spec.params for spec in CATALOG}


# What each flow does, to tell the visitor which part of a longer message was done, as (English,
# Vietnamese)
FLOW_WORK: Mapping[str, tuple[str, str]] = {
    "normal_answer": ("answering your question", "trả lời câu hỏi"),
    "advice": ("answering your question", "trả lời câu hỏi"),
    "discover": ("suggesting places to go", "gợi ý điểm đến"),
    "hotel_search": ("the hotel search", "tìm khách sạn"),
    "flight_search": ("the ticket search", "tìm vé"),
    "create_trip": ("the form for a new trip", "tạo chuyến đi"),
    "edit_plan": ("the change to the plan", "sửa kế hoạch"),
}
REST_NOTE = (
    "I have only done one part so far: {work}. Send me the rest and I will go on.",
    "Mình mới làm phần {work}. Bạn nhắn tiếp phần còn lại nhé.",
)


# The one task a turn runs: the flow (always a key of FLOW_INTENT), what the classifier picked
# ("none" when it picked nothing), the text the flow works on, its params, and whether the message
# asked for more than this task
@dataclass(frozen=True)
class Task:
    flow: str
    picked: str
    text: str
    params: BaseModel
    has_more: bool = False


# Ask the classifier where the message goes, with the last messages as history, plus today, the
# open trip and the conversation's draft so it can fill the params
def classify(
    data: ChatContext, turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext
) -> RoutingDecision:
    history = [{"role": m.role, "content": message_for_model(m)} for m in data.history]
    messages = [*history, {"role": "user", "content": turn.message.content}]
    with deps.pool.connection() as conn:
        draft = conversations.get_conversation(conn, turn.conversation_id).request_draft or {}
    trip = None
    if data.plan is not None and data.request is not None:
        r = data.request
        trip = f"{r.start_date.isoformat()} to {r.end_date.isoformat()}, {r.travelers} travelers"
    return OrchestratorAgent(deps.router).route(
        messages, CATALOG, call_ctx, today=today_in_vietnam(deps.now()), trip=trip, draft=draft
    )


# The task of a decision; the visitor's message when the step gives no task text. A flow the
# catalog lacks runs normal_answer with no params
def plan_task(decision: RoutingDecision, message: str) -> Task:
    # ponytail: only the first step runs; a multi-step decision is cut to its first flow
    step = decision.steps[0] if decision.status == "routed" else None
    picked = step.agent if step is not None else "none"
    flow = picked if picked in FLOW_INTENT else "normal_answer"
    text = step.task.strip() if step is not None and step.task.strip() else message
    params = (
        FLOW_PARAMS[flow].model_validate(step.params) if step and flow == picked else NoParams()
    )
    return Task(flow, picked, text, params, has_more=step is not None and len(decision.steps) > 1)
