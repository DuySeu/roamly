"""The use case files Claude plays on the real UI keep the shape data/use_cases/README.md describes."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from orchestration.task_planner import FLOW_INTENT

USE_CASES = Path(__file__).resolve().parents[2] / "data" / "use_cases"
FILES = sorted(USE_CASES.glob("*.json"))
MAX_MESSAGES = 10
ACTIONS = {"send", "click", "fill", "wait"}
INTENTS = set(FLOW_INTENT.values())
PLACEHOLDER = re.compile(r"\{\{(today\+\d+|item:\d+)\}\}")
FIXED_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}\b")


def test_there_is_one_file_per_use_case():
    assert len(FILES) == 13


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_use_case_is_well_formed(path: Path):
    text = path.read_text(encoding="utf-8")
    case = json.loads(text)
    assert set(case) == {"id", "title", "story", "start", "steps"}
    assert case["id"] == path.stem
    assert sum("send" in step for step in case["steps"]) <= MAX_MESSAGES

    for step in case["steps"]:
        assert len(ACTIONS & set(step)) == 1
        assert set(step) <= ACTIONS | {"expect", "timeout_s", "why", "borderline"}
        assert step["expect"] and set(step["expect"]) <= {"saved", "trip", "see"}
        intent = step["expect"].get("saved", {}).get("intent", [])
        assert {intent} <= INTENTS if isinstance(intent, str) else set(intent) <= INTENTS

    # No date that goes stale, and no placeholder the README does not explain
    assert not FIXED_DATE.search(text)
    assert "{{" not in PLACEHOLDER.sub("", text)

    start = case["start"]
    assert start["page"] in {"chat", "new_trip", "trip"}
    if start["page"] == "trip":
        assert (USE_CASES / f"{start['trip_from']}.json").exists()
