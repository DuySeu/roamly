"""Changes to a trip that need no model: travelers, dates, transport and stay, applied to the plan
and the request together. Each function names the SQL query that saves its part."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from pydantic import ValidationError

from domain.fixed_choices import choices_from_plan, option_summary
from domain.plan import Accommodation, Day, Leg, Plan, PlanItem, TransportOption, Weather
from domain.plan_edit import (
    AddTransportOption,
    Change,
    KeptPrice,
    OptionChanges,
    SetAccommodation,
    UpdateTransportOption,
    apply_op,
    insert_sorted,
    leg_of,
)
from domain.trip_request import (
    RequestProblem,
    StayChoice,
    TransportChoice,
    TransportMode,
    TripRequest,
    request_problems,
)

EditQuery = Literal[
    "set_trip_travelers", "set_trip_transport", "set_trip_stay", "set_trip_dates", "set_trip_days"
]
TicketLeg = Literal["outbound", "return"]


# Why a change cannot be made; the chat words it in the visitor's language
class EditRefused(Exception):
    def __init__(self, *problems: RequestProblem) -> None:
        super().__init__("; ".join(p.code for p in problems))
        self.problems = problems


# Time the visitor gained by leaving earlier or coming back later
@dataclass(frozen=True)
class TimeGap:
    leg: TicketLeg
    minutes: int


# The trip as changed so far, with what the reply must mention. day_dates maps an original day
# number (from 1) to its date now, None once the day is dropped
@dataclass(frozen=True)
class TripEdit:
    plan: Plan
    request: TripRequest
    day_dates: tuple[date | None, ...]
    changes: tuple[Change, ...] = ()
    queries: tuple[EditQuery, ...] = ()
    kept_prices: tuple[KeptPrice, ...] = ()
    kept_times: tuple[tuple[Leg, str], ...] = ()
    gaps: tuple[TimeGap, ...] = ()
    clashes: tuple[Leg, ...] = ()
    new_days: tuple[date, ...] = ()
    dropped_days: tuple[date, ...] = ()


# An edit with nothing changed yet
def start_edit(plan: Plan, request: TripRequest) -> TripEdit:
    return TripEdit(plan, request, tuple(day.date for day in plan.days))


# Move the trip to new dates. A trip of the same length shifts day by day; otherwise the days still
# inside the new dates stay, the others go, and new ones start empty
def set_dates(edit: TripEdit, start: date | None, end: date | None, today: date) -> TripEdit:
    request = edit.request
    length = request.end_date - request.start_date
    new_start = start or request.start_date
    new_end = end or request.end_date
    if end is None and new_start > request.end_date:
        new_end = new_start + length
    if (new_start, new_end) == (request.start_date, request.end_date):
        return edit

    # A trip under way keeps its past start date
    limit = min(today, request.start_date) if new_start == request.start_date else today
    moved = request.model_copy(
        update={
            "start_date": new_start,
            "end_date": new_end,
            "stay": request.stay if new_end > new_start else None,
        }
    )
    problems = request_problems(moved, limit)
    if problems:
        raise EditRefused(*problems)

    # Where each new date takes its day from
    dates = [new_start + timedelta(days=n) for n in range((new_end - new_start).days + 1)]
    have = [day.date for day in edit.plan.days]
    overlap = any(d in have for d in dates)
    if new_end - new_start == length or not overlap:
        source = dict(zip(dates, have, strict=False))
    else:
        source = {d: d for d in dates if d in have}
    change = Change("set_dates", day=new_start, until=new_end)
    return _with_days(edit, moved, dates, source, change)


# Drop days by their original number; the days after them move up and the trip ends earlier
def remove_days(edit: TripEdit, days: Sequence[int]) -> TripEdit:
    gone = {edit.day_dates[n - 1] for n in _known(days, len(edit.day_dates))} - {None}
    if not gone:
        return edit
    left = [day.date for day in edit.plan.days if day.date not in gone]
    if not left:
        raise EditRefused(RequestProblem("all_days_removed"))
    start = edit.request.start_date
    dates = [start + timedelta(days=n) for n in range(len(left))]
    moved = edit.request.model_copy(
        update={
            "end_date": dates[-1],
            "stay": edit.request.stay if len(dates) > 1 else None,
        }
    )
    change = Change("remove_days", count=len(gone), day=start, until=dates[-1])
    return _with_days(edit, moved, dates, dict(zip(dates, left, strict=True)), change)


# Set the number of travelers; prices are per person and stay, two people share a room
def set_travelers(edit: TripEdit, travelers: int) -> TripEdit:
    old = edit.request.travelers
    if travelers == old:
        return edit
    rooms = math.ceil(travelers / 2)
    stays = tuple(a.model_copy(update={"rooms": rooms}) for a in edit.plan.accommodation)
    change = Change("set_travelers", count=travelers, old=old, rooms=rooms if stays else 0)
    return _changed(
        replace(
            edit,
            plan=edit.plan.model_copy(update={"accommodation": stays}),
            request=edit.request.model_copy(update={"travelers": travelers}),
        ),
        "set_trip_travelers",
        change,
    )


# Change how the visitor travels on one leg. A new mode or company is another ticket: it keeps the
# old price and departure time unless they come with it, and notes what it kept
def set_transport(
    edit: TripEdit,
    leg: Leg,
    mode: TransportMode | None = None,
    depart_time: str | None = None,
    price: Decimal | None = None,
    company: str | None = None,
) -> TripEdit:
    old = next((o for o in edit.plan.transport_options if o.leg == leg and o.chosen), None)
    old_time = old.depart[11:16] if old and old.depart else None
    time = depart_time if leg != "local" and depart_time != old_time else None
    if leg == "local":
        company = None
    if old is not None:
        if company and mode in (None, old.mode) and company.casefold() in old.summary.casefold():
            company = None
        mode = None if mode == old.mode else mode
        if company is not None:
            mode = mode or old.mode
        if price == old.price_per_person and old.price_basis == "visitor":
            price = None
    if mode is None and (old is None or (time is None and price is None)):
        return edit

    # Change the chosen option, or put a new one in its place
    if mode is None:
        assert old is not None  # checked above
        changes = OptionChanges(
            depart_time=time,
            price_per_person=price,
            price_currency="VND" if price is not None else None,
            price_basis="visitor" if price is not None else None,
        )
        op = UpdateTransportOption(op="update_transport_option", option_id=old.id, changes=changes)
        plan, change = apply_op(edit.plan, op, edit.request)
        if price is not None:
            plan = _without_source(plan, old.id)
    else:
        when = edit.request.end_date if leg == "return" else edit.request.start_date
        kept_time = time or old_time
        summary = option_summary(leg, mode, edit.request)
        option = TransportOption(
            leg=leg,
            mode=mode,
            summary=f"{summary} ({company})" if company else summary,
            depart=f"{when.isoformat()}T{kept_time}" if kept_time else None,
            **_price_fields("price_per_person", price, old),
        )
        plan, change = apply_op(
            edit.plan, AddTransportOption(op="add_transport_option", option=option), edit.request
        )
        if price is None:
            kept = KeptPrice(
                option.summary, option.price_per_person, option.price_currency, "person"
            )
            edit = replace(edit, kept_prices=(*edit.kept_prices, kept))
        if time is None and old_time is not None:
            edit = replace(edit, kept_times=(*edit.kept_times, (leg, old_time)))

    if leg == "local":
        if mode is not None and old is not None:
            plan = _with_items(
                plan,
                lambda i: (
                    {"transport_mode": mode, "getting_there": None}
                    if i.transport_mode == old.mode and not i.option_id
                    else {}
                ),
            )
        return _changed(replace(edit, plan=plan), "set_trip_transport", change)

    # The ticket sits at its new time; more time on the day is a gap, less time may clash
    if time is not None:
        when = edit.request.end_date if leg == "return" else edit.request.start_date
        ticket = next(i for d in plan.days for i in d.items if leg_of(plan, i) == leg)
        plan = _put_ticket(plan, ticket, leg, when)
    gained = 0
    if time is not None and old_time is not None:
        later = _minutes(time) - _minutes(old_time)
        gained = later if leg == "return" else -later
    if gained > 0:
        edit = replace(edit, gaps=(*edit.gaps, TimeGap(leg, gained)))
    elif gained < 0 or mode is not None:
        edit = replace(edit, clashes=(*edit.clashes, leg))
    return _changed(replace(edit, plan=plan), "set_trip_transport", change)


# Change the hotel, its price, or both; a new hotel keeps the old price unless it comes with one
def set_stay(edit: TripEdit, name: str | None = None, price: Decimal | None = None) -> TripEdit:
    request = edit.request
    if request.start_date == request.end_date:
        raise EditRefused(RequestProblem("same_day_stay"))
    old = next((a for a in edit.plan.accommodation if a.chosen), None)
    if old is not None:
        name = None if name == old.name else name
        if price == old.price_per_night and old.price_basis == "visitor":
            price = None
    if name is None and price is None:
        return edit

    # A price alone goes to the chosen stay
    if name is None:
        if old is None:
            raise EditRefused(RequestProblem("no_stay"))
        fields = _price_fields("price_per_night", price, old)
        stays = tuple(
            a.model_copy(update=fields) if a.id == old.id else a for a in edit.plan.accommodation
        )
        plan = edit.plan.model_copy(update={"accommodation": stays})
        change = Change("set_accommodation", title=old.name)
        return _changed(replace(edit, plan=plan), "set_trip_stay", change)

    stay = Accommodation(
        name=name,
        check_in=request.start_date,
        check_out=request.end_date,
        rooms=math.ceil(request.travelers / 2),
        **_price_fields("price_per_night", price, old),
    )
    plan, change = apply_op(
        edit.plan, SetAccommodation(op="set_accommodation", accommodation=stay), request
    )
    if price is None:
        kept = KeptPrice(name, stay.price_per_night, stay.price_currency, "night")
        edit = replace(edit, kept_prices=(*edit.kept_prices, kept))

    # The itinerary names the new hotel, and the way from the old one is no longer right
    if old is not None:
        before, after = old.name, name
        plan = _with_items(
            plan,
            lambda i: {
                key: value.replace(before, after)
                for key in ("title", "location", "description")
                if (value := getattr(i, key))
            },
        )
    first = {next((i.id for i in d.items if not i.option_id), None) for d in plan.days}
    plan = _with_items(plan, lambda i: {"getting_there": None} if i.id in first else {})
    return _changed(replace(edit, plan=plan), "set_trip_stay", change)


# The request with its fixed transport and stay re-read from the plan
def synced_request(edit: TripEdit) -> TripEdit:
    return replace(edit, request=choices_from_plan(edit.plan, edit.request))


# The request for a re-plan sent with this edit. Transport or a hotel named in the same message is
# fixed even when the trip left it to the model; the legs not named keep the plan's mode
def replan_request(edit: TripEdit) -> TripRequest:
    request, plan = edit.request, edit.plan
    if request.transport is None and "set_trip_transport" in edit.queries:
        modes = {o.leg: o.mode for o in plan.transport_options if o.chosen}
        with contextlib.suppress(ValidationError):
            transport = TransportChoice.model_validate(
                {
                    "outbound": {"mode": modes.get("outbound")},
                    "return": {"mode": modes.get("return")},
                    "local_mode": modes.get("local"),
                }
            )
            request = request.model_copy(update={"transport": transport})
    hotel = next((a for a in plan.accommodation if a.chosen), None)
    if request.stay is None and hotel is not None and "set_trip_stay" in edit.queries:
        request = request.model_copy(update={"stay": StayChoice(text=hotel.name)})
    return choices_from_plan(plan, request)


# The dates of day numbers as the visitor knows them; a dropped day has none, and a number past
# the old trip is a day added by this edit
def dates_of(edit: TripEdit, days: Sequence[int]) -> frozenset[date]:
    old = len(edit.day_dates)
    found = (
        edit.day_dates[n - 1] if n <= old else edit.plan.days[n - 1].date
        for n in _known(days, max(old, len(edit.plan.days)))
    )
    return frozenset(d for d in found if d is not None)


# The dates whose weather is not known, in order
def dates_without_weather(edit: TripEdit) -> tuple[date, ...]:
    return tuple(day.date for day in edit.plan.days if day.weather is None)


# Fill in the weather of the days without one
def with_weather(edit: TripEdit, weather: Mapping[date, Weather]) -> TripEdit:
    days = tuple(
        day if day.weather else day.model_copy(update={"weather": weather.get(day.date)})
        for day in edit.plan.days
    )
    return replace(edit, plan=edit.plan.model_copy(update={"days": days}))


# The day numbers, refused when one is not a day of the trip
def _known(days: Sequence[int], count: int) -> Sequence[int]:
    if any(not 1 <= n <= count for n in days):
        raise EditRefused(RequestProblem("no_such_day", count=count))
    return days


# The edit with one more change and its query
def _changed(edit: TripEdit, query: EditQuery, change: Change) -> TripEdit:
    queries = edit.queries if query in edit.queries else (*edit.queries, query)
    return replace(edit, queries=queries, changes=(*edit.changes, change))


# Rebuild the days on new dates from source (new date -> date it had), and move the tickets and
# the stay along
def _with_days(
    edit: TripEdit,
    request: TripRequest,
    dates: Sequence[date],
    source: Mapping[date, date],
    change: Change,
) -> TripEdit:
    old_plan = edit.plan
    by_date = {day.date: day for day in old_plan.days}

    # A day on another date needs its weather again
    days = []
    for when in dates:
        old = by_date[source[when]] if when in source else None
        if old is None:
            days.append(Day(date=when))
        elif old.date == when:
            days.append(old)
        else:
            days.append(old.model_copy(update={"date": when, "weather": None}))

    # The tickets go to the first and last day, the options and the stays to the new dates
    ends: dict[Leg | None, date] = {"outbound": request.start_date, "return": request.end_date}
    options = tuple(
        o.model_copy(update={"depart": f"{ends[o.leg].isoformat()}{o.depart[10:]}"})
        if o.leg in ends and o.depart
        else o
        for o in old_plan.transport_options
    )
    stays = tuple(
        a.model_copy(update={"check_in": request.start_date, "check_out": request.end_date})
        for a in old_plan.accommodation
        if request.end_date > request.start_date
    )
    plan = old_plan.model_copy(
        update={"days": tuple(days), "transport_options": options, "accommodation": stays}
    )
    clashes: list[Leg] = []
    for item in (i for day in old_plan.days for i in day.items):
        leg = leg_of(old_plan, item)
        if leg in ends and all(i.id != item.id for i in _day(plan, ends[leg]).items):
            # The day it joins was planned around other times
            if leg and any(not i.option_id for i in _day(plan, ends[leg]).items):
                clashes.append(leg)
            plan = _put_ticket(plan, item, leg, ends[leg])

    moved_to = {old: new for new, old in source.items()}
    return _changed(
        replace(
            edit,
            plan=plan,
            request=request,
            day_dates=tuple(None if d is None else moved_to.get(d) for d in edit.day_dates),
            new_days=tuple(d for d in dates if d not in source or source[d] in edit.new_days),
            dropped_days=(*edit.dropped_days, *(d for d in by_date if d not in moved_to)),
            clashes=(*edit.clashes, *clashes),
        ),
        "set_trip_dates",
        change,
    )


# The plan's day on a date
def _day(plan: Plan, when: date) -> Day:
    return next(day for day in plan.days if day.date == when)


# Put a ticket item on a date by its time, off any other day; an outbound one without a time goes
# first, a return one last
def _put_ticket(plan: Plan, item: PlanItem, leg: Leg | None, when: date) -> Plan:
    days = []
    for day in plan.days:
        items = tuple(i for i in day.items if i.id != item.id)
        if day.date == when:
            first = leg == "outbound" and item.start_time is None
            items = (item, *items) if first else insert_sorted(items, item)
        days.append(day.model_copy(update={"items": items}))
    return plan.model_copy(update={"days": tuple(days)})


# Minutes of a "HH:MM" time
def _minutes(time: str) -> int:
    return int(time[:2]) * 60 + int(time[3:])


# The price of a new option or stay: the visitor's in VND, else the old one as an estimate, else 0
def _price_fields(
    amount: Literal["price_per_person", "price_per_night"],
    price: Decimal | None,
    old: TransportOption | Accommodation | None,
) -> dict[str, Any]:
    if price is not None:
        value, currency, basis = price, "VND", "visitor"
    elif old is not None:
        value, currency, basis = getattr(old, amount), old.price_currency, "estimate"
    else:
        value, currency, basis = Decimal(0), "VND", "estimate"
    return {amount: value, "price_currency": currency, "price_basis": basis, "source_id": None}


# The plan with fields of its items replaced by what change returns for each
def _with_items(plan: Plan, change: Callable[[PlanItem], Mapping[str, Any]]) -> Plan:
    days = tuple(
        d.model_copy(update={"items": tuple(i.model_copy(update=change(i)) for i in d.items)})
        for d in plan.days
    )
    return plan.model_copy(update={"days": days})


# The plan with an option, and the item that stands for it, no longer citing a source
def _without_source(plan: Plan, option_id: str) -> Plan:
    options = tuple(
        o.model_copy(update={"source_id": None}) if o.id == option_id else o
        for o in plan.transport_options
    )
    plan = plan.model_copy(update={"transport_options": options})
    return _with_items(plan, lambda i: {"source_id": None} if i.option_id == option_id else {})
