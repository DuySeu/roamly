from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from core.constants import ModelId
from db.repositories.messages import MessageRow
from domain.plan_edit import EditScope
from models.model_router import CallContext, ModelRouter
from planning.plan_editor import LANGUAGE_NAMES, compact_days, compact_plan, propose_edit
from tests.fakes import FakeProvider, FakeSink
from tests.fixtures.builders import bangkok_plan, dalat_plan, dalat_request

MODEL = ModelId.LING_3_2_FLASH
PLAN = dalat_plan()
REQ = dalat_request()
CTX = CallContext()
DAY1 = EditScope(days=frozenset({date(2026, 12, 20)}))
DAY2 = EditScope(days=frozenset({date(2026, 12, 21)}))


# A router whose only model answers from the provider
def make_router(provider: FakeProvider) -> ModelRouter:
    return ModelRouter(
        llm=provider,
        models={"edit_plan": [MODEL], "repair": [MODEL]},
        sink=FakeSink(),
        reset_hour_utc=0,
        now=lambda: datetime(2026, 11, 16, 15, 0, tzinfo=UTC),
    )


# An edit answer as the model would write it
def answer(*ops: dict[str, Any]) -> str:
    return json.dumps({"ops": list(ops), "explanation": "Done."})


GOOD = answer({"op": "update_item", "item_id": "it_3", "changes": {"title": "Cafe by the lake"}})
UNKNOWN_ID = answer({"op": "remove_item", "item_id": "it_999"})
BACKWARDS_ITEM = answer(
    {
        "op": "add_item",
        "date": "2026-12-20",
        "item": {
            "title": "Late tea",
            "category": "food",
            "start_time": "15:00",
            "end_time": "14:00",
        },
    }
)


def test_valid_edit_is_returned_after_one_call():
    provider = FakeProvider([GOOD])
    result = propose_edit(make_router(provider), REQ, PLAN, DAY1, [], "rename it_3", CTX)
    assert result.value.ops[0].op == "update_item"
    assert result.value.explanation == "Done."
    assert len(provider.calls) == 1


def test_edit_with_unknown_id_is_repaired_once():
    provider = FakeProvider([UNKNOWN_ID, GOOD])
    result = propose_edit(make_router(provider), REQ, PLAN, DAY1, [], "drop it_999", CTX)
    assert result.value.ops[0].op == "update_item"
    assert len(provider.calls) == 2
    assert "unknown item id it_999" in provider.calls[1][0][-1]["content"]


def test_edit_that_breaks_plan_rules_is_repaired_once():
    provider = FakeProvider([BACKWARDS_ITEM, GOOD])
    result = propose_edit(make_router(provider), REQ, PLAN, DAY1, [], "add late tea", CTX)
    assert result.value.ops[0].op == "update_item"
    assert "ends before it starts" in provider.calls[1][0][-1]["content"]


def test_edit_of_another_day_is_repaired_once():
    provider = FakeProvider([GOOD, answer({"op": "remove_item", "item_id": "it_7"})])
    result = propose_edit(make_router(provider), REQ, PLAN, DAY2, [], "drop lunch", CTX)
    assert result.value.ops[0].op == "remove_item"
    assert "2026-12-20 is not a day you may change" in provider.calls[1][0][-1]["content"]


def test_only_the_days_in_scope_are_shown_in_full():
    text = compact_days(PLAN, DAY2)
    ids = re.findall(r"\bit_\d+\b", text)
    assert ids == ["it_5", "it_6", "it_7", "it_8", "it_9"]
    assert "Mát, có mưa rào nhẹ" in text
    assert "Chợ đêm Đà Lạt" in text
    assert "Khách sạn Mây Đà Lạt" in text and "Pine Hill" not in text
    assert "checklist:" not in text
    assert "ck_1" in compact_days(PLAN, EditScope(days=frozenset(), checklist=True))


def test_model_cannot_see_operations_on_tickets_stays_or_the_request():
    provider = FakeProvider([GOOD])
    propose_edit(make_router(provider), REQ, PLAN, DAY1, [], "rename it_3", CTX)
    system = provider.calls[0][1]
    for op in ("transport_option", "set_accommodation", "update_request"):
        assert op not in system


def test_compact_plan_shows_every_item_and_option_id():
    for plan in (PLAN, bangkok_plan()):
        text = compact_plan(plan)
        ids = [i.id for d in plan.days for i in d.items]
        ids += [o.id for o in plan.transport_options]
        ids += [a.id for a in plan.accommodation] + [c.id for c in plan.checklist]
        assert ids
        assert all(re.search(rf"^  {i}[ :]", text, re.MULTILINE) for i in ids)


def test_prompt_holds_plan_history_and_request_as_data():
    history = [
        MessageRow(uuid4(), uuid4(), "user", "earlier question", None, None, datetime.now(UTC))
    ]
    provider = FakeProvider([GOOD])
    propose_edit(make_router(provider), REQ, PLAN, DAY1, history, "make dinner cheaper", CTX)
    messages, system = provider.calls[0]
    content = messages[0]["content"]
    assert "<plan>" in content and "user: earlier question" in content
    assert content.endswith("<request>\nmake dinner cheaper\n</request>")
    assert "data" in system and "Vietnamese" in system


def test_prompt_states_the_edit_rules():
    from core.prompts import plan_editor_prompt

    for rule in ('reason "make_room"', "start_time and an end_time", "Never write an id"):
        assert rule in plan_editor_prompt


def test_compact_plan_lists_tips():
    plan = dalat_plan().model_copy(update={"tips": ("Bring a jacket", "Book the train early")})
    text = compact_plan(plan)
    assert "tips:\n  Bring a jacket\n  Book the train early" in text


def test_explanation_follows_the_request_and_items_follow_the_trip():
    provider = FakeProvider([GOOD])
    propose_edit(make_router(provider), REQ, PLAN, DAY1, [], "đổi khách sạn", CTX)
    _, system = provider.calls[0]
    assert f"Write item text in {LANGUAGE_NAMES[REQ.language]}, the language of the plan." in system
    assert "Write the explanation in the language of <request>" in system
