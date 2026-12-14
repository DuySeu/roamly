"""Save a chat edit of a trip: one query per changed part, then the totals and the revision."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from core.exceptions import PlanConflict
from db.queries import QUERIES_DIR, load_queries
from db.repositories.trips import TripRow, get_trip, request_params
from domain.trip_edits import EditQuery

QUERIES = load_queries(QUERIES_DIR / "trip_edits.sql")
PLAN_PARTS = ("days", "transport_options", "accommodation", "checklist", "warnings")


# Run the queries of an edit on the locked trip and bump its revision once; the caller owns the
# transaction, so a failing query leaves nothing behind
def save_edit(
    conn: Connection[Any],
    trip_id: UUID,
    base_revision: int,
    queries: Sequence[EditQuery],
    plan: Mapping[str, Any],
    request: Mapping[str, Any],
    total_cost_vnd: Decimal,
    over_budget: bool,
) -> TripRow:
    locked = conn.execute(QUERIES["lock_trip"], {"id": trip_id, "base_revision": base_revision})
    if locked.fetchone() is None:
        get_trip(conn, trip_id)  # raises NotFound for a missing trip
        raise PlanConflict(f"trip {trip_id} is no longer at revision {base_revision}")

    params = {
        **request_params(request),
        **{part: Jsonb(plan[part]) for part in PLAN_PARTS},
        "id": trip_id,
        "total_cost_vnd": total_cost_vnd,
        "over_budget": over_budget,
    }
    for query in queries:
        conn.execute(QUERIES[query], params)
    with conn.cursor(row_factory=class_row(TripRow)) as cur:
        row = cur.execute(QUERIES["finish_trip_edit"], params).fetchone()
    assert row is not None  # the trip is locked above
    return row
