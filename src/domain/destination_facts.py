"""What the real trips to one destination show: their length, cost and places. Costs are in VND per
person."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from statistics import median
from typing import Literal

from utils.text import place_key

# Whether costs are what was paid or what was planned
Basis = Literal["actual", "planned"]


# One trip; basis is None when it has no expense, rating is the mean of its rated visits
@dataclass(frozen=True)
class TripFacts:
    days: int
    months: frozenset[int]
    origin: str | None
    styles: frozenset[str]
    basis: Basis | None
    travel_cost: Decimal
    other_cost: Decimal
    rating: float | None


# One destination with its trips, its most visited places and some of the trips' tips
@dataclass(frozen=True)
class DestinationFacts:
    name: str
    country: str
    trips: tuple[TripFacts, ...]
    places: tuple[str, ...]
    notes: tuple[str, ...]


# The numbers shown for a destination
@dataclass(frozen=True)
class RealTrips:
    trips: int
    basis: Basis | None
    cost_per_person_vnd: int | None
    includes_travel: bool
    min_days: int
    max_days: int


# The trips the numbers come from: those with actual costs, else with planned ones, else all
def used_trips(trips: Sequence[TripFacts]) -> tuple[TripFacts, ...]:
    for basis in ("actual", "planned"):
        if found := tuple(t for t in trips if t.basis == basis):
            return found
    return tuple(trips)


# The median cost of getting there from this origin, None when no trip from it recorded one
def travel_cost(trips: Sequence[TripFacts], origin: str | None) -> Decimal | None:
    if origin is None:
        return None
    home = place_key(origin)
    costs = [
        t.travel_cost
        for t in used_trips(trips)
        if t.travel_cost > 0 and t.origin is not None and place_key(t.origin) == home
    ]
    return median(costs) if costs else None


# The numbers of a destination with at least one trip, for a visitor who starts from origin
def summarize(facts: DestinationFacts, origin: str | None) -> RealTrips:
    used = used_trips(facts.trips)
    basis = used[0].basis
    travel = travel_cost(used, origin)
    cost = None if basis is None else median(t.other_cost for t in used) + (travel or 0)
    return RealTrips(
        trips=len(used),
        basis=basis,
        cost_per_person_vnd=None if cost is None else round(cost),
        includes_travel=travel is not None,
        min_days=min(t.days for t in used),
        max_days=max(t.days for t in used),
    )
