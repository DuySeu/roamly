from __future__ import annotations

import re
from datetime import date
from typing import get_args

import pytest

from domain.plan_edit import Change, ChangeKind
from domain.trip_request import ProblemCode, RequestProblem
from orchestration.flows.edit_plan import change_line, problem_line

VI = "đổi khách sạn"
EN = "change the hotel"
IDS = re.compile(r"\b(it|ac|tr|ck)_\d+\b")


def test_vietnamese_message_gets_vietnamese_lines():
    stay = Change("set_accommodation", title="Sun World hotel")
    meal = Change("add_item", title="Bún chả", day=date(2026, 12, 12))
    assert change_line(stay, VI) == "Chọn chỗ ở Sun World hotel"
    assert change_line(meal, VI) == "Thêm Bún chả vào ngày 12/12/2026"
    assert change_line(Change("update_request", fields=("travelers",)), VI) == (
        "Cập nhật chuyến đi: số người"
    )


def test_english_message_gets_english_lines():
    flight = Change("choose_option", title="Vietjet SGN to DLI", leg="outbound")
    assert change_line(flight, EN) == "Chose Vietjet SGN to DLI for getting there"
    assert change_line(Change("update_checklist", count=4), EN) == (
        "Updated the checklist (4 entries)"
    )


def test_request_fields_are_named_in_the_message_language():
    change = Change("update_request", fields=("origin", "travelers"))
    assert change_line(change, VI) == "Cập nhật chuyến đi: nơi xuất phát, số người"
    assert change_line(change, EN) == "Updated the trip: origin, travelers"


@pytest.mark.parametrize("kind", get_args(ChangeKind))
def test_every_kind_has_a_line_in_both_languages_without_ids(kind):
    change = Change(
        kind, title="X", day=date(2026, 12, 12), leg="return", count=2, fields=("origin",)
    )
    for message in (VI, EN):
        line = change_line(change, message)
        assert line and "{" not in line and not IDS.search(line)


def test_request_problems_are_worded_in_the_message_language():
    past = RequestProblem("start_in_past", day=date(2026, 12, 10))
    assert problem_line(past, VI) == "ngày đi phải từ hôm nay (10/12/2026) trở đi"
    assert problem_line(past, EN) == "the start date must be today (10/12/2026) or later"
    assert problem_line(RequestProblem("too_long", count=30), VI) == "chuyến đi dài tối đa 30 ngày"


@pytest.mark.parametrize("code", get_args(ProblemCode))
def test_every_problem_has_a_line_without_field_names(code):
    problem = RequestProblem(code, day=date(2026, 12, 10), count=30, country="ZZ")
    for message in (VI, EN):
        line = problem_line(problem, message)
        assert line and "{" not in line and "_date" not in line
