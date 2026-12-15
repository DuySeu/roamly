from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
from typing import Any, get_args

import pytest
from psycopg import errors

from core.exceptions import PlanConflict
from db.repositories.trip_edits import save_edit
from db.repositories.trips import TripRow, create_trip, get_trip, save_plan
from db.repositories.users import claim_user
from domain.trip_edits import EditQuery
from tests.fixtures.builders import DALAT_FIELDS, dalat_fixed_request, dalat_plan

# A plan and a request that differ from the stored ones in every part a query may write
REQUEST = dalat_fixed_request(
    start_date="2026-12-21", end_date="2026-12-24", travelers=6
).model_dump(mode="json", by_alias=True)
PLAN: dict[str, Any] = {
    **dalat_plan().model_dump(mode="json"),
    "title": "never written",
    "days": [],
    "transport_options": [],
    "accommodation": [],
    "checklist": [],
    "warnings": [{"code": "x", "message": "y"}],
}
ALWAYS = {"plan", "total_cost_vnd", "over_budget", "plan_revision", "updated_at"}


# A ready Da Lat trip at plan revision 1
@pytest.fixture
def ready_trip(db_conn) -> TripRow:
    user = claim_user(db_conn, "Duy")
    trip = create_trip(db_conn, user.id, DALAT_FIELDS, None)
    plan = dalat_plan().model_dump(mode="json")
    return save_plan(db_conn, trip.id, 0, plan, Decimal("1000000"), False, "m")


# Save with the given queries and the parts above
def save(conn: Any, trip: TripRow, *queries: EditQuery, **changes: Any) -> TripRow:
    fields: dict[str, Any] = {
        "base_revision": trip.plan_revision,
        "plan": PLAN,
        "request": REQUEST,
        "total_cost_vnd": Decimal("2000000"),
        "over_budget": True,
        **changes,
    }
    return save_edit(conn, trip.id, queries=queries, **fields)


@pytest.mark.parametrize(
    ("query", "columns", "parts"),
    [
        ("set_trip_travelers", {"travelers"}, {"accommodation"}),
        ("set_trip_transport", {"transport"}, {"transport_options", "days"}),
        ("set_trip_stay", {"stay"}, {"accommodation", "days"}),
        (
            "set_trip_dates",
            {"start_date", "end_date", "stay"},
            {"days", "transport_options", "accommodation"},
        ),
        ("set_trip_days", set(), {"days", "checklist"}),
    ],
)
def test_each_query_writes_only_its_part(db_conn, ready_trip, query, columns, parts):
    before, after = asdict(ready_trip), asdict(save(db_conn, ready_trip, query))
    assert {k for k in before if before[k] != after[k]} - {"updated_at"} == columns | (
        ALWAYS - {"updated_at"}
    )
    old, new = before["plan"], after["plan"]
    assert {k for k in old if old[k] != new[k]} == parts | {"warnings"}


def test_many_queries_bump_the_revision_once(db_conn, ready_trip):
    saved = save(db_conn, ready_trip, *get_args(EditQuery))
    assert saved.plan_revision == ready_trip.plan_revision + 1
    assert (saved.travelers, saved.over_budget) == (6, True)


def test_stale_revision_is_a_conflict(db_conn, ready_trip):
    with pytest.raises(PlanConflict):
        save(db_conn, ready_trip, "set_trip_travelers", base_revision=0)
    assert get_trip(db_conn, ready_trip.id) == ready_trip


def test_a_failing_query_writes_nothing(db_pool, db_conn, ready_trip):
    db_conn.commit()
    late = {**REQUEST, "end_date": "2027-02-20"}
    with pytest.raises(errors.CheckViolation), db_pool.connection() as conn:
        save(conn, ready_trip, "set_trip_travelers", "set_trip_dates", request=late)
    assert get_trip(db_conn, ready_trip.id).travelers == ready_trip.travelers
