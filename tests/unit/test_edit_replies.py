from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import get_args

import pytest

from domain.plan_edit import Change, ChangeKind
from domain.trip_edits import (
    remove_days,
    set_dates,
    set_stay,
    set_transport,
    set_travelers,
    start_edit,
)
from domain.trip_request import ProblemCode, RequestProblem
from orchestration.edit_replies import (
    change_line,
    edit_reply,
    problem_line,
    refusal,
    without_ids,
)
from tests.fixtures.builders import dalat_plan, dalat_request

VI = "đổi khách sạn"
EN = "change the hotel"
TODAY = date(2026, 12, 1)
EDIT = start_edit(dalat_plan(), dalat_request())
IDS = re.compile(r"\b(it|ac|tr|ck)_\d+\b")


def test_vietnamese_message_gets_vietnamese_lines():
    stay = Change("set_accommodation", title="Sun World hotel")
    meal = Change("add_item", title="Bún chả", day=date(2026, 12, 12))
    assert change_line(stay, VI) == "Chọn chỗ ở Sun World hotel"
    assert change_line(meal, VI) == "Thêm Bún chả vào ngày 12/12/2026"
    assert change_line(Change("update_request", fields=("origin",)), VI) == (
        "Cập nhật chuyến đi: nơi xuất phát"
    )


def test_english_message_gets_english_lines():
    flight = Change("choose_option", title="Vietjet SGN to DLI", leg="outbound")
    assert change_line(flight, EN) == "Chose Vietjet SGN to DLI for getting there"
    assert change_line(Change("update_checklist", count=4), EN) == (
        "Updated the checklist (4 entries)"
    )


def test_request_fields_are_named_in_the_message_language():
    change = Change("update_request", fields=("language", "origin"))
    assert change_line(change, VI) == "Cập nhật chuyến đi: ngôn ngữ, nơi xuất phát"
    assert change_line(change, EN) == "Updated the trip: language, origin"


def test_retime_line_names_both_slots():
    change = Change("retime_item", title="Massage", old_slot="15:45-17:15", new_slot="16:30-18:00")
    assert change_line(change, VI) == "Dời giờ Massage: 15:45-17:15 → 16:30-18:00"
    assert change_line(change, EN) == "Moved Massage: 15:45-17:15 → 16:30-18:00"


def test_retime_line_without_end_time():
    change = Change("retime_item", title="Cà phê", old_slot="15:00", new_slot="16:00")
    assert change_line(change, VI) == "Dời giờ Cà phê: 15:00 → 16:00"


@pytest.mark.parametrize("kind", get_args(ChangeKind))
def test_every_kind_has_a_line_in_both_languages_without_ids(kind):
    change = Change(
        kind,
        title="X",
        day=date(2026, 12, 12),
        until=date(2026, 12, 14),
        leg="return",
        count=2,
        fields=("origin",),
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


def test_travelers_line_shows_old_new_and_rooms():
    assert "- Số người: 4 → 5 (3 phòng)" in edit_reply(set_travelers(EDIT, 5), VI)
    one_day = remove_days(EDIT, [2, 3, 4])
    assert "Travelers: 4 → 5\n" in edit_reply(set_travelers(one_day, 5), EN) + "\n"


def test_kept_price_reply_names_the_price_and_the_time():
    text = edit_reply(set_transport(EDIT, "outbound", mode="flight"), VI)
    assert "Máy bay Ho Chi Minh City → Đà Lạt 300.000 VND/người" in text
    assert "chiều đi vẫn là 06:30" in text and "nhắn mình để sửa" in text
    assert 'nhắn "đổi plan ngày 1"' in text
    assert not IDS.search(text)


def test_kept_hotel_price_is_per_room_and_night():
    text = edit_reply(set_stay(EDIT, name="Ana Mandara"), EN)
    assert "Ana Mandara 1,000,000 VND per room per night" in text


def test_stated_price_has_no_reminder():
    text = edit_reply(set_stay(EDIT, name="Ana Mandara", price=Decimal(900000)), VI)
    assert "giá cũ" not in text and "Chưa có giá" not in text


def test_missing_price_is_said_to_be_missing():
    plan = dalat_plan().model_copy(update={"accommodation": ()})
    text = edit_reply(set_stay(start_edit(plan, dalat_request()), name="Ana Mandara"), VI)
    assert "Chưa có giá cho Ana Mandara" in text and "giá cũ" not in text


def test_earlier_departure_and_later_return_ask_about_the_gap():
    early = set_transport(EDIT, "outbound", depart_time="04:30")
    assert "sớm hơn 2 giờ nên ngày 1" in edit_reply(early, VI)
    late = set_transport(EDIT, "return", depart_time="13:45")
    assert "muộn hơn 45 phút nên ngày 4" in edit_reply(late, VI)
    longer = set_dates(EDIT, None, date(2026, 12, 25), TODAY)
    assert "Ngày 5 (24/12), ngày 6 (25/12) đang trống" in edit_reply(longer, VI)


def test_no_question_for_days_already_written():
    later = set_dates(EDIT, None, date(2026, 12, 24), TODAY)
    assert "đang trống" not in edit_reply(later, VI, written=frozenset({date(2026, 12, 24)}))
    early = set_transport(EDIT, "outbound", depart_time="04:30")
    assert "bổ sung" not in edit_reply(early, VI, written=frozenset({date(2026, 12, 20)}))


def test_replan_asks_nothing_and_says_it_started():
    later = set_dates(EDIT, None, date(2026, 12, 24), TODAY)
    text = edit_reply(later, VI, replanned=True)
    assert "đang trống" not in text and text.endswith("cho tới khi bản mới xong.")


def test_dropped_days_are_listed():
    assert "đã bị bỏ: 21/12" in edit_reply(remove_days(EDIT, [2]), VI)


def test_longer_day_trip_mentions_the_missing_hotel():
    one_day = start_edit(*_parts(remove_days(EDIT, [2, 3, 4])))
    longer = set_dates(one_day, None, date(2026, 12, 21), TODAY)
    assert "chưa có chỗ ở" in edit_reply(longer, VI)
    assert "chưa có chỗ ở" not in edit_reply(set_dates(EDIT, None, date(2026, 12, 24), TODAY), VI)


def test_explanation_comes_first_and_failure_is_said():
    text = edit_reply(set_travelers(EDIT, 5), VI, explanation="Đã thêm quán.", failed=True)
    assert text.startswith("Đã thêm quán.\n\nĐã đổi:")
    assert "Phần lịch trình chưa sửa được" in text


def test_known_ids_become_their_names():
    plan = dalat_plan()
    text = without_ids("Kem đã có trong mục ck_3, giữ it_3.", plan)
    assert (
        text == f"Kem đã có trong mục {plan.checklist[2].label}, giữ {plan.days[0].items[2].title}."
    )


def test_ticket_and_stay_ids_become_their_names():
    plan = dalat_plan()
    text = without_ids("tr_1 / ac_1", plan)
    assert text == f"{plan.transport_options[0].summary} / {plan.accommodation[0].name}"


def test_unknown_id_is_dropped():
    assert without_ids("Bỏ it_99 rồi.", dalat_plan()) == "Bỏ rồi."
    assert without_ids("Đã bỏ it_99.", dalat_plan()) == "Đã bỏ."


def test_refusal_names_every_reason():
    problems = (RequestProblem("no_such_day", count=4), RequestProblem("same_day_stay"))
    assert refusal(problems, VI) == (
        "Mình không thể thay đổi như vậy: chuyến đi chỉ có 4 ngày; "
        "chuyến đi trong ngày không có khách sạn"
    )


# The plan and request of an edit, to start a new one from
def _parts(edit):
    return edit.plan, edit.request
