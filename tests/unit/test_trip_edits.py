from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from domain.plan import Day, Plan, PlanItem, TransportOption, Weather
from domain.plan_edit import Change, KeptPrice
from domain.plan_rules import check_plan
from domain.trip_edits import (
    EditRefused,
    TimeGap,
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
from domain.trip_request import StayChoice
from tests.fixtures.builders import (
    DALAT_SOURCE_IDS,
    dalat_fixed_request,
    dalat_plan,
    dalat_request,
)

PLAN = dalat_plan()
REQ = dalat_request()
TODAY = date(2026, 12, 1)
EDIT = start_edit(PLAN, REQ)


# One transport option of the edited plan by id
def option(edit: TripEdit, option_id: str) -> TransportOption:
    return next(o for o in edit.plan.transport_options if o.id == option_id)


# The item ids of a day in order
def ids(day: Day) -> list[str]:
    return [item.id for item in day.items]


# The codes of the problems a call is refused for
def refused(call: Callable[[], object]) -> list[str]:
    with pytest.raises(EditRefused) as caught:
        call()
    return [p.code for p in caught.value.problems]


# The rule errors of an edited plan against its own request
def rule_errors(edit: TripEdit) -> list[str]:
    return check_plan(edit.plan, edit.request, DALAT_SOURCE_IDS).errors


def test_later_end_adds_an_empty_day_and_moves_the_return():
    got = set_dates(EDIT, None, date(2026, 12, 24), TODAY)
    assert got.new_days == (date(2026, 12, 24),)
    assert ids(got.plan.days[4]) == ["it_16"]
    assert got.plan.days[0] == PLAN.days[0]
    assert option(got, "tr_3").depart == "2026-12-24T13:00"
    assert got.plan.accommodation[0].check_out == date(2026, 12, 24)
    assert got.queries == ("set_trip_dates",)
    assert rule_errors(got) == []


def test_earlier_start_adds_an_empty_first_day_with_the_outbound_ticket():
    got = set_dates(EDIT, date(2026, 12, 19), None, TODAY)
    assert ids(got.plan.days[0]) == ["it_1"]
    assert got.day_dates[0] == date(2026, 12, 20)
    assert dates_without_weather(got) == (date(2026, 12, 19),)
    assert rule_errors(got) == []


def test_same_length_shifts_every_day():
    got = set_dates(EDIT, date(2026, 12, 27), date(2026, 12, 30), TODAY)
    assert [ids(d) for d in got.plan.days] == [ids(d) for d in PLAN.days]
    assert got.new_days == () and got.dropped_days == ()
    assert len(dates_without_weather(got)) == 4
    assert rule_errors(got) == []


def test_start_alone_after_the_end_shifts_the_trip():
    assert set_dates(EDIT, date(2027, 1, 5), None, TODAY).request.end_date == date(2027, 1, 8)


def test_later_start_drops_the_first_day_but_not_its_ticket():
    got = set_dates(EDIT, date(2026, 12, 21), None, TODAY)
    assert got.dropped_days == (date(2026, 12, 20),)
    assert ids(got.plan.days[0]) == ["it_1", "it_5", "it_6", "it_7", "it_8", "it_9"]
    assert rule_errors(got) == []


@pytest.mark.parametrize("day", [1, 2, 4])
def test_remove_one_day_closes_the_gap(day: int):
    got = remove_days(EDIT, [day])
    assert got.request.start_date == date(2026, 12, 20)
    assert got.request.end_date == date(2026, 12, 22)
    assert got.day_dates[day - 1] is None
    assert got.dropped_days == (PLAN.days[day - 1].date,)
    assert "it_1" in ids(got.plan.days[0]) and "it_16" in ids(got.plan.days[-1])
    assert rule_errors(got) == []


def test_removing_down_to_one_day_drops_the_stay():
    got = remove_days(start_edit(PLAN, dalat_fixed_request()), [2, 3, 4])
    assert got.plan.accommodation == () and got.request.stay is None
    assert rule_errors(got) == []


def test_bad_days_are_refused():
    assert refused(lambda: remove_days(EDIT, [9])) == ["no_such_day"]
    assert refused(lambda: dates_of(EDIT, [0])) == ["no_such_day"]
    assert refused(lambda: remove_days(EDIT, [1, 2, 3, 4])) == ["all_days_removed"]


def test_bad_dates_are_refused():
    assert refused(lambda: set_dates(EDIT, None, date(2026, 12, 1), TODAY)) == ["end_before_start"]
    assert refused(lambda: set_dates(EDIT, None, date(2027, 2, 1), TODAY)) == ["too_long"]
    early = date(2026, 11, 1), date(2026, 11, 4)
    assert refused(lambda: set_dates(EDIT, *early, TODAY)) == ["start_in_past"]


def test_a_running_trip_can_still_change_its_end():
    got = set_dates(EDIT, None, date(2026, 12, 22), date(2026, 12, 21))
    assert got.dropped_days == (date(2026, 12, 23),)
    assert remove_days(EDIT, [4]).request.end_date == date(2026, 12, 22)


def test_days_resolve_through_moves_and_new_days():
    longer = set_dates(EDIT, None, date(2026, 12, 24), TODAY)
    assert dates_of(longer, [5]) == {date(2026, 12, 24)}
    shorter = remove_days(EDIT, [2])
    assert dates_of(shorter, [2, 3]) == {date(2026, 12, 21)}


def test_weather_is_set_only_on_days_without_it():
    longer = set_dates(EDIT, None, date(2026, 12, 24), TODAY)
    sun = Weather(summary="Sun", temp_min_c=10, temp_max_c=20, precip_mm=0, basis="typical")
    got = with_weather(longer, {date(2026, 12, 24): sun, date(2026, 12, 20): sun})
    assert got.plan.days[4].weather == sun and got.plan.days[0] == PLAN.days[0]


def test_travelers_set_rooms_and_keep_prices_per_person():
    got = set_travelers(EDIT, 5)
    assert got.request.travelers == 5
    assert {a.rooms for a in got.plan.accommodation} == {3}
    assert got.plan.days == PLAN.days
    assert got.changes == (Change("set_travelers", count=5, old=4, rooms=3),)
    assert got.queries == ("set_trip_travelers",)


def test_same_values_change_nothing():
    assert set_travelers(EDIT, 4) is EDIT
    assert set_dates(EDIT, REQ.start_date, REQ.end_date, TODAY) is EDIT


# The chosen option of a leg
def chosen(edit: TripEdit, leg: str) -> TransportOption:
    return next(o for o in edit.plan.transport_options if o.leg == leg and o.chosen)


# One item of a plan by id
def item_of(plan: Plan, item_id: str) -> PlanItem:
    return next(i for d in plan.days for i in d.items if i.id == item_id)


# The plan with fields of some items replaced
def plan_with(**items: dict[str, Any]) -> Plan:
    days = tuple(
        d.model_copy(
            update={"items": tuple(i.model_copy(update=items.get(i.id, {})) for i in d.items)}
        )
        for d in PLAN.days
    )
    return PLAN.model_copy(update={"days": days})


def test_new_mode_keeps_the_old_price_and_time_and_says_so():
    got = set_transport(EDIT, "outbound", mode="flight")
    [new] = [o for o in got.plan.transport_options if o.leg == "outbound"]
    assert (new.mode, new.depart, new.duration_minutes) == ("flight", "2026-12-20T06:30", None)
    assert (new.price_per_person, new.price_basis, new.source_id) == (300000, "estimate", None)
    assert got.kept_prices == (KeptPrice(new.summary, Decimal(300000), "VND", "person"),)
    assert got.kept_times == (("outbound", "06:30"),)
    assert got.clashes == ("outbound",) and got.gaps == ()
    first = got.plan.days[0].items[0]
    assert (first.id, first.transport_mode, first.option_id) == ("it_1", "flight", new.id)
    assert rule_errors(got) == []


def test_stated_price_is_the_visitors_and_leaves_no_note():
    got = set_transport(EDIT, "return", price=Decimal(350000))
    option = chosen(got, "return")
    assert (option.id, option.price_per_person, option.price_basis) == ("tr_3", 350000, "visitor")
    assert option.source_id is None and got.kept_prices == () and got.clashes == ()
    ticket = item_of(got.plan, "it_16")
    assert (ticket.price_per_person, ticket.source_id) == (350000, None)


def test_a_named_company_is_a_new_ticket_with_its_name_and_price():
    [old] = [o for o in EDIT.plan.transport_options if o.leg == "outbound" and o.chosen]
    got = set_transport(EDIT, "outbound", old.mode, price=Decimal(350000), company="Thành Bưởi")
    new = chosen(got, "outbound")
    assert new.summary.endswith("(Thành Bưởi)")
    assert (new.mode, new.price_per_person, new.price_basis) == (old.mode, 350000, "visitor")
    assert (got.plan.days[0].items[0].title, got.kept_prices) == (new.summary, ())
    # Naming it again changes nothing, and getting around has no company
    assert set_transport(got, "outbound", old.mode, company="thành bưởi") is got
    assert set_transport(EDIT, "local", company="Grab") is EDIT


def test_new_mode_with_a_price_and_a_time_keeps_nothing():
    got = set_transport(EDIT, "outbound", "flight", "05:00", Decimal(900000))
    assert got.kept_prices == () and got.kept_times == ()
    assert got.gaps == (TimeGap("outbound", 90),) and got.clashes == ()


def test_time_changes_open_a_gap_or_a_clash():
    assert set_transport(EDIT, "outbound", depart_time="04:30").gaps == (TimeGap("outbound", 120),)
    assert set_transport(EDIT, "return", depart_time="15:00").gaps == (TimeGap("return", 120),)
    assert set_transport(EDIT, "outbound", depart_time="08:00").clashes == ("outbound",)
    assert set_transport(EDIT, "return", depart_time="10:00").clashes == ("return",)


def test_ticket_moves_to_its_new_time_among_the_days_items():
    got = set_transport(EDIT, "outbound", depart_time="15:00")
    assert ids(got.plan.days[0]) == ["it_2", "it_1", "it_3", "it_4"]
    assert rule_errors(got) == []


def test_unchanged_transport_changes_nothing():
    assert set_transport(EDIT, "outbound", mode="bus", depart_time="06:30") is EDIT
    assert set_transport(EDIT, "local", depart_time="09:00") is EDIT


def test_leg_without_an_option_gets_one_without_a_price():
    plan = PLAN.model_copy(
        update={"transport_options": tuple(o for o in PLAN.transport_options if o.leg != "local")}
    )
    got = set_transport(start_edit(plan, REQ), "local", mode="motorbike")
    assert chosen(got, "local").mode == "motorbike"
    assert [k.amount for k in got.kept_prices] == [0]


def test_local_mode_fixes_the_items_that_used_it():
    plan = plan_with(
        it_6={"transport_mode": "car", "getting_there": "Taxi 15 phút"},
        it_7={"transport_mode": "walk", "getting_there": "Đi bộ 5 phút"},
    )
    got = set_transport(start_edit(plan, REQ), "local", mode="motorbike").plan
    changed, walked = item_of(got, "it_6"), item_of(got, "it_7")
    assert (changed.transport_mode, changed.getting_there) == ("motorbike", None)
    assert walked == item_of(plan, "it_7")


def test_new_stay_keeps_the_old_price():
    got = set_stay(EDIT, name="Ana Mandara")
    [stay] = got.plan.accommodation
    assert (stay.name, stay.price_per_night, stay.rooms) == ("Ana Mandara", 1000000, 2)
    assert (stay.price_basis, stay.source_id, stay.chosen) == ("estimate", None, True)
    assert got.kept_prices == (KeptPrice("Ana Mandara", Decimal(1000000), "VND", "night"),)


def test_old_hotel_name_is_replaced_in_the_itinerary():
    plan = plan_with(
        it_2={"title": "Nhận phòng Khách sạn Mây Đà Lạt"}, it_5={"getting_there": "Đi bộ 5 phút"}
    )
    got = set_stay(start_edit(plan, REQ), name="Ana Mandara").plan
    assert item_of(got, "it_2").title == "Nhận phòng Ana Mandara"
    assert item_of(got, "it_5").getting_there is None


def test_stay_price_alone_updates_the_chosen_stay():
    got = set_stay(EDIT, price=Decimal(900000))
    assert [a.price_per_night for a in got.plan.accommodation] == [900000, 600000]
    assert got.plan.accommodation[0].price_basis == "visitor" and got.kept_prices == ()


def test_stay_that_cannot_be_set_is_refused():
    one_day = remove_days(EDIT, [2, 3, 4])
    assert refused(lambda: set_stay(one_day, name="X")) == ["same_day_stay"]
    none = start_edit(PLAN.model_copy(update={"accommodation": ()}), REQ)
    assert refused(lambda: set_stay(none, price=Decimal(1))) == ["no_stay"]


def test_synced_request_follows_the_plan_but_not_the_kept_price():
    fixed = start_edit(PLAN, dalat_fixed_request())
    got = synced_request(set_stay(set_transport(fixed, "outbound", mode="train"), name="Hotel B"))
    assert got.request.transport is not None
    assert got.request.transport.outbound.mode == "train"
    assert got.request.transport.outbound.price_per_person is None
    assert got.request.stay == StayChoice(text="Hotel B")


def test_synced_request_leaves_ai_choices_null():
    got = synced_request(set_stay(EDIT, name="Ana Mandara"))
    assert got.request.stay is None and got.request.transport is None


@pytest.mark.parametrize(
    ("days", "leg"), [([4], "return"), ([1], "outbound"), ([2, 3, 4], "return")]
)
def test_ticket_joining_a_planned_day_may_clash(days: list[int], leg: str):
    assert remove_days(EDIT, days).clashes == (leg,)


def test_earlier_end_may_clash_but_a_shift_or_a_new_day_does_not():
    assert set_dates(EDIT, None, date(2026, 12, 22), TODAY).clashes == ("return",)
    assert set_dates(EDIT, None, date(2026, 12, 24), TODAY).clashes == ()
    assert set_dates(EDIT, date(2026, 12, 27), date(2026, 12, 30), TODAY).clashes == ()


@pytest.mark.parametrize("change", [{"price": Decimal(350000)}, {"depart_time": "14:00"}])
def test_new_price_or_time_keeps_the_rest_of_the_ticket(change: dict[str, Any]):
    kept = {"status": "paid", "note": "Mã XK12", "location": "Bến xe", "getting_there": "Taxi"}
    got = set_transport(start_edit(plan_with(it_16=kept), REQ), "return", **change)
    ticket = item_of(got.plan, "it_16")
    assert {key: getattr(ticket, key) for key in kept} == kept


def test_choices_named_with_a_replan_are_fixed_for_it():
    edit = set_stay(set_transport(EDIT, "outbound", mode="train"), name="Ana Mandara")
    got = replan_request(edit)
    assert got.transport is not None
    assert (got.transport.outbound.mode, got.transport.return_.mode) == ("train", "bus")
    assert got.stay == StayChoice(text="Ana Mandara")


def test_replan_keeps_choices_nobody_named_open():
    got = replan_request(set_travelers(EDIT, 5))
    assert got.transport is None and got.stay is None
