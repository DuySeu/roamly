from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from domain.destination_facts import (
    DestinationFacts,
    RealTrips,
    TripFacts,
    summarize,
    travel_cost,
)


# A three-day trip from Hà Nội: 1,000,000 VND of travel and 3,000,000 of the rest per person
def trip(**changes: Any) -> TripFacts:
    base = TripFacts(
        days=3,
        months=frozenset({12}),
        origin="Hà Nội",
        styles=frozenset({"relax"}),
        basis="actual",
        travel_cost=Decimal(1_000_000),
        other_cost=Decimal(3_000_000),
        rating=None,
    )
    return replace(base, **changes)


def facts(*trips: TripFacts) -> DestinationFacts:
    return DestinationFacts("Quy Nhơn", "VN", trips, (), ())


def test_actual_trips_hide_planned_ones():
    planned = trip(basis="planned", other_cost=Decimal(9_000_000), days=9)
    found = summarize(facts(trip(), planned), None)
    assert found == RealTrips(1, "actual", 3_000_000, False, 3, 3)


def test_travel_is_added_for_the_same_origin():
    found = summarize(facts(trip()), "Hanoi")
    assert found == RealTrips(1, "actual", 4_000_000, True, 3, 3)


@pytest.mark.parametrize("origin", ["Đà Nẵng", None])
def test_travel_from_elsewhere_is_left_out(origin):
    found = summarize(facts(trip()), origin)
    assert found == RealTrips(1, "actual", 3_000_000, False, 3, 3)


def test_median_of_two_trips_and_the_day_range():
    longer = trip(days=4, other_cost=Decimal(5_000_000))
    assert summarize(facts(trip(), longer), None) == RealTrips(2, "actual", 4_000_000, False, 3, 4)


def test_trips_without_costs_have_no_cost():
    bare = trip(basis=None, travel_cost=Decimal(0), other_cost=Decimal(0))
    assert summarize(facts(bare), "Hà Nội") == RealTrips(1, None, None, False, 3, 3)


def test_trips_without_costs_do_not_hide_planned_ones():
    bare = trip(basis=None, travel_cost=Decimal(0), other_cost=Decimal(0), days=9)
    found = summarize(facts(bare, trip(basis="planned")), None)
    assert found == RealTrips(1, "planned", 3_000_000, False, 3, 3)


# A file without a transport cost does not say that getting there is free
def test_travel_that_was_not_recorded_is_unknown():
    assert travel_cost([trip(travel_cost=Decimal(0))], "Hà Nội") is None
    assert travel_cost([trip(), trip(travel_cost=Decimal(0))], "Hà Nội") == Decimal(1_000_000)
