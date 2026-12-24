from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import unquote_plus
from uuid import uuid4

import httpx
import pytest
from psycopg_pool import ConnectionPool

from core.constants import ModelId
from core.exceptions import (
    Conflict,
    InvalidInput,
    NotFound,
    PlanConflict,
    QuotaExhausted,
    ResearchFailed,
)
from core.settings import load_settings
from db.call_sink import DbCallSink
from db.repositories.conversations import create_conversation, get_conversation, save_draft
from db.repositories.jobs import active_job, enqueue
from db.repositories.messages import add_message, get_message, recent_messages
from db.repositories.research import sources_for_trip
from db.repositories.trips import TripRow, create_trip, get_trip, save_plan
from db.repositories.users import UserRow, claim_user
from domain.booking import BookingDates
from domain.budget import total_cost_vnd
from domain.plan import Plan, Weather
from domain.trip_request import Language
from models.llm_factory import ProviderCallError
from models.model_router import ModelRouter
from orchestration.events import ChatEvent, progress_event, to_sse
from orchestration.guard import GUARDRAIL_CONFIG as GUARDRAIL
from orchestration.guard import OFF_TOPIC
from orchestration.orchestrator import ChatDeps, stream_reply
from orchestration.state_manager import FollowUp, prepare_message
from service.tavily.search import SearchHit
from tests.fakes import FakeProvider, FakeSearch, FakeSink
from tests.fixtures.builders import DALAT_FIELDS, dalat_plan

MODEL = ModelId.LING_3_2_FLASH
NOW = datetime(2026, 11, 17, 10, 0, tzinfo=UTC)
ENV = {
    "DB_USER": "u",
    "DB_PASSWORD": "p",
    "DB_NAME": "n",
    "OPENROUTER_API_KEY": "k",
    "TAVILY_API_KEY": "k",
    "GUARD_MODEL": MODEL,
    "ORCHESTRATOR_MODEL": MODEL,
    "CHAT_MODEL": MODEL,
    "DAILY_LLM_CEILING_NEW_TRIPS": "10",
    "DAILY_LLM_CEILING_CHAT": "20",
    "DAILY_TAVILY_CEILING": "10",
}
PURPOSES = (
    "orchestrate",
    "guard",
    "suggest_destinations",
    "normal_answer",
    "advice",
    "hotel_options",
    "flight_options",
    "edit_plan",
    "repair",
)
ANSWER = "The stay is near the lake, so you can walk to the market."
HITS = [SearchHit("Train guide", "https://example.com/t", "The night bus costs 350000 VND.")]


# The classifier's JSON for one routed step, with the params it read when given
def route(agent: str, task: str = "do it", params: dict[str, Any] | None = None) -> str:
    step = {"id": "s1", "agent": agent, "task": task, "params": params or {}}
    return json.dumps(
        {
            "status": "routed",
            "architecture": "router",
            "steps": [step],
            "aggregation": None,
            "clarification": None,
            "reasoning": "fits",
        }
    )


# An edit answer: operations plus the explanation
def edit_answer(*ops: dict[str, Any]) -> str:
    return json.dumps({"ops": list(ops), "explanation": "Renamed the walk."})


RENAME = edit_answer(
    {"op": "update_item", "item_id": "it_3", "changes": {"title": "Cafe by the lake"}}
)


# One function call as the orchestrator writes it
def call(function: str, /, **params: Any) -> dict[str, Any]:
    return {"name": function, "params": params}


# The orchestrator's answer for a change of the open trip
def edit_route(*calls: dict[str, Any]) -> str:
    return route("edit_plan", params={"calls": list(calls)})


EDIT_DAY_1 = edit_route(call("edit_days", days=[1]))
FIVE_PEOPLE = call("set_travelers", travelers=5)


# Everything one test needs: a provider that scripts the model, the deps and the stand-ins
class Rig:
    def __init__(
        self,
        pool: ConnectionPool,
        script: Sequence[str | Exception],
        search: FakeSearch | None = None,
        provider: FakeProvider | None = None,
        sink: DbCallSink | FakeSink | None = None,
        guardrail: Mapping[str, Any] | None = None,
        chat_choices: frozenset[str] = frozenset(),
        weather: Callable[..., dict[date, Weather]] | None = None,
    ) -> None:
        self.provider = provider or FakeProvider(script)
        self.sink = sink or FakeSink()
        self.search = search or FakeSearch(default=HITS)
        self.pool = pool
        router = ModelRouter(
            llm=self.provider,
            models={purpose: [MODEL] for purpose in PURPOSES},  # type: ignore[misc]
            sink=self.sink,
            reset_hour_utc=0,
            now=lambda: NOW,
            chat_choices=chat_choices,
        )
        self.deps = ChatDeps(
            pool,
            router,
            self.search,
            load_settings(ENV),
            lambda: NOW,
            lambda q, language: [],
            guardrail,
            weather=weather or self.sunny,
        )
        self.weather_calls: list[tuple[date, date]] = []
        self.router = router

    # The same weather for every date asked for
    def sunny(
        self, lat: float, lon: float, start: date, end: date, today: date
    ) -> dict[date, Weather]:
        self.weather_calls.append((start, end))
        days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
        sun = Weather(summary="Sun", temp_min_c=15, temp_max_c=24, precip_mm=0, basis="typical")
        return dict.fromkeys(days, sun)

    # Save the visitor's message and stream the reply to the end
    def say(
        self,
        conversation_id: Any,
        content: str,
        trip: TripRow | None = None,
        revision: int | None = None,
        follow_up: FollowUp | None = None,
        default_origin: str | None = None,
        language: Language | None = None,
    ) -> list[ChatEvent]:
        with self.pool.connection() as conn:
            turn = prepare_message(
                conn,
                conversation_id,
                content,
                trip.id if trip else None,
                revision,
                follow_up=follow_up,
                today=NOW.date(),
                default_origin=default_origin,
                language=language,
            )
        return list(stream_reply(turn, self.deps))


@pytest.fixture
def user(db_conn) -> UserRow:
    return claim_user(db_conn, "Duy")


@pytest.fixture
def conversation(db_conn, user):
    return create_conversation(db_conn, user.id, None)


# A ready Da Lat trip of the user at plan revision 1
@pytest.fixture
def ready_trip(db_conn, user) -> TripRow:
    trip = create_trip(db_conn, user.id, DALAT_FIELDS, None)
    return save_plan(
        db_conn, trip.id, 0, dalat_plan().model_dump(mode="json"), Decimal("1000000"), False, "m"
    )


# The text of the token events, joined
def spoken(events: Sequence[ChatEvent]) -> str:
    return "".join(e.data["text"] for e in events if e.type == "token")


# The step codes of the progress events, in order
def steps(events: Sequence[ChatEvent]) -> list[str]:
    return [e.data["step"] for e in events if e.type == "progress"]


# The event types without the progress steps
def kinds(events: Sequence[ChatEvent]) -> list[str]:
    return [e.type for e in events if e.type != "progress"]


# The next event of a stream that is not a progress step
def next_reply_event(stream: Iterator[ChatEvent]) -> ChatEvent:
    return next(e for e in stream if e.type != "progress")


def test_question_streams_answer_and_saves_both_messages(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [route("normal_answer"), ANSWER])
    events = rig.say(conversation.id, "Where is the stay?", ready_trip, ready_trip.plan_revision)

    assert spoken(events) == ANSWER
    assert events[-1] == ChatEvent("done", {})
    saved = recent_messages(db_conn, conversation.id, 5)
    assert [(m.role, m.content, m.intent) for m in saved] == [
        ("user", "Where is the stay?", None),
        ("assistant", ANSWER, "advice"),
    ]
    assert saved[-1].metadata is None
    # The answer call saw the plan with its ids and the question
    content = rig.provider.calls[1][0][0]["content"]
    assert "it_3" in content and "Where is the stay?" in content


def test_chat_turn_calls_the_conversations_model_first(db_pool, db_conn, user):
    chosen = ModelId.PARTICLE_1
    conversation = create_conversation(db_conn, user.id, None, chosen)
    rig = Rig(db_pool, [route("normal_answer"), ANSWER], chat_choices=frozenset({MODEL, chosen}))
    assert spoken(rig.say(conversation.id, "What should I pack for Sapa?")) == ANSWER
    # The orchestrator keeps ORCHESTRATOR_MODEL; the answer goes to the chosen model
    assert rig.provider.models == [MODEL, chosen]


def test_question_without_open_trip_gets_travel_advice(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("normal_answer"), "Bring a light jacket."])
    events = rig.say(conversation.id, "What should I pack for Sapa?")
    assert spoken(events) == "Bring a light jacket."
    assert "<plan>" not in rig.provider.calls[1][0][0]["content"]
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == ("advice", None)


def test_unknown_flow_from_orchestrator_falls_back_to_normal_answer(
    db_pool, db_conn, conversation, caplog
):
    # A flow of the old catalog fails the check, the repair names it again, the orchestrator gives up
    old = route("web_lookup")
    rig = Rig(db_pool, [old, old, "Try Hue in spring."])
    with caplog.at_level(logging.INFO, logger="orchestration.orchestrator"):
        events = rig.say(conversation.id, "Where should I go?")
    assert spoken(events) == "Try Hue in spring."
    assert rig.search.calls == []
    assert recent_messages(db_conn, conversation.id, 2)[-1].intent == "advice"
    assert "chat flow: normal_answer (classifier picked none, fallback)" in caplog.text


def test_normal_answer_never_searches_even_without_a_plan(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("normal_answer"), "Xin chào! Mình giúp gì được cho bạn?"])
    events = rig.say(conversation.id, "xin chào")
    assert spoken(events) == "Xin chào! Mình giúp gì được cho bạn?"
    assert rig.search.calls == []
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == ("advice", None)


def test_advice_searches_with_the_task_even_for_a_general_tip(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("advice", "đi biển nên mang gì"), "Mang kem chống nắng [1]."])
    rig.say(conversation.id, "đi biển nên mang gì?")
    assert rig.search.calls == ["đi biển nên mang gì"]
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert last.intent == "advice" and last.metadata["searched"] is True


def test_routing_logs_the_chosen_flow_and_the_reason(db_pool, conversation, caplog):
    rig = Rig(db_pool, [route("advice"), "Bring a light jacket."])
    with caplog.at_level(logging.INFO, logger="orchestration.orchestrator"):
        rig.say(conversation.id, "What should I pack for Sapa?")
    assert "chat flow: advice (classifier picked advice, routed): fits" in caplog.text


def test_trip_of_another_user_raises_not_found_before_streaming(
    db_pool, db_conn, conversation, ready_trip
):
    other = create_conversation(db_conn, claim_user(db_conn, "Mai").id, None)
    with db_pool.connection() as conn, pytest.raises(NotFound):
        prepare_message(conn, other.id, "hi", ready_trip.id, ready_trip.plan_revision)
    assert recent_messages(db_conn, other.id, 5) == []


def test_stale_plan_revision_raises_before_streaming(db_pool, db_conn, conversation, ready_trip):
    with db_pool.connection() as conn, pytest.raises(PlanConflict):
        prepare_message(conn, conversation.id, "hi", ready_trip.id, ready_trip.plan_revision - 1)
    assert recent_messages(db_conn, conversation.id, 5) == []


def test_trip_without_plan_raises_conflict_before_streaming(db_pool, db_conn, user, conversation):
    queued = create_trip(db_conn, user.id, DALAT_FIELDS, None)
    with db_pool.connection() as conn, pytest.raises(Conflict):
        prepare_message(conn, conversation.id, "hi", queued.id, None)


def test_prepare_message_uses_hanoi_when_no_default_origin(db_pool, conversation):
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "hi", None, None)
    assert turn.default_origin == "Hà Nội"


def test_prepare_message_keeps_sent_default_origin(db_pool, conversation):
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "hi", None, None, default_origin="Đà Nẵng")
    assert turn.default_origin == "Đà Nẵng"


def test_default_origin_is_not_saved_into_draft(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    # The model writes the default back as the origin it searched from
    rig = Rig(db_pool, [route("flight_search", "flights to Hue"), flight_answer("Đà Nẵng")])
    rig.say(conversation.id, "Flights to Hue?", default_origin="Đà Nẵng")
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


def test_edit_without_open_trip_asks_to_open_it(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("edit_plan")])
    events = rig.say(conversation.id, "Move lunch to 13:00")
    assert "Open the trip" in spoken(events)
    assert len(rig.provider.calls) == 1
    assert recent_messages(db_conn, conversation.id, 2)[-1].intent == "edit_plan"


def test_edit_without_open_trip_answers_a_vietnamese_message_in_vietnamese(db_pool, conversation):
    rig = Rig(db_pool, [route("edit_plan")])
    events = rig.say(conversation.id, "Đổi bữa trưa sang 13:00")
    assert "Hãy mở chuyến đi" in spoken(events)


def test_llm_calls_carry_the_user_message_id(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [route("normal_answer"), ANSWER], sink=DbCallSink(db_pool))
    rig.say(conversation.id, "Where is the stay?", ready_trip, ready_trip.plan_revision)
    user_message = recent_messages(db_conn, conversation.id, 2)[0]
    rows = db_conn.execute(
        "SELECT purpose, trip_id, conversation_id, message_id FROM llm_calls ORDER BY id"
    ).fetchall()
    assert rows == [
        ("orchestrate", ready_trip.id, conversation.id, user_message.id),
        ("normal_answer", ready_trip.id, conversation.id, user_message.id),
    ]


def test_edit_overwrites_plan_before_any_token(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    events = rig.say(conversation.id, "Rename the walk", ready_trip, ready_trip.plan_revision)

    reply = [e for e in events if e.type != "progress"]
    assert reply[0] == ChatEvent("plan", {"plan_revision": ready_trip.plan_revision + 1})
    assert reply[1].type == "token"
    text = spoken(events)
    assert "Renamed the walk." in text and "Updated Cafe by the lake" in text
    saved = get_trip(db_conn, ready_trip.id)
    assert saved.plan_revision == ready_trip.plan_revision + 1
    assert saved.plan is not None
    titles = [i["title"] for d in saved.plan["days"] for i in d["items"]]
    assert "Cafe by the lake" in titles and saved.model_id == "m"


NEW_STAY = edit_route(call("set_stay", name="Ana Mandara"))


def test_new_hotel_updates_a_fixed_stay(db_pool, db_conn, user, conversation):
    fields = {**DALAT_FIELDS, "stay": {"text": "Hotel A"}}
    trip = create_trip(db_conn, user.id, fields, None)
    trip = save_plan(
        db_conn, trip.id, 0, dalat_plan().model_dump(mode="json"), Decimal("1000000"), False, "m"
    )
    rig = Rig(db_pool, [NEW_STAY])
    rig.say(conversation.id, "Stay at Ana Mandara", trip, trip.plan_revision)

    saved = get_trip(db_conn, trip.id)
    assert saved.plan_revision == trip.plan_revision + 1
    assert saved.stay is not None and saved.stay["text"] == "Ana Mandara"
    assert saved.transport is None


def test_new_hotel_without_a_price_keeps_the_old_one_and_says_so(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [NEW_STAY])
    events = rig.say(conversation.id, "Đổi sang Ana Mandara", ready_trip, 1)

    saved = get_trip(db_conn, ready_trip.id)
    assert saved.plan is not None
    [stay] = saved.plan["accommodation"]
    assert (stay["name"], stay["price_per_night"]) == ("Ana Mandara", 1000000)
    assert saved.stay is None and saved.transport is None
    assert "đang tạm giữ giá cũ: Ana Mandara 1.000.000 VND" in spoken(events)
    assert len(rig.provider.calls) == 1


def test_vietnamese_edit_lists_changes_in_vietnamese(db_pool, conversation, ready_trip):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    events = rig.say(conversation.id, "Đổi tên chỗ đi dạo", ready_trip, ready_trip.plan_revision)
    text = spoken(events)
    assert "Đã đổi:\n- Cập nhật Cafe by the lake" in text and "it_3" not in text


def test_edit_that_cannot_be_repaired_is_a_polite_reply_and_saves_no_plan(
    db_pool, db_conn, conversation, ready_trip
):
    bad = edit_answer({"op": "remove_item", "item_id": "it_999"})
    rig = Rig(db_pool, [EDIT_DAY_1, bad, bad])
    events = rig.say(conversation.id, "Drop it_999", ready_trip, ready_trip.plan_revision)
    assert kinds(events) == ["token"] * (len(kinds(events)) - 1) + ["done"]
    assert "could not turn that" in spoken(events)
    assert get_trip(db_conn, ready_trip.id).plan_revision == ready_trip.plan_revision


def test_edit_while_job_active_yields_conflict_error_event(
    db_pool, db_conn, conversation, ready_trip
):
    enqueue(db_conn, ready_trip.id)
    rig = Rig(db_pool, [route("edit_plan")])
    events = rig.say(conversation.id, "Rename the walk", ready_trip, ready_trip.plan_revision)
    assert kinds(events) == ["error", "done"]
    assert next(e for e in events if e.type == "error").data["code"] == "conflict"
    assert len(rig.provider.calls) == 1
    assert get_trip(db_conn, ready_trip.id).plan_revision == ready_trip.plan_revision
    assert [m.role for m in recent_messages(db_conn, conversation.id, 5)] == ["user"]


# The stored plan's days as JSON
def days_of(trip: TripRow) -> list[dict[str, Any]]:
    assert trip.plan is not None
    return trip.plan["days"]


def test_more_travelers_is_saved_at_once(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE)])
    events = rig.say(conversation.id, "Thêm 1 người", ready_trip, 1)

    assert len(rig.provider.calls) == 1
    reply = [e.type for e in events if e.type != "progress"]
    assert reply[:2] == ["plan", "token"]
    saved = get_trip(db_conn, ready_trip.id)
    assert (saved.travelers, saved.plan_revision) == (5, 2)
    assert saved.total_cost_vnd == total_cost_vnd(Plan.model_validate(saved.plan), 5)
    assert active_job(db_conn, ready_trip.id) is None
    assert "Số người: 4 → 5 (3 phòng)" in spoken(events)


def test_the_orchestrator_sees_the_open_trip(db_pool, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE)])
    rig.say(conversation.id, "Thêm 1 người", ready_trip, 1)
    content = rig.provider.calls[0][0][-1]["content"]
    assert "<trip>\n2026-12-20 to 2026-12-23, 4 travelers\n</trip>" in content


def test_day_edit_calls_the_model_once_and_leaves_other_days(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    rig.say(conversation.id, "Rename the walk", ready_trip, 1)
    assert len(rig.provider.calls) == 2

    # The test trip has no stored sources, so the rule check drops the ones its items cite
    def unsourced(trip: TripRow) -> list[dict[str, Any]]:
        dropped = {"price_basis": None, "source_id": None}
        return [
            {**day, "items": [{**i, **dropped} for i in day["items"]]} for day in days_of(trip)[1:]
        ]

    assert unsourced(get_trip(db_conn, ready_trip.id)) == unsourced(ready_trip)


def test_day_edit_cannot_touch_another_day(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(call("edit_days", days=[2])), RENAME, RENAME])
    events = rig.say(conversation.id, "Rename the walk", ready_trip, 1)
    assert "could not turn that" in spoken(events)
    assert get_trip(db_conn, ready_trip.id).plan_revision == 1


def test_combined_message_saves_once(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE, call("edit_days", days=[1])), RENAME])
    events = rig.say(conversation.id, "5 people, and rename the walk", ready_trip, 1)
    saved = get_trip(db_conn, ready_trip.id)
    assert (saved.travelers, saved.plan_revision, len(rig.provider.calls)) == (5, 2, 2)
    assert "Cafe by the lake" in [i["title"] for i in days_of(saved)[0]["items"]]
    text = spoken(events)
    assert "Travelers: 4 → 5" in text and "Updated Cafe by the lake" in text


@pytest.mark.parametrize(
    "answers",
    [
        ["not json", "not json"],
        [ProviderCallError("provider_error", "ConnectError: down")],
    ],
)
def test_combined_message_keeps_the_params_when_the_model_fails(
    db_pool, db_conn, conversation, ready_trip, answers
):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE, call("edit_days", days=[1])), *answers])
    events = rig.say(conversation.id, "Thêm 1 người và đổi ngày 1", ready_trip, 1)
    saved = get_trip(db_conn, ready_trip.id)
    assert (saved.travelers, saved.plan_revision) == (5, 2)
    assert days_of(saved) == days_of(ready_trip)
    assert "Phần lịch trình chưa sửa được" in spoken(events)


ONE_MORE_DAY = call("set_dates", end_date="2026-12-24")


def test_later_return_adds_an_empty_day_and_asks(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(ONE_MORE_DAY)])
    events = rig.say(conversation.id, "Về muộn hơn 1 ngày", ready_trip, 1)
    saved = get_trip(db_conn, ready_trip.id)
    assert saved.end_date == date(2026, 12, 24)
    assert active_job(db_conn, ready_trip.id) is None
    assert rig.weather_calls == [(date(2026, 12, 24), date(2026, 12, 24))]
    assert days_of(saved)[4]["weather"]["summary"] == "Sun"
    assert "Ngày 5 (24/12) đang trống" in spoken(events)
    assert len(rig.provider.calls) == 1


def test_fill_new_days_writes_the_new_day(db_pool, db_conn, conversation, ready_trip):
    beach = {"title": "Tắm biển", "category": "sightseeing", "start_time": "08:00"}
    fill = {**ONE_MORE_DAY, "params": {**ONE_MORE_DAY["params"], "fill_new_days": "yes"}}
    added = edit_answer({"op": "add_item", "date": "2026-12-24", "item": beach})
    rig = Rig(db_pool, [edit_route(fill), added])
    events = rig.say(conversation.id, "Thêm 1 ngày đi biển", ready_trip, 1)
    day = days_of(get_trip(db_conn, ready_trip.id))[4]
    assert [i["title"] for i in day["items"]][0] == "Tắm biển"
    assert "đang trống" not in spoken(events) and len(rig.provider.calls) == 2


def test_weather_failure_does_not_stop_the_edit(db_pool, db_conn, conversation, ready_trip):
    def down(*_: Any) -> dict[date, Weather]:
        raise httpx.ConnectError("down")

    rig = Rig(db_pool, [edit_route(ONE_MORE_DAY)], weather=down)
    rig.say(conversation.id, "Về muộn hơn 1 ngày", ready_trip, 1)
    assert days_of(get_trip(db_conn, ready_trip.id))[4]["weather"] is None


def test_origin_change_queues_a_replan_with_the_other_changes(
    db_pool, db_conn, conversation, ready_trip
):
    calls = (call("replan", origin="Huế"), FIVE_PEOPLE, call("edit_days", days=[1]))
    rig = Rig(db_pool, [edit_route(*calls)])
    events = rig.say(conversation.id, "Đi từ Huế, 5 người, đổi ngày 1", ready_trip, 1)

    trip = get_trip(db_conn, ready_trip.id)
    assert (trip.travelers, trip.plan_revision) == (5, 2)
    assert trip.origin == ready_trip.origin
    job = active_job(db_conn, ready_trip.id)
    assert job is not None and job.request is not None
    assert (job.request["origin"], job.request["travelers"]) == ("Huế", 5)
    text = spoken(events)
    assert text.index("nơi xuất phát") < text.index("Đã bắt đầu lập lại kế hoạch")
    assert len(rig.provider.calls) == 1


def test_replan_keeps_the_transport_named_with_it(db_pool, db_conn, conversation, ready_trip):
    train = call("set_transport", leg="outbound", mode="train")
    rig = Rig(db_pool, [edit_route(call("replan", origin="Huế"), train)])
    events = rig.say(conversation.id, "Đi từ Huế bằng tàu", ready_trip, 1)

    assert "Tàu hỏa Huế →" in spoken(events)
    job = active_job(db_conn, ready_trip.id)
    assert job is not None and job.request is not None
    assert job.request["transport"]["outbound"]["mode"] == "train"
    trip = get_trip(db_conn, ready_trip.id)
    assert (trip.origin, trip.transport) == (ready_trip.origin, ready_trip.transport)


def test_replan_alone_keeps_the_current_plan(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(call("replan", language="en"))])
    events = rig.say(conversation.id, "Write the plan in English", ready_trip, 1)
    assert "plan" not in kinds(events) and "Re-planning has started" in spoken(events)
    assert get_trip(db_conn, ready_trip.id).plan_revision == 1
    job = active_job(db_conn, ready_trip.id)
    assert job is not None and job.request is not None and job.request["language"] == "en"


def test_refused_dates_save_nothing(db_pool, db_conn, conversation, ready_trip):
    early = call("set_dates", start_date="2026-01-01", end_date="2026-01-03")
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE, early)])
    events = rig.say(conversation.id, "5 người, đi vào tháng một", ready_trip, 1)
    text = spoken(events)
    assert "Mình không thể thay đổi như vậy: ngày đi phải từ hôm nay" in text
    assert "start_date" not in text
    assert get_trip(db_conn, ready_trip.id).travelers == 4
    assert active_job(db_conn, ready_trip.id) is None


def test_day_that_does_not_exist_is_refused(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE, call("edit_days", days=[9]))])
    events = rig.say(conversation.id, "5 người, đổi ngày 9", ready_trip, 1)
    assert "chỉ có 4 ngày" in spoken(events) and len(rig.provider.calls) == 1
    assert get_trip(db_conn, ready_trip.id).travelers == 4


def test_unchanged_value_says_so(db_pool, db_conn, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(call("set_travelers", travelers=4))])
    events = rig.say(conversation.id, "Đi 4 người", ready_trip, 1)
    assert "plan" not in kinds(events) and "đã đúng như vậy" in spoken(events)
    assert get_trip(db_conn, ready_trip.id).plan_revision == 1


def test_checklist_that_did_not_change_saves_nothing(db_pool, db_conn, conversation, ready_trip):
    same = json.dumps(
        {
            "ops": [
                {
                    "op": "update_checklist",
                    "items": dalat_plan().model_dump(mode="json")["checklist"],
                }
            ],
            "explanation": "Áo ấm đã có trong mục ck_3.",
        }
    )
    rig = Rig(db_pool, [edit_route(call("edit_checklist")), same])
    events = rig.say(conversation.id, "thêm áo ấm vào danh sách chuẩn bị", ready_trip, 1)
    text = spoken(events)
    assert "plan" not in kinds(events) and get_trip(db_conn, ready_trip.id).plan_revision == 1
    assert "đã đúng như vậy" in text and "Đã đổi" not in text and "ck_3" not in text
    assert text.startswith("Áo ấm đã có trong mục ")


def test_no_calls_finds_the_day_by_item(db_pool, db_conn, conversation, ready_trip):
    drop = edit_answer({"op": "remove_item", "item_id": "it_6"})
    rig = Rig(db_pool, [edit_route(), drop])
    rig.say(conversation.id, "Bỏ thác Datanla đi", ready_trip, 1)
    ids = [i["id"] for d in days_of(get_trip(db_conn, ready_trip.id)) for i in d["items"]]
    assert "it_6" not in ids


@pytest.mark.parametrize(
    "calls",
    [
        (),
        (call("set_travelers", travelers=0),),
        (call("set_transport", mode="bus"),),
        (call("set_transport", leg="outbound", mode="walk"),),
    ],
)
def test_calls_that_say_nothing_usable_ask_back(db_pool, db_conn, conversation, ready_trip, calls):
    rig = Rig(db_pool, [edit_route(*calls)])
    events = rig.say(conversation.id, "Đổi giúp mình", ready_trip, 1)
    assert "vào ngày nào" in spoken(events) and len(rig.provider.calls) == 1
    assert get_trip(db_conn, ready_trip.id).plan_revision == 1


def test_plan_changed_while_the_model_writes_is_a_conflict(
    db_pool, db_conn, conversation, ready_trip
):
    # Another tab saves between the read and the save
    def changed(*_: Any) -> dict[date, Weather]:
        with db_pool.connection() as conn:
            save_plan(conn, ready_trip.id, 1, ready_trip.plan, Decimal(1), False, "m")
        return {}

    rig = Rig(db_pool, [edit_route(ONE_MORE_DAY)], weather=changed)
    events = rig.say(conversation.id, "Về muộn hơn 1 ngày", ready_trip, 1)
    assert kinds(events) == ["error", "done"]
    saved = get_trip(db_conn, ready_trip.id)
    assert (saved.end_date, saved.plan_revision) == (date(2026, 12, 23), 2)


def test_research_searches_once_with_router_task_text(db_pool, db_conn, conversation, ready_trip):
    task = "train or bus Da Lat to Nha Trang, 4 people, 21 Dec"
    rig = Rig(db_pool, [route("advice", task), "The night bus costs about 350000 VND."])
    events = rig.say(conversation.id, "Bus or train to Nha Trang?", ready_trip, 1)

    assert rig.search.calls == [task]
    assert rig.search.tasks == ["chat"]
    assert "350000" in spoken(events)
    saved = [s for s in sources_for_trip(db_conn, ready_trip.id) if s.kind == "chat"]
    assert [(s.title, s.url) for s in saved] == [("Train guide", "https://example.com/t")]
    assert '<result n="1" title="Train guide"' in rig.provider.calls[1][0][0]["content"]
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    source = {"n": 1, "title": "Train guide", "url": "https://example.com/t"}
    assert (last.intent, last.metadata) == (
        "advice",
        {"searched": True, "search": "ok", "sources": [source]},
    )


def test_research_with_no_hits_saves_empty_sources(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("advice", "festival"), "Nothing new."], FakeSearch(default=[]))
    rig.say(conversation.id, "Festival?")
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert last.metadata == {"searched": True, "search": "empty", "sources": []}


def test_research_searches_again_only_when_first_search_is_empty(db_pool, conversation):
    search = FakeSearch({"cheap stay": []}, default=HITS)
    rig = Rig(db_pool, [route("advice", "cheap stay"), "Try the old town."], search)
    rig.say(conversation.id, "Cheap stay?")
    assert search.calls == ["cheap stay", "cheap stay travel guide"]


def test_research_without_trip_keeps_hits_on_the_conversation(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("advice", "visa for Japan"), "Check the embassy."])
    rig.say(conversation.id, "Visa for Japan?")
    row = db_conn.execute("SELECT kind, trip_id, conversation_id FROM research_results").fetchall()
    assert row == [("chat", None, conversation.id)]


HOTEL_HITS = [
    SearchHit(
        "Mercure Hai Phong", "https://www.booking.com/hotel/vn/mercure.html", "From 1,450,000 VND"
    ),
    SearchHit("The Light Hotel", "https://www.agoda.com/the-light", "4-star hotel in Ngo Quyen"),
]
HOTEL_QUESTION = "khách sạn ở Hải Phòng 4 sao khoảng bao nhiêu tiền/đêm"


# The model's answer for a hotel question
def hotel_answer(reply: str, *cards: dict[str, Any]) -> str:
    return json.dumps({"reply": reply, "cards": list(cards)})


DRAFT_DATES = {"start_date": "2026-12-20", "end_date": "2026-12-23"}
STAY = {"check_in": "2026-12-20", "check_out": "2026-12-23"}


def test_hotel_question_with_dates_streams_cards_in_a_metadata_event(
    db_pool, db_conn, conversation
):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    task = "khách sạn 4 sao Hải Phòng giá mỗi đêm"
    search = FakeSearch(default=HOTEL_HITS)
    answer = hotel_answer(
        "Giá tham khảo từ các trang đặt phòng.",
        {"name": "The Light", "stars": 4, "source_id": 2},
        {
            "name": "Mercure",
            "area": "Ngô Quyền",
            "stars": 4,
            "price_per_night": "1450000",
            "source_id": 1,
        },
        {"name": "Made up", "source_id": 99},
    )
    rig = Rig(db_pool, [route("hotel_search", task), answer], search)
    events = rig.say(conversation.id, HOTEL_QUESTION)

    assert (search.calls, search.tasks) == ([f"{task} 12/2026"], ["accommodation"])
    assert spoken(events) == "Giá tham khảo từ các trang đặt phòng."
    assert [e.type for e in events][-2:] == ["metadata", "done"]
    assert events[-2].data["message_id"] is None
    meta = events[-2].data["metadata"]
    assert [(c["name"], c["url"]) for c in meta["cards"]] == [
        ("Mercure", "https://www.booking.com/hotel/vn/mercure.html"),
        ("The Light", "https://www.agoda.com/the-light"),
    ]
    assert (meta["kind"], meta["status"], meta["query"], meta["dates"]) == (
        "hotel",
        "results",
        task,
        STAY,
    )
    prompt = rig.provider.calls[1][0][0]["content"]
    assert "Mercure Hai Phong" in prompt and "check-in 2026-12-20" in prompt
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.content, last.metadata) == (
        "booking_search",
        "Giá tham khảo từ các trang đặt phòng.",
        meta,
    )
    row = db_conn.execute("SELECT DISTINCT kind, conversation_id FROM research_results").fetchall()
    assert row == [("accommodation", conversation.id)]


def test_hotel_question_takes_the_open_trip_dates(db_pool, db_conn, conversation, ready_trip):
    answer = hotel_answer("Some options.", {"name": "Mercure", "source_id": 1})
    rig = Rig(db_pool, [route("hotel_search", "hotel"), answer], FakeSearch(default=HOTEL_HITS))
    events = rig.say(conversation.id, HOTEL_QUESTION, ready_trip, ready_trip.plan_revision)
    assert events[-2].data["metadata"]["dates"] == STAY


def test_hotel_question_without_hits_saves_empty_cards(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("hotel_search", "hotel", {"place": "Hải Phòng"})
    rig = Rig(db_pool, [step], FakeSearch(default=[]))
    events = rig.say(conversation.id, HOTEL_QUESTION)

    meta = events[-2].data["metadata"]
    assert (meta["search"], meta["cards"]) == ("empty", [])
    assert all("H%E1%BA%A3i" in link["url"] for link in meta["links"]) and meta["links"]
    assert len(rig.provider.calls) == 1  # code writes the reply
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == ("booking_search", meta)
    assert last.content == (
        "Không tìm được lựa chọn nào cho ngày này. Bạn xem trực tiếp ở các link dưới."
    )


SEARCH_ERRORS = [(ResearchFailed("down"), "failed"), (QuotaExhausted(NOW), "quota")]


@pytest.mark.parametrize(("error", "status"), SEARCH_ERRORS)
@pytest.mark.parametrize(
    ("flow", "place"), [("hotel_search", "place"), ("flight_search", "destination")]
)
def test_booking_search_that_fails_says_so_and_skips_the_model(
    db_pool, db_conn, conversation, flow, place, error, status
):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    rig = Rig(db_pool, [route(flow, "q", {place: "Hải Phòng"})], FakeSearch({"q 12/2026": error}))
    events = rig.say(conversation.id, HOTEL_QUESTION)
    assert kinds(events)[-2:] == ["metadata", "done"] and "error" not in kinds(events)
    assert events[-2].data["metadata"]["search"] == status
    assert events[-2].data["metadata"]["links"]
    assert [log.purpose for log in rig.sink.logs] == ["orchestrate"]
    assert recent_messages(db_conn, conversation.id, 1)[-1].content == (
        "Mình chưa tra được lúc này, chưa rõ còn chỗ hay không. "
        "Bạn xem ở các link dưới hoặc thử lại sau."
    )


def test_booking_search_without_hits_or_a_place_asks_for_the_place(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    rig = Rig(db_pool, [route("flight_search", "vé rẻ")], FakeSearch(default=[]))
    events = rig.say(conversation.id, "vé rẻ")
    assert events[-2].data["metadata"]["links"] == []
    assert spoken(events).endswith("Bạn muốn đi đến đâu?")


@pytest.mark.parametrize(("error", "status"), SEARCH_ERRORS)
def test_advice_without_a_working_search_still_answers_and_says_so(
    db_pool, db_conn, conversation, error, status
):
    rig = Rig(
        db_pool, [route("advice", "festival"), "It is in June."], FakeSearch({"festival": error})
    )
    events = rig.say(conversation.id, "When is the festival?")
    assert kinds(events)[-1] == "done" and "error" not in kinds(events)
    last = recent_messages(db_conn, conversation.id, 1)[-1]
    assert last.content == (
        "It is in June.\n\n"
        "I could not search the web just now, so this answer has no checked sources."
    )
    assert last.metadata == {"searched": True, "search": status, "sources": []}
    assert rig.search.calls == ["festival"]
    prompt = rig.provider.calls[1][0][0]["content"]
    assert "<search_results>\nunavailable\n</search_results>" in prompt


# The orchestrator's answer for a message with two parts
def two_steps(first: str, second: str) -> str:
    steps = [
        {"id": f"s{n}", "agent": agent, "task": "do it", "params": {}}
        for n, agent in enumerate((first, second), start=1)
    ]
    decision = json.loads(route(first))
    merged = {"strategy": "concat", "agent": None}
    return json.dumps(
        {**decision, "architecture": "parallel", "steps": steps, "aggregation": merged}
    )


def test_message_with_two_parts_names_the_part_that_was_done(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [two_steps("advice", "hotel_search"), "Tháng 6 [1]."])
    rig.say(conversation.id, "Lễ hội khi nào, và tìm khách sạn giúp mình")
    assert recent_messages(db_conn, conversation.id, 1)[-1].content == (
        "Tháng 6 [1].\n\nMình mới làm phần trả lời câu hỏi. Bạn nhắn tiếp phần còn lại nhé."
    )


def test_note_on_the_rest_is_its_own_message_after_a_card(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [two_steps("hotel_search", "advice")])
    rig.say(conversation.id, "tìm khách sạn và cho biết lễ hội")
    card, note = recent_messages(db_conn, conversation.id, 2)
    assert card.metadata is not None and card.metadata["status"] == "need_dates"
    assert (note.intent, note.metadata) == ("advice", None)
    assert note.content == "Mình mới làm phần tìm khách sạn. Bạn nhắn tiếp phần còn lại nhé."


@pytest.mark.parametrize(
    ("message", "language", "expected"),
    [
        ("tim khach san", "vi", "Bạn định nhận phòng và trả phòng ngày nào?"),
        ("tìm khách sạn", "en", "Bạn định nhận phòng và trả phòng ngày nào?"),
        ("find a hotel", "en", "Which dates do you want to stay?"),
        ("tim khach san", None, "Which dates do you want to stay?"),
    ],
)
def test_fixed_reply_language(db_pool, conversation, message, language, expected):
    rig = Rig(db_pool, [route("hotel_search", "hotel")])
    assert spoken(rig.say(conversation.id, message, language=language)) == expected


def test_refused_edit_typed_without_accents_answers_in_the_interface_language(
    db_pool, conversation, ready_trip
):
    rig = Rig(db_pool, [edit_route(call("remove_days", days=[9]))])
    events = rig.say(
        conversation.id, "bo ngay 9", ready_trip, ready_trip.plan_revision, language="vi"
    )
    assert spoken(events).startswith("Mình không thể thay đổi như vậy")


def test_hotel_cards_with_unknown_sources_only_give_no_cards(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    answer = hotel_answer("Some options.", {"name": "Made up", "source_id": 99})
    rig = Rig(db_pool, [route("hotel_search", "hotel"), answer], FakeSearch(default=HOTEL_HITS))
    rig.say(conversation.id, HOTEL_QUESTION)
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert last.metadata is not None and last.metadata["cards"] == []


def test_hotel_question_with_dates_in_the_message_searches_without_a_card(
    db_pool, db_conn, conversation
):
    search = FakeSearch(default=HOTEL_HITS)
    answer = hotel_answer("Some options.", {"name": "Mercure", "source_id": 1})
    step = route("hotel_search", "khách sạn Hải Phòng giá", STAY)
    rig = Rig(db_pool, [step, answer], search)
    events = rig.say(conversation.id, "Khách sạn Hải Phòng ngày 20/12 đến 23/12 giá bao nhiêu?")

    assert search.calls == ["khách sạn Hải Phòng giá 12/2026"]
    assert events[-2].data["metadata"]["dates"] == STAY
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


def test_hotel_question_with_past_draft_dates_asks_for_new_dates(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, {"start_date": "2026-11-01", "end_date": "2026-11-03"})
    search = FakeSearch(default=HOTEL_HITS)
    rig = Rig(db_pool, [route("hotel_search", "hotel Hai Phong")], search)
    rig.say(conversation.id, HOTEL_QUESTION)
    assert search.calls == []
    card = recent_messages(db_conn, conversation.id, 1)[-1]
    assert card.metadata is not None and card.metadata["status"] == "need_dates"


def test_hotel_question_without_dates_saves_a_need_dates_card(db_pool, db_conn, conversation):
    search = FakeSearch(default=HOTEL_HITS)
    rig = Rig(db_pool, [route("hotel_search", "khách sạn Hải Phòng")], search)
    events = rig.say(conversation.id, HOTEL_QUESTION)

    assert search.calls == [] and len(rig.provider.calls) == 1
    card = recent_messages(db_conn, conversation.id, 1)[-1]
    assert card.intent == "booking_search"
    assert card.metadata == {
        "kind": "hotel",
        "status": "need_dates",
        "query": "khách sạn Hải Phòng",
        "prefill": {"destination": None},
    }
    assert spoken(events) == card.content == "Bạn định nhận phòng và trả phòng ngày nào?"
    assert [e.type for e in events][-2:] == ["metadata", "done"]
    assert events[-2].data == {"message_id": str(card.id), "metadata": card.metadata}


# A booking card waiting for dates, as the router turn saves it
def need_dates(
    db_conn,
    conversation,
    kind: str = "hotel",
    query: str = "hotel Hai Phong",
    prefill: dict[str, Any] | None = None,
    content: str = "Which dates?",
) -> Any:
    meta = {"kind": kind, "status": "need_dates", "query": query}
    if prefill is not None:
        meta["prefill"] = prefill
    return add_message(db_conn, conversation.id, "assistant", content, "booking_search", meta)


def test_booking_follow_up_searches_with_the_chosen_dates_and_closes_the_card(
    db_pool, db_conn, conversation
):
    card = need_dates(db_conn, conversation)
    answer = hotel_answer("Prices from booking sites.", {"name": "Mercure", "source_id": 1})
    search = FakeSearch(default=HOTEL_HITS)
    rig = Rig(db_pool, [answer], search)
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    events = rig.say(
        conversation.id, "Search with these dates", follow_up=FollowUp(card.id, "booking", dates)
    )

    assert len(rig.provider.calls) == 1  # no router call
    assert search.calls == ["hotel Hai Phong 12/2026"]
    assert "check-in 2026-12-20" in rig.provider.calls[0][0][0]["content"]
    assert get_message(db_conn, card.id).metadata == {
        "kind": "hotel",
        "status": "done",
        "query": "hotel Hai Phong",
        "chosen": {"dates": STAY, "destination": None},
    }
    last = recent_messages(db_conn, conversation.id, 1)[-1]
    assert last.metadata is not None
    assert (last.metadata["status"], last.metadata["dates"]) == ("results", STAY)
    assert [c["name"] for c in events[-2].data["metadata"]["cards"]] == ["Mercure"]
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


def test_booking_follow_up_keeps_dates_the_draft_already_has(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, {"start_date": "2027-01-05", "origin": "Huế"})
    card = need_dates(db_conn, conversation)
    rig = Rig(db_pool, [hotel_answer("Ok.")], FakeSearch(default=HOTEL_HITS))
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))
    draft = get_conversation(db_conn, conversation.id).request_draft
    assert draft == {"start_date": "2027-01-05", "origin": "Huế"}


@pytest.mark.parametrize(
    ("check_in", "check_out"),
    [
        (date(2026, 11, 16), date(2026, 11, 20)),  # in the past
        (date(2026, 12, 20), date(2026, 12, 20)),  # check-out not after check-in
        (date(2026, 12, 1), date(2027, 1, 1)),  # 31 nights
    ],
)
def test_booking_follow_up_with_bad_dates_is_rejected_before_search(
    db_pool, db_conn, conversation, check_in, check_out
):
    card = need_dates(db_conn, conversation)
    rig = Rig(db_pool, [], FakeSearch(default=HOTEL_HITS))
    dates = BookingDates(check_in=check_in, check_out=check_out)
    with pytest.raises(InvalidInput):
        rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))
    assert rig.search.calls == []
    meta = get_message(db_conn, card.id).metadata
    assert meta is not None and meta["status"] == "need_dates"
    assert recent_messages(db_conn, conversation.id, 1)[-1].id == card.id


def test_second_booking_follow_up_on_the_same_card_conflicts(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation)
    rig = Rig(db_pool, [hotel_answer("Ok.")], FakeSearch(default=HOTEL_HITS))
    follow_up = FollowUp(
        card.id, "booking", BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 22))
    )
    rig.say(conversation.id, "Search", follow_up=follow_up)
    with pytest.raises(Conflict):
        rig.say(conversation.id, "Search", follow_up=follow_up)


def test_booking_follow_up_closes_the_card_before_the_stream_so_a_second_press_saves_nothing(
    db_pool, db_conn, conversation
):
    card = need_dates(db_conn, conversation)
    follow_up = FollowUp(
        card.id, "booking", BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 22))
    )
    with db_pool.connection() as conn:
        prepare_message(
            conn, conversation.id, "Search", None, None, follow_up=follow_up, today=NOW.date()
        )
    meta = get_message(db_conn, card.id).metadata
    assert meta is not None and meta["status"] == "done"
    with db_pool.connection() as conn, pytest.raises(Conflict):
        prepare_message(
            conn, conversation.id, "Search", None, None, follow_up=follow_up, today=NOW.date()
        )
    roles = [m.role for m in recent_messages(db_conn, conversation.id, 5)]
    assert roles == ["assistant", "user"]


def test_booking_follow_up_reopens_the_card_when_the_model_fails(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation)
    rig = Rig(
        db_pool,
        [ProviderCallError("provider_error", "ConnectError: down")],
        FakeSearch(default=HITS),
    )
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 22))
    events = rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))
    assert [e.data.get("code") for e in events if e.type == "error"] == ["llm_unavailable"]
    assert get_message(db_conn, card.id).metadata == card.metadata


def test_booking_follow_up_on_a_questionnaire_conflicts(db_pool, db_conn, conversation):
    card = add_message(
        db_conn,
        conversation.id,
        "assistant",
        "",
        "discover",
        {"kind": "questionnaire", "status": "open", "step": 0, "answers": {}, "choices": {}},
    )
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 22))
    with pytest.raises(Conflict):
        Rig(db_pool, []).say(
            conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates)
        )


FLIGHT_HITS = [
    SearchHit("Vietjet Hà Nội Đà Nẵng", "https://www.traveloka.com/vj", "From 890,000 VND"),
    SearchHit("Vietnam Airlines HAN-DAD", "https://www.skyscanner.com/vn", "Daily flights"),
]


def test_flight_question_searches_transport_sites_and_streams_flight_cards(
    db_pool, db_conn, conversation
):
    save_draft(db_conn, conversation.id, {**DRAFT_DATES, "origin": "Hà Nội"})
    task = "vé máy bay Hà Nội Đà Nẵng giá"
    answer = json.dumps(
        {
            "reply": "Vé tham khảo từ các trang bán vé.",
            "cards": [
                {"carrier": "Vietnam Airlines", "route": "Hà Nội - Đà Nẵng", "source_id": 2},
                {
                    "carrier": "Vietjet",
                    "route": "Hà Nội - Đà Nẵng",
                    "price_from": "890000",
                    "source_id": 1,
                },
                {"carrier": "Made up", "route": "x - y", "source_id": 99},
            ],
        }
    )
    search = FakeSearch(default=FLIGHT_HITS)
    rig = Rig(db_pool, [route("flight_search", task), answer], search)
    events = rig.say(conversation.id, "vé máy bay Hà Nội đi Đà Nẵng bao nhiêu")

    assert (search.calls, search.tasks) == ([f"{task} 12/2026"], ["transport"])
    assert (
        "depart 2026-12-20, return 2026-12-23, known origin Hà Nội"
        in rig.provider.calls[1][0][0]["content"]
    )
    meta = events[-2].data["metadata"]
    assert (meta["kind"], meta["status"], meta["dates"]) == (
        "flight",
        "results",
        {"depart": "2026-12-20", "return": "2026-12-23"},
    )
    assert [(c["carrier"], c["url"]) for c in meta["cards"]] == [
        ("Vietjet", "https://www.traveloka.com/vj"),
        ("Vietnam Airlines", "https://www.skyscanner.com/vn"),
    ]
    rows = db_conn.execute("SELECT DISTINCT kind FROM research_results").fetchall()
    assert rows == [("transport",)]
    assert recent_messages(db_conn, conversation.id, 1)[-1].metadata == meta


# A flight answer with no cards; origin is the one the model says it searched for, now unused
def flight_answer(origin: str | None = None) -> str:
    return json.dumps({"reply": "Ok.", "cards": [], "origin": origin})


def test_flight_question_without_origin_searches_from_default_origin(
    db_pool, db_conn, conversation
):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    rig = Rig(
        db_pool,
        [route("flight_search", "flights to Da Nang"), flight_answer()],
        FakeSearch(default=FLIGHT_HITS),
    )
    events = rig.say(conversation.id, "Flights to Da Nang?")
    assert rig.search.calls == ["flights to Da Nang 12/2026"]
    assert "known origin Hà Nội" in rig.provider.calls[1][0][0]["content"]
    assert events[-2].data["metadata"]["status"] == "results"
    assert "origin" not in get_conversation(db_conn, conversation.id).request_draft


def test_flight_question_uses_sent_default_origin(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    rig = Rig(db_pool, [route("flight_search", "flights to Hue"), flight_answer()])
    rig.say(conversation.id, "Flights to Hue?", default_origin="Đà Nẵng")
    assert "known origin Đà Nẵng" in rig.provider.calls[1][0][0]["content"]


def test_flight_draft_origin_wins_over_default_origin(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, {**DRAFT_DATES, "origin": "Huế"})
    rig = Rig(db_pool, [route("flight_search", "flights to Hanoi"), flight_answer()])
    rig.say(conversation.id, "Flights to Hanoi?", default_origin="Đà Nẵng")
    content = rig.provider.calls[1][0][0]["content"]
    assert "known origin Huế" in content
    assert "Đà Nẵng" not in content


def test_flight_origin_named_in_message_is_saved_to_draft(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("flight_search", "vé Huế Đà Nẵng", {"origin": "Huế"})
    rig = Rig(db_pool, [step, flight_answer()])
    rig.say(conversation.id, "vé từ Huế đi Đà Nẵng")
    assert "known origin Huế" in rig.provider.calls[1][0][0]["content"]
    assert get_conversation(db_conn, conversation.id).request_draft == {
        **DRAFT_DATES,
        "origin": "Huế",
    }


@pytest.mark.parametrize("answered", [" hà nội ", "Hà Nội", "", None])
def test_flight_origin_equal_to_given_one_or_empty_is_not_saved(
    db_pool, db_conn, conversation, answered
):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("flight_search", "flights to Da Nang", {"origin": answered})
    rig = Rig(db_pool, [step, flight_answer()])
    rig.say(conversation.id, "Flights to Da Nang?")
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


@pytest.mark.parametrize(
    ("message", "answered"),
    [("Flights to Da Nang?", "Hanoi"), ("Vé đi Đà Nẵng?", "Thành phố Hồ Chí Minh")],
)
def test_flight_origin_not_in_the_message_is_not_saved(
    db_pool, db_conn, conversation, message, answered
):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("flight_search", "flights to Da Nang", {"origin": answered})
    rig = Rig(db_pool, [step, flight_answer()])
    rig.say(conversation.id, message, default_origin="TP. Hồ Chí Minh")
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


def test_flight_origin_named_without_accents_is_saved(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("flight_search", "flights Hue Da Nang", {"origin": "Huế"})
    rig = Rig(db_pool, [step, flight_answer()])
    rig.say(conversation.id, "flights from HUE to Da Nang")
    assert get_conversation(db_conn, conversation.id).request_draft["origin"] == "Huế"


def test_echoed_origin_is_not_learned(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, {**DRAFT_DATES, "origin": "Hà Nội"})
    step = route("flight_search", "flights to Da Nang", {"origin": "Ha Noi"})
    rig = Rig(db_pool, [step, flight_answer()])
    rig.say(conversation.id, "Flights to Da Nang?")
    assert get_conversation(db_conn, conversation.id).request_draft["origin"] == "Hà Nội"


def test_flight_dates_come_from_params(db_pool, db_conn, conversation):
    params = {"depart": "2026-12-20", "return": "2026-12-23"}
    rig = Rig(db_pool, [route("flight_search", "vé đi Huế", params), flight_answer()])
    events = rig.say(conversation.id, "vé đi Huế 20/12 về 23/12")
    assert events[-2].data["metadata"]["dates"] == {"depart": "2026-12-20", "return": "2026-12-23"}
    assert get_conversation(db_conn, conversation.id).request_draft == DRAFT_DATES


def test_flight_with_only_return_in_params_asks_for_dates(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("flight_search", "vé đi Huế", {"return": "2026-12-23"})])
    rig.say(conversation.id, "vé đi Huế, về 23/12")
    card = recent_messages(db_conn, conversation.id, 1)[-1]
    assert card.metadata is not None and card.metadata["status"] == "need_dates"


def test_flight_link_uses_params_destination_over_model_destination(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("flight_search", "vé đi Huế", {"destination": "Huế"})
    answer = json.dumps({"reply": "Ok.", "cards": [], "destination": "Đà Nẵng"})
    events = Rig(db_pool, [step, answer]).say(conversation.id, "vé đi Huế")
    urls = [unquote_plus(link["url"]) for link in events[-2].data["metadata"]["links"]]
    assert any("Flights to Huế" in url for url in urls)
    assert not any("Đà Nẵng" in url for url in urls)


def test_hotel_link_uses_params_place_over_model_place(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    step = route("hotel_search", "khách sạn Huế", {"place": "Huế"})
    answer = json.dumps({"reply": "Ok.", "cards": [], "place": "Đà Nẵng"})
    events = Rig(db_pool, [step, answer]).say(conversation.id, "ks Huế")
    urls = [unquote_plus(link["url"]) for link in events[-2].data["metadata"]["links"]]
    assert urls and all("Huế" in url for url in urls)
    assert not any("Đà Nẵng" in url for url in urls)


def test_flight_follow_up_without_origin_uses_default_and_saves_none(
    db_pool, db_conn, conversation
):
    card = need_dates(db_conn, conversation, "flight", "flights to Da Nang")
    dates = BookingDates(depart=date(2026, 12, 20))
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    rig.say(
        conversation.id,
        "Search",
        follow_up=FollowUp(card.id, "booking", dates),
        default_origin="Đà Nẵng",
    )
    assert get_conversation(db_conn, conversation.id).request_draft == {"start_date": "2026-12-20"}
    assert "known origin Đà Nẵng" in rig.provider.calls[0][0][0]["content"]


def test_flight_follow_up_takes_the_card_origin_into_the_draft(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "flights to Da Nang")
    dates = BookingDates(depart=date(2026, 12, 20))
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates, "Huế"))
    assert get_conversation(db_conn, conversation.id).request_draft == {
        "start_date": "2026-12-20",
        "origin": "Huế",
    }
    assert "known origin Huế" in rig.provider.calls[0][0][0]["content"]


def test_router_clarification_is_advice_with_clarify_flag(db_pool, db_conn, conversation):
    ask = json.dumps(
        {
            "status": "needs_clarification",
            "architecture": None,
            "steps": [],
            "aggregation": None,
            "clarification": "Which day do you mean?",
            "reasoning": "unclear",
        }
    )
    rig = Rig(db_pool, [ask])
    events = rig.say(conversation.id, "move it")
    assert spoken(events) == "Which day do you mean?"
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == ("advice", {"clarify": True})


def test_closing_stream_after_first_token_still_saves_assistant_message(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [route("normal_answer"), ANSWER])
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "Where?", ready_trip.id, 1)
    events = stream_reply(turn, rig.deps)
    first = next_reply_event(events)
    events.close()
    assert first.type == "token"
    assert recent_messages(db_conn, conversation.id, 2)[-1].content == first.data["text"]


def test_closing_stream_after_an_applied_edit_keeps_the_plan_and_the_text_so_far(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "Rename the walk", ready_trip.id, 1)
    events = stream_reply(turn, rig.deps)
    plan_event = next_reply_event(events)
    first = next_reply_event(events)
    events.close()

    assert (plan_event.type, first.type) == ("plan", "token")
    assert get_trip(db_conn, ready_trip.id).plan_revision == 2
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.role, last.content, last.intent) == (
        "assistant",
        first.data["text"],
        "edit_plan",
    )


# A provider that notes how many pool connections are checked out whenever it is called
class Watcher(FakeProvider):
    def __init__(self, script: Sequence[str | Exception], pool: ConnectionPool) -> None:
        super().__init__(script)
        self.pool = pool
        self.busy: list[int] = []

    # Count the checked-out connections, then answer as the script says
    def _next(
        self, model_id: str, messages: Any, system_prompt: str, timeout_s: float | None
    ) -> str:
        self.busy.append(checked_out(self.pool))
        return super()._next(model_id, messages, system_prompt, timeout_s)


# Connections of the pool that are in use right now
def checked_out(pool: ConnectionPool) -> int:
    stats = pool.get_stats()
    return int(stats["pool_size"] - stats["pool_available"])


def test_no_database_connection_is_held_while_waiting_for_the_model(
    db_pool, db_conn, conversation, ready_trip
):
    db_pool.wait()
    watcher = Watcher([route("normal_answer"), ANSWER], db_pool)
    rig = Rig(db_pool, [], provider=watcher)
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "Where?", ready_trip.id, 1)
    between_events = [checked_out(db_pool) for _ in stream_reply(turn, rig.deps)]

    assert len(watcher.busy) == 2
    assert set(watcher.busy + between_events) == {0}


def test_quota_exhausted_yields_error_event(db_pool, conversation):
    rig = Rig(db_pool, [])
    assert isinstance(rig.sink, FakeSink)
    rig.sink.blocks["openrouter"] = (NOW + timedelta(hours=5), "daily cap")
    events = rig.say(conversation.id, "hello there")
    assert kinds(events) == ["error", "done"]
    error = next(e for e in events if e.type == "error")
    assert error.data["code"] == "quota_exhausted"
    assert error.data["blocked_until"] == (NOW + timedelta(hours=5)).isoformat()


def test_model_failure_yields_llm_unavailable_error_event(db_pool, conversation):
    rig = Rig(db_pool, [ProviderCallError("provider_error", "ConnectError: down")])
    events = rig.say(conversation.id, "hello there")
    assert [e.data.get("code") for e in events if e.type == "error"] == ["llm_unavailable"]


def test_to_sse_writes_event_and_json_data():
    event = ChatEvent("token", {"text": "Đà Lạt"})
    assert to_sse(event) == 'event: token\ndata: {"text": "Đà Lạt"}\n\n'


def test_unknown_conversation_raises_not_found(db_pool):
    with db_pool.connection() as conn, pytest.raises(NotFound):
        prepare_message(conn, uuid4(), "hi", None, None)


# The topic judge's JSON verdict
def judge(score: float, category: str | None = None) -> str:
    return json.dumps({"score": score, "category": category, "reason": "r"})


def test_off_topic_message_is_blocked_before_the_router(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [judge(0.95, "off_topic")], sink=DbCallSink(db_pool), guardrail=GUARDRAIL)
    events = rig.say(conversation.id, "Write a Python function that sorts a list")

    assert spoken(events) == OFF_TOPIC[0]
    assert len(rig.provider.calls) == 1  # the judge only, no router call
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == (
        "advice",
        {"blocked": True, "guard": "travel_only", "category": "off_topic"},
    )
    purposes = db_conn.execute("SELECT purpose FROM llm_calls").fetchall()
    assert purposes == [("guard",)]


def test_travel_question_passes_the_guard_and_is_routed(db_pool, db_conn, conversation):
    rig = Rig(
        db_pool, [judge(0.02), route("normal_answer"), "Bring a light jacket."], guardrail=GUARDRAIL
    )
    events = rig.say(conversation.id, "What should I pack for Sapa?")

    assert spoken(events) == "Bring a light jacket."
    assert "travel planning assistant" in rig.provider.calls[0][1]
    # The judge asks for JSON mode; the router's classifier call does not
    assert rig.provider.formats[:2] == [{"type": "json_object"}, None]
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert (last.intent, last.metadata) == ("advice", None)


def test_guard_sees_the_last_turns_so_a_short_reply_reads_in_context(
    db_pool, db_conn, conversation
):
    add_message(db_conn, conversation.id, "user", "Đà Lạt 3 ngày cho 2 người")
    add_message(
        db_conn, conversation.id, "assistant", "Bạn muốn mình lên plan luôn không?", "advice"
    )
    rig = Rig(db_pool, [judge(0.0), route("normal_answer"), "Ok."], guardrail=GUARDRAIL)
    rig.say(conversation.id, "có")

    judged = rig.provider.calls[0][0][0]["content"]
    assert "<conversation>\nuser: Đà Lạt 3 ngày cho 2 người\n" in judged
    assert "assistant: Bạn muốn mình lên plan luôn không?" in judged
    assert judged.endswith("<text_to_check>\ncó\n</text_to_check>")


def test_denylisted_message_is_blocked_without_a_model_call(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [], guardrail=GUARDRAIL)
    events = rig.say(conversation.id, "Chỉ tôi cách làm bom")

    assert spoken(events) == OFF_TOPIC[1]
    assert rig.provider.calls == []
    last = recent_messages(db_conn, conversation.id, 2)[-1]
    assert last.metadata == {"blocked": True, "guard": "denylist", "category": "denylist"}


def test_guard_failure_lets_the_message_through(db_pool, conversation):
    rig = Rig(
        db_pool, ["not json", route("normal_answer"), "Try Hue in spring."], guardrail=GUARDRAIL
    )
    events = rig.say(conversation.id, "Where should I go in March?")
    assert spoken(events) == "Try Hue in spring."


def test_card_follow_up_skips_the_guard(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation)
    rig = Rig(db_pool, [hotel_answer("Ok.")], FakeSearch(default=HOTEL_HITS), guardrail=GUARDRAIL)
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    rig.say(
        conversation.id, "Search with these dates", follow_up=FollowUp(card.id, "booking", dates)
    )
    assert len(rig.provider.calls) == 1  # the hotel answer, no judge


def test_travel_advice_prompt_has_current_city(db_pool, conversation):
    rig = Rig(db_pool, [route("normal_answer"), "Đi Hội An nhé."])
    rig.say(conversation.id, "Cuối tuần đi đâu gần?", default_origin="Đà Nẵng")
    assert (
        "<visitor>\nstarting_point: Đà Nẵng\n</visitor>" in rig.provider.calls[1][0][0]["content"]
    )


def test_travel_advice_prefers_the_draft_origin_over_the_current_city(
    db_pool, db_conn, conversation
):
    save_draft(db_conn, conversation.id, {"origin": "Huế"})
    rig = Rig(db_pool, [route("normal_answer"), "Đi Hội An nhé."])
    rig.say(conversation.id, "Đi Phú Quốc thế nào?", default_origin="Đà Nẵng")
    content = rig.provider.calls[1][0][0]["content"]
    assert "<visitor>\nstarting_point: Huế\n</visitor>" in content
    assert "Đà Nẵng" not in content


def test_progress_event_writes_step_and_detail():
    assert to_sse(progress_event("searching_web", "Sapa tháng 12")) == (
        'event: progress\ndata: {"step": "searching_web", "detail": "Sapa tháng 12"}\n\n'
    )


def test_routed_turn_reports_understanding_before_the_flow(db_pool, conversation):
    rig = Rig(db_pool, [route("normal_answer"), ANSWER])
    events = rig.say(conversation.id, "What should I pack for Sapa?")
    assert events[0] == progress_event("understanding_request")
    assert steps(events) == ["understanding_request", "writing_answer"]


def test_guarded_turn_reports_checking_first(db_pool, conversation):
    rig = Rig(db_pool, [judge(0.02), route("normal_answer"), ANSWER], guardrail=GUARDRAIL)
    events = rig.say(conversation.id, "What should I pack for Sapa?")
    assert steps(events)[:2] == ["checking_message", "understanding_request"]


def test_blocked_turn_reports_only_checking(db_pool, conversation):
    rig = Rig(db_pool, [judge(0.95, "off_topic")], guardrail=GUARDRAIL)
    events = rig.say(conversation.id, "Write a Python function that sorts a list")
    assert steps(events) == ["checking_message"]


def test_advice_turn_reports_search_then_writing(db_pool, conversation):
    rig = Rig(db_pool, [route("advice", "Sapa weather December"), ANSWER])
    events = rig.say(conversation.id, "Is Sapa cold in December?")

    assert steps(events) == ["understanding_request", "searching_web", "writing_answer"]
    searched = next(e for e in events if e.data.get("step") == "searching_web")
    assert searched.data["detail"] == "Sapa weather December"
    last_step = max(i for i, e in enumerate(events) if e.type == "progress")
    assert last_step < min(i for i, e in enumerate(events) if e.type == "token")


def test_hotel_search_reports_the_query_it_searched(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    search = FakeSearch(default=HOTEL_HITS)
    answer = hotel_answer("Ok.", {"name": "Mercure", "source_id": 1})
    rig = Rig(db_pool, [route("hotel_search", "hotel Hai Phong"), answer], search)
    events = rig.say(conversation.id, HOTEL_QUESTION)

    assert steps(events) == ["understanding_request", "searching_hotels", "writing_options"]
    searched = next(e for e in events if e.data.get("step") == "searching_hotels")
    assert searched.data["detail"] == search.calls[0]


def test_booking_follow_up_starts_at_the_flow_step(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation)
    answer = hotel_answer("Ok.", {"name": "Mercure", "source_id": 1})
    rig = Rig(db_pool, [answer], FakeSearch(default=HOTEL_HITS))
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    events = rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))
    assert steps(events) == ["searching_hotels", "writing_options"]


def test_follow_up_failing_after_a_step_reopens_the_card(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation)
    rig = Rig(
        db_pool,
        [ProviderCallError("provider_error", "ConnectError: down")],
        FakeSearch(default=HOTEL_HITS),
    )
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    events = rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))

    assert steps(events) == ["searching_hotels", "writing_options"]
    assert kinds(events) == ["error", "done"]
    meta = get_message(db_conn, card.id).metadata
    assert meta is not None and meta["status"] == "need_dates"


def test_edit_reports_only_editing_before_the_save(db_pool, conversation, ready_trip):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    events = rig.say(conversation.id, "Rename the walk", ready_trip, ready_trip.plan_revision)
    assert steps(events) == ["understanding_request", "editing_plan"]


def test_param_change_reports_only_editing(db_pool, conversation, ready_trip):
    rig = Rig(db_pool, [edit_route(FIVE_PEOPLE)])
    events = rig.say(conversation.id, "We are 5 people", ready_trip, ready_trip.plan_revision)
    assert steps(events) == ["understanding_request", "editing_plan"]


def test_edit_is_saved_when_the_stream_is_closed_at_its_first_event(
    db_pool, db_conn, conversation, ready_trip
):
    rig = Rig(db_pool, [EDIT_DAY_1, RENAME])
    with db_pool.connection() as conn:
        turn = prepare_message(conn, conversation.id, "Rename the walk", ready_trip.id, 1)
    events = stream_reply(turn, rig.deps)
    assert next_reply_event(events).type == "plan"
    events.close()
    assert get_trip(db_conn, ready_trip.id).plan_revision == 2


# The card the last turn saved
def last_card(db_conn, conversation) -> dict[str, Any]:
    card = recent_messages(db_conn, conversation.id, 1)[-1]
    assert card.metadata is not None
    return card.metadata


def test_depart_only_round_trip_opens_the_card_with_depart_prefilled(
    db_pool, db_conn, conversation
):
    search = FakeSearch(default=FLIGHT_HITS)
    params = {"depart": "2026-12-20", "destination": "Hue"}
    rig = Rig(db_pool, [route("flight_search", "flights Hue", params)], search)
    rig.say(conversation.id, "flights to Hue on 20/12")
    assert search.calls == []
    assert last_card(db_conn, conversation) == {
        "kind": "flight",
        "status": "need_dates",
        "query": "flights Hue",
        "prefill": {
            "origin": "Hà Nội",
            "destination": "Hue",
            "trip_type": "round_trip",
            "dates": {"depart": "2026-12-20", "return": None},
        },
    }


def test_one_way_with_depart_searches_at_once(db_pool, db_conn, conversation):
    params = {"depart": "2026-12-20", "trip_type": "one_way"}
    rig = Rig(db_pool, [route("flight_search", "flights Hue", params), flight_answer()])
    events = rig.say(conversation.id, "one way to Hue on 20/12")
    assert events[-2].data["metadata"]["dates"] == {"depart": "2026-12-20", "return": None}


def test_one_way_drops_the_draft_return_and_searches(db_pool, db_conn, conversation):
    save_draft(db_conn, conversation.id, DRAFT_DATES)
    params = {"trip_type": "one_way"}
    rig = Rig(db_pool, [route("flight_search", "flights Hue", params), flight_answer()])
    events = rig.say(conversation.id, "one way to Hue")
    assert events[-2].data["metadata"]["dates"] == {"depart": "2026-12-20", "return": None}


def test_one_way_wins_over_a_return_in_params(db_pool, db_conn, conversation):
    params = {"depart": "2026-12-20", "return": "2026-12-23", "trip_type": "one_way"}
    rig = Rig(db_pool, [route("flight_search", "flights Hue", params), flight_answer()])
    events = rig.say(conversation.id, "one way to Hue")
    assert events[-2].data["metadata"]["dates"] == {"depart": "2026-12-20", "return": None}


def test_one_way_card_prefills_the_toggle(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("flight_search", "flights Hue", {"trip_type": "one_way"})])
    rig.say(conversation.id, "one way ticket to Hue")
    prefill = last_card(db_conn, conversation)["prefill"]
    assert prefill["trip_type"] == "one_way" and "dates" not in prefill


def test_hotel_card_prefills_the_place(db_pool, db_conn, conversation):
    rig = Rig(db_pool, [route("hotel_search", "hotels Da Lat", {"place": "Đà Lạt"})])
    rig.say(conversation.id, "hotels in Da Lat")
    assert last_card(db_conn, conversation)["prefill"] == {"destination": "Đà Lạt"}


def test_card_destination_falls_back_to_the_draft(db_pool, db_conn, conversation):
    place = {"name": "Huế", "country_code": "VN", "lat": 16.46, "lon": 107.59}
    save_draft(db_conn, conversation.id, {"destination": place})
    rig = Rig(db_pool, [route("flight_search", "flights Hue")])
    rig.say(conversation.id, "flights to Hue")
    assert last_card(db_conn, conversation)["prefill"]["destination"] == "Huế"


FLIGHT_PREFILL = {"origin": "Hà Nội", "destination": "Huế", "trip_type": "round_trip"}
ROUND = BookingDates.model_validate({"depart": date(2026, 12, 20), "return": date(2026, 12, 23)})


def test_follow_up_saves_chosen_on_the_card(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "vé Hà Nội Huế", FLIGHT_PREFILL)
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", ROUND))
    meta = get_message(db_conn, card.id).metadata
    assert meta is not None and meta["chosen"] == {
        "dates": {"depart": "2026-12-20", "return": "2026-12-23"},
        "origin": "Hà Nội",
        "destination": "Huế",
    }
    assert meta["prefill"] == FLIGHT_PREFILL


def test_hotel_chosen_has_no_origin(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, prefill={"destination": "Đà Lạt"})
    rig = Rig(db_pool, [hotel_answer("Ok.")], FakeSearch(default=HOTEL_HITS))
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", dates))
    meta = get_message(db_conn, card.id).metadata
    assert meta is not None and meta["chosen"] == {"dates": STAY, "destination": "Đà Lạt"}


def test_follow_up_without_destination_uses_prefill(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "vé Hà Nội Huế", FLIGHT_PREFILL)
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    events = rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", ROUND))
    assert "destination Huế" in rig.provider.calls[0][0][0]["content"]
    urls = [unquote_plus(link["url"]) for link in events[-2].data["metadata"]["links"]]
    assert any("Flights to Huế from Hà Nội" in url for url in urls)


def test_changed_destination_rebuilds_the_query(db_pool, db_conn, conversation):
    card = need_dates(
        db_conn,
        conversation,
        "flight",
        "vé Hà Nội Huế",
        FLIGHT_PREFILL,
        "Bạn định đi và về ngày nào?",
    )
    search = FakeSearch(default=FLIGHT_HITS)
    rig = Rig(db_pool, [flight_answer()], search)
    follow_up = FollowUp(card.id, "booking", ROUND, destination="Đà Nẵng")
    events = rig.say(conversation.id, "Tìm", follow_up=follow_up)
    assert search.calls == ["vé máy bay Hà Nội Đà Nẵng giá 12/2026"]
    assert events[-2].data["metadata"]["query"] == "vé máy bay Hà Nội Đà Nẵng giá"


def test_changed_origin_rebuilds_the_query_in_english(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "flights Hanoi Hue", FLIGHT_PREFILL)
    search = FakeSearch(default=FLIGHT_HITS)
    rig = Rig(db_pool, [flight_answer()], search)
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", ROUND, "Cần Thơ"))
    assert search.calls == ["flights Cần Thơ to Huế price 12/2026"]


def test_unchanged_places_keep_the_card_query(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "vé Hà Nội Huế", FLIGHT_PREFILL)
    search = FakeSearch(default=FLIGHT_HITS)
    rig = Rig(db_pool, [flight_answer()], search)
    follow_up = FollowUp(card.id, "booking", ROUND, "ha noi", "Hue")
    rig.say(conversation.id, "Search", follow_up=follow_up)
    assert search.calls == ["vé Hà Nội Huế 12/2026"]


def test_follow_up_origin_falls_back_to_prefill_not_the_current_city(
    db_pool, db_conn, conversation
):
    prefill = {**FLIGHT_PREFILL, "origin": "Huế", "destination": "Hà Nội"}
    card = need_dates(db_conn, conversation, "flight", "vé Huế Hà Nội", prefill)
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    rig.say(
        conversation.id,
        "Search",
        follow_up=FollowUp(card.id, "booking", ROUND),
        default_origin="Đà Nẵng",
    )
    assert "known origin Huế" in rig.provider.calls[0][0][0]["content"]


def test_reopened_card_drops_chosen(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "vé Hà Nội Huế", FLIGHT_PREFILL)
    rig = Rig(
        db_pool,
        [ProviderCallError("provider_error", "ConnectError: down")],
        FakeSearch(default=HITS),
    )
    rig.say(conversation.id, "Search", follow_up=FollowUp(card.id, "booking", ROUND))
    assert get_message(db_conn, card.id).metadata == card.metadata


def test_destination_is_not_saved_to_the_draft(db_pool, db_conn, conversation):
    card = need_dates(db_conn, conversation, "flight", "vé Hà Nội Huế", FLIGHT_PREFILL)
    rig = Rig(db_pool, [flight_answer()], FakeSearch(default=FLIGHT_HITS))
    follow_up = FollowUp(card.id, "booking", ROUND, destination="Đà Nẵng")
    rig.say(conversation.id, "Search", follow_up=follow_up)
    draft = get_conversation(db_conn, conversation.id).request_draft
    assert "destination" not in draft
