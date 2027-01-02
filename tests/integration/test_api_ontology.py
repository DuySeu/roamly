from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from db.repositories.ontology import destination_facts, replace_all
from domain.ontology import EDGES, NODES
from domain.trip_graph import Location, build_graph
from tests.fixtures.trip_files import trip_file
from tests.integration.test_api_trips import make_client
from utils.xlsx_reader import read_trip

PLACES = {
    "Quy Nhơn": Location("VN", 13.77, 109.22),
    "Huế": Location("VN", 16.46, 107.59),
}


@pytest.fixture
def client(db_pool: ConnectionPool) -> TestClient:
    return make_client(db_pool)


# Store one trip per set of cells
def store(conn: Any, *files: dict[str, Any]) -> None:
    replace_all(conn, build_graph([read_trip(trip_file(cells)) for cells in files], PLACES))


def nodes(client: TestClient, **params: str) -> list[dict[str, Any]]:
    response = client.get("/ontology/nodes", params=params)
    assert response.status_code == 200
    return list(response.json()["data"])


def detail(client: TestClient, type_: str, q: str = "") -> dict[str, Any]:
    found = nodes(client, type=type_, q=q)
    return dict(client.get(f"/ontology/nodes/{found[0]['id']}").json()["data"])


def test_definition_lists_every_node_and_count(client, db_conn):
    store(db_conn, {})
    data = client.get("/ontology").json()["data"]
    counts = {n["type"]: n["count"] for n in data["nodes"]}
    assert list(counts) == list(NODES)
    assert (counts["Request"], counts["Trip"], counts["Expense"]) == (None, 1, 2)
    assert len(data["edges"]) == len(EDGES)
    trip = next(n for n in data["nodes"] if n["type"] == "Trip")
    assert trip["label"] == {"vi": "Chuyến đi", "en": "Trip"} and trip["group"] == "trip"
    days = {"name": "days", "type": "integer", "label": {"vi": "Số ngày", "en": "Days"}}
    assert days in trip["props"]
    assert {
        "type": "to",
        "source": "Trip",
        "target": "Destination",
        "label": {"vi": "đến", "en": "to"},
    } in data["edges"]


def test_nodes_search_ignores_accents(client, db_conn):
    store(db_conn, {}, {"Checklist!L2": "Huế"})
    assert [(n["type"], n["label"]) for n in nodes(client, q="quy nhon")] == [
        ("Destination", "Quy Nhơn")
    ]
    assert [n["label"] for n in nodes(client, type="Destination")] == ["Huế", "Quy Nhơn"]
    assert [n["label"] for n in nodes(client, type="Visit", q="TẮM")] == ["Tắm biển"] * 2


# Places hold the key of their destination, and every destination the code of its country
def test_search_does_not_match_the_owner_of_a_place(client, db_conn):
    store(db_conn, {})
    assert nodes(client, type="Place", q="quy nhon") == []
    assert nodes(client, type="Destination", q="vn") == []


@pytest.mark.parametrize("q", ["%", "_", "\\"])
def test_percent_sign_is_plain_text(client, db_conn, q):
    store(db_conn, {})
    assert nodes(client, q=q) == []


def test_control_characters_are_ignored(client, db_conn):
    store(db_conn, {})
    assert nodes(client, q="quy\x00 nhon")[0]["label"] == "Quy Nhơn"


# This letter becomes two when composed
def test_a_search_that_grows_when_normalized_is_accepted(client):
    assert nodes(client, q="\u0958" * 100) == []


def test_a_long_search_is_refused(client):
    assert client.get("/ontology/nodes", params={"q": "a" * 101}).status_code == 422


def test_detail_has_neighbours_and_real_trips(client, db_conn):
    store(db_conn, {})
    found = detail(client, "Destination")
    assert found["node"]["props"]["country"] == "VN" and found["truncated"] is False
    assert {(n["edge"], n["direction"], n["node"]["type"]) for n in found["neighbours"]} == {
        ("to", "in", "Trip"),
        ("in_destination", "in", "Place"),
    }
    # Of the two planned costs per person, the flight of 1,200,000 is left out
    assert found["real_trips"] == {
        "trips": 1,
        "basis": "planned",
        "cost_per_person_vnd": 500_000,
        "includes_travel": False,
        "min_days": 3,
        "max_days": 3,
    }

    trip = detail(client, "Trip")
    assert trip["real_trips"] is None
    assert ("to", "out") in {(n["edge"], n["direction"]) for n in trip["neighbours"]}


def test_more_than_100_neighbours_is_flagged(client, db_conn):
    store(db_conn, {})
    trip_id = nodes(client, type="Trip")[0]["id"]
    db_conn.execute(
        "WITH v AS (INSERT INTO ontology_nodes (type, key, label) "
        "SELECT 'Visit', 'x' || n, 'Visit ' || n FROM generate_series(1, 101) n RETURNING id) "
        "INSERT INTO ontology_edges SELECT 'has_visit', %s, id FROM v",
        (trip_id,),
    )
    found = client.get(f"/ontology/nodes/{trip_id}").json()["data"]
    assert (len(found["neighbours"]), found["truncated"]) == (100, True)


def test_types_removed_from_the_definition_are_hidden(client, db_conn):
    store(db_conn, {})
    trip_id = nodes(client, type="Trip")[0]["id"]
    ghost_id = db_conn.execute(
        "INSERT INTO ontology_nodes (type, key, label) VALUES ('Ghost', 'g', 'Ghost') RETURNING id"
    ).fetchone()[0]
    db_conn.execute("INSERT INTO ontology_edges VALUES ('has_visit', %s, %s)", (trip_id, ghost_id))
    place_id = nodes(client, type="Place")[0]["id"]
    db_conn.execute("INSERT INTO ontology_edges VALUES ('haunts', %s, %s)", (trip_id, place_id))
    db_conn.execute(
        """UPDATE ontology_nodes SET props = props || '{"gone": 1}' WHERE type = 'Trip'"""
    )

    assert "Ghost" not in client.get("/ontology").text
    assert nodes(client, type="Ghost") == [] and nodes(client, q="ghost") == []
    assert client.get(f"/ontology/nodes/{ghost_id}").status_code == 404
    found = client.get(f"/ontology/nodes/{trip_id}").json()["data"]
    assert "gone" not in found["node"]["props"]
    assert not {"Ghost", "haunts"} & {
        name for n in found["neighbours"] for name in (n["node"]["type"], n["edge"])
    }


def test_empty_store_returns_zero_counts(client):
    data = client.get("/ontology").json()["data"]
    assert {n["count"] for n in data["nodes"] if n["type"] != "Request"} == {0}
    assert nodes(client) == []


@pytest.mark.parametrize("node_id", [1, 2**63 - 1])
def test_unknown_id_is_404(client, node_id):
    response = client.get(f"/ontology/nodes/{node_id}")
    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


def test_an_id_too_large_for_the_database_is_refused(client):
    assert client.get(f"/ontology/nodes/{2**63}").status_code == 422


def test_destination_facts_are_per_person(db_conn):
    beach = {"Itinerary!N4": 5}
    paid = {
        "Summary!A3": "Vé",
        "Summary!B3": "Đi lại",
        "Summary!C3": 2_000_000,
        "Summary!A4": "Ăn",
        "Summary!B4": "Ăn uống",
        "Summary!C4": 600_000,
        "Checklist!L15": "x" * 300,
    }
    store(db_conn, {**beach, "Checklist!L2": "Huế"}, {**beach, **paid})
    hue, quy_nhon = destination_facts(db_conn)

    assert (hue.name, hue.country, hue.places) == ("Huế", "VN", ("Kỳ Co",))
    assert (hue.trips[0].basis, hue.trips[0].travel_cost) == ("planned", 1_200_000)
    (trip,) = quy_nhon.trips
    assert (trip.basis, trip.travel_cost, trip.other_cost) == ("actual", 1_000_000, 300_000)
    assert (trip.days, trip.months, trip.origin) == (3, frozenset({12}), "Hà Nội")
    assert trip.styles == frozenset({"relax", "food"}) and trip.rating == 5
    assert [len(note) for note in quy_nhon.notes] == [200]


def test_places_are_ordered_by_number_of_trips(db_conn):
    store(
        db_conn,
        {"Itinerary!C5": "Ngắm biển (Eo Gió)"},
        {"Itinerary!C4": "Dạo (Eo Gió)", "Itinerary!C5": "Đi lại (Eo Gió)"},
    )
    (facts,) = destination_facts(db_conn)
    assert facts.places == ("Eo Gió", "Kỳ Co") and len(facts.trips) == 2


def test_facts_of_one_destination(client, db_conn):
    store(db_conn, {}, {"Checklist!L2": "Huế"})
    node_id = nodes(client, type="Destination", q="hue")[0]["id"]
    assert [f.name for f in destination_facts(db_conn, node_id)] == ["Huế"]
