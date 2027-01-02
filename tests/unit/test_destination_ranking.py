from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from domain.destination_facts import DestinationFacts, TripFacts
from domain.destination_ranking import MAX_PLACES, Needs, needs_of, rank_places
from domain.discovery import RequestDraft, draft_month
from domain.ontology import NODES
from orchestration.prompt_text import real_trips_text
from tests.unit.test_destination_facts import facts, trip


def place(name: str, *trips: TripFacts) -> DestinationFacts:
    return DestinationFacts(name, "VN", trips, (), ())


def order(places: list[DestinationFacts], needs: Needs) -> list[str]:
    return [p.facts.name for p in rank_places(places, needs)]


# The trip costs 1,000,000 a day without travel, and 1,000,000 of travel from Hà Nội
def test_budget_limit_is_120_percent():
    found = facts(trip())
    enough = Needs(budget_per_person=Decimal(2_500_000), days=3, origin="Huế")
    assert rank_places([found], enough)
    short = Needs(budget_per_person=Decimal(2_499_999), days=3, origin="Huế")
    assert not rank_places([found], short)


def test_travel_counts_against_the_budget():
    needs = Needs(budget_per_person=Decimal(3_000_000), days=3, origin="Hà Nội")
    assert not rank_places([facts(trip())], needs)


def test_estimate_scales_with_the_visitors_length():
    found = rank_places([facts(trip())], Needs(days=5, origin="Hà Nội"))[0]
    assert found.estimate_vnd == 6_000_000
    assert found.real_trips.cost_per_person_vnd == 4_000_000


def test_estimate_uses_the_trips_length_when_the_visitors_is_unknown():
    assert rank_places([facts(trip())], Needs())[0].estimate_vnd == 3_000_000


def test_no_shared_style_drops_the_place():
    assert not rank_places([facts(trip())], Needs(styles=frozenset({"nightlife"})))


def test_no_styles_asked_keeps_every_place():
    assert rank_places([facts(trip(styles=frozenset()))], Needs())


def test_more_shared_styles_come_first():
    both = place("B", trip(styles=frozenset({"relax", "food"})))
    wanted = Needs(styles=frozenset({"relax", "food"}))
    assert order([place("A", trip()), both], wanted) == ["B", "A"]


@pytest.mark.parametrize(("trip_month", "wanted"), [(12, 1), (1, 12), (6, 6), (6, 7)])
def test_december_is_next_to_january(trip_month, wanted):
    near = place("B", trip(months=frozenset({trip_month})))
    far = place("A", trip(months=frozenset({(trip_month + 5) % 12 + 1})))
    assert order([far, near], Needs(month=wanted)) == ["B", "A"]


def test_a_similar_length_comes_first():
    assert order([place("A", trip(days=9)), place("B", trip(days=4))], Needs(days=3)) == ["B", "A"]


def test_rating_moves_the_order():
    rated = [place("A", trip(rating=1.0)), place("B", trip()), place("C", trip(rating=5.0))]
    assert order(rated, Needs()) == ["C", "B", "A"]


def test_ties_put_more_trips_first():
    places = [place("B", trip()), place("A", trip()), place("C", trip(), trip())]
    assert order(places, Needs()) == ["C", "A", "B"]


def test_at_most_five_places():
    places = [place(name, trip()) for name in "ABCDEFG"]
    assert len(rank_places(places, Needs())) == MAX_PLACES


def test_place_without_costs_survives_the_budget_filter():
    bare = trip(basis=None, travel_cost=Decimal(0), other_cost=Decimal(0))
    (found,) = rank_places([facts(bare)], Needs(budget_per_person=Decimal(1)))
    assert found.estimate_vnd is None


def test_the_prompt_says_when_a_cost_is_unknown():
    bare = trip(basis=None, travel_cost=Decimal(0), other_cost=Decimal(0))
    assert "cost: unknown" in real_trips_text(rank_places([facts(bare)], Needs()))


def draft(**fields: Any) -> RequestDraft:
    return RequestDraft.model_validate(fields)


def test_total_budget_is_split_by_travelers():
    needs = needs_of(draft(budget_amount="9000000", budget_scope="total", travelers=3))
    assert needs.budget_per_person == 3_000_000


def test_total_budget_without_travelers_is_unknown():
    assert needs_of(draft(budget_amount="9000000", budget_scope="total")).budget_per_person is None


def test_needs_come_from_the_draft():
    needs = needs_of(
        draft(
            budget_amount="3000000",
            budget_scope="per_person",
            travel_styles=["food"],
            start_date=date(2026, 12, 30),
            end_date=date(2027, 1, 2),
            origin="Huế",
        )
    )
    assert needs == Needs(frozenset({"food"}), Decimal(3_000_000), 12, 4, "Huế")
    assert needs_of(draft()) == Needs()


@pytest.mark.parametrize(
    ("month", "number"), [(" december ", 12), ("Tháng 12", None), (None, None)]
)
def test_draft_month(month, number):
    assert draft_month(draft(month=month)) == number


def test_ranking_inputs_are_declared_in_the_ontology():
    for node, props in {
        "Trip": {"days", "travelers", "origin"},
        "Visit": {"rating"},
        "Expense": {"category", "kind", "amount_vnd"},
    }.items():
        assert props <= set(NODES[node].props)
