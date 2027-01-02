"""Which destinations of the real trips suit one visitor, decided in code: a place that is far over
the budget or shares no travel style is dropped, the rest are scored."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from statistics import mean, median

from domain.destination_facts import (
    DestinationFacts,
    RealTrips,
    summarize,
    travel_cost,
    used_trips,
)
from domain.discovery import RequestDraft, draft_month

MAX_PLACES = 5
# How far an estimate may pass the budget
BUDGET_MARGIN = Decimal("1.2")
STYLE_WEIGHT = 3
MONTH_SCORE = 2
LENGTH_SCORE = 1
MID_RATING = 3


# What the visitor wants, as far as it is known
@dataclass(frozen=True)
class Needs:
    styles: frozenset[str] = frozenset()
    budget_per_person: Decimal | None = None
    month: int | None = None
    days: int | None = None
    origin: str | None = None


# A destination worth suggesting; the estimate is per person for the visitor's length, while
# real_trips holds what the trips themselves cost
@dataclass(frozen=True)
class RankedPlace:
    facts: DestinationFacts
    estimate_vnd: int | None
    real_trips: RealTrips


# The needs in a draft; a budget for the group is unknown while the number of travelers is
def needs_of(draft: RequestDraft) -> Needs:
    budget = draft.budget_amount
    if budget is not None and draft.budget_scope != "per_person":
        is_split = draft.budget_scope == "total" and draft.travelers is not None
        budget = budget / (draft.travelers or 1) if is_split else None
    days = draft.length_days
    if days is None and draft.start_date is not None and draft.end_date is not None:
        days = (draft.end_date - draft.start_date).days + 1
    return Needs(
        styles=frozenset(draft.travel_styles),
        budget_per_person=budget,
        month=draft_month(draft),
        days=days,
        origin=draft.origin,
    )


# Up to MAX_PLACES destinations, the best match first; every place has at least one trip
def rank_places(places: Sequence[DestinationFacts], needs: Needs) -> tuple[RankedPlace, ...]:
    limit = None if needs.budget_per_person is None else needs.budget_per_person * BUDGET_MARGIN
    found: list[tuple[float, RankedPlace]] = []
    for facts in places:
        shared = needs.styles & {style for trip in facts.trips for style in trip.styles}
        if needs.styles and not shared:
            continue
        estimate = _estimate(facts, needs)
        if limit is not None and estimate is not None and estimate > limit:
            continue

        score = STYLE_WEIGHT * len(shared) / len(needs.styles) if needs.styles else 0.0
        months = {month for trip in facts.trips for month in trip.months}
        if needs.month is not None and any((m - needs.month) % 12 in (0, 1, 11) for m in months):
            score += MONTH_SCORE
        usual = median(t.days for t in used_trips(facts.trips))
        if needs.days is not None and abs(usual - needs.days) <= 1:
            score += LENGTH_SCORE
        ratings = [t.rating for t in facts.trips if t.rating is not None]
        if ratings:
            score += (mean(ratings) - MID_RATING) / 2

        place = RankedPlace(
            facts=facts,
            estimate_vnd=None if estimate is None else round(estimate),
            real_trips=summarize(facts, needs.origin),
        )
        found.append((score, place))
    found.sort(key=lambda sp: (-sp[0], -len(sp[1].facts.trips), sp[1].facts.name))
    return tuple(place for _, place in found[:MAX_PLACES])


# The cost per person for the visitor's length, None when no trip has a cost
def _estimate(facts: DestinationFacts, needs: Needs) -> Decimal | None:
    used = used_trips(facts.trips)
    if used[0].basis is None:
        return None
    days = Decimal(needs.days if needs.days is not None else median(t.days for t in used))
    per_day = median(t.other_cost / t.days for t in used)
    return per_day * days + (travel_cost(used, needs.origin) or 0)
