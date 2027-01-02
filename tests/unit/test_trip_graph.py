from __future__ import annotations

from dataclasses import replace
from typing import Any

from domain import ontology
from domain.ontology import EDGES, Edge, Node
from domain.trip_graph import Graph, Location, ParsedTrip, build_graph, trip_key
from tests.fixtures.trip_files import trip_file
from utils.xlsx_reader import read_trip

QUY_NHON = Location("VN", 13.77, 109.22)
LOCATIONS = {"Quy Nhơn": QUY_NHON}


def trip(cells: dict[str, Any] | None = None) -> ParsedTrip:
    return read_trip(trip_file(cells))


# A later trip to the same beach, spelled another way
def later_trip() -> ParsedTrip:
    return trip(
        {
            "Checklist!L4": "10/03/2026 - 11/03/2026",
            "Itinerary!A3": "10/3",
            "Itinerary!A5": "11/3",
            "Itinerary!C4": "Lặn (ky co)",
        }
    )


def keys(graph: Graph, type_: str) -> list[str]:
    return [n.key for n in graph.nodes if n.type == type_]


def test_two_trips_share_destination_style_and_place():
    graph = build_graph([trip(), later_trip()], LOCATIONS)
    assert keys(graph, "Destination") == ["VN:quynhon"]
    assert keys(graph, "Place") == ["VN:quynhon/kyco"]
    assert keys(graph, "Style") == ["food", "relax"]
    assert len(keys(graph, "Trip")) == 2
    assert len([e for e in graph.edges if e.type == "at"]) == 2
    assert len([e for e in graph.edges if e.type == "in_destination"]) == 1


def test_nodes_carry_labels_and_props():
    nodes = {(n.type, n.key): n for n in build_graph([trip()], LOCATIONS).nodes}
    destination = nodes["Destination", "VN:quynhon"]
    assert destination.props == {"name": "Quy Nhơn", "country": "VN", "lat": 13.77, "lon": 109.22}
    assert nodes["Season", "12"].label == "Tháng 12"
    assert [n.label for n in nodes.values() if n.type == "Trip"] == ["Quy Nhơn 12/2025"]


def test_every_stored_property_is_declared_and_every_required_one_is_there():
    for node in build_graph([trip()], LOCATIONS).nodes:
        props = ontology.NODES[node.type].props
        assert set(node.props) <= set(props)
        assert {name for name, p in props.items() if p.required} <= set(node.props)


def test_season_covers_every_month_of_the_trip():
    cells = {
        "Checklist!L4": "30/12/2025 - 02/01/2026",
        "Itinerary!A3": "30/12",
        "Itinerary!A5": "1/1",
    }
    assert set(keys(build_graph([trip(cells)], LOCATIONS), "Season")) == {"12", "1"}


def test_every_edge_is_declared_and_connected():
    graph = build_graph([trip(), later_trip()], LOCATIONS)
    declared = {(e.type, e.source, e.target) for e in EDGES}
    nodes = {(n.type, n.key) for n in graph.nodes}
    assert all((e.type, e.source[0], e.target[0]) in declared for e in graph.edges)
    assert all(e.source in nodes and e.target in nodes for e in graph.edges)


def test_visit_without_a_place_has_no_at_edge():
    graph = build_graph([trip()], LOCATIONS)
    [edge] = [e for e in graph.edges if e.type == "at"]
    assert edge.source[1].endswith("/Itinerary!4")


def test_file_order_does_not_change_the_graph():
    a, b = trip(), later_trip()
    assert build_graph([a, b], LOCATIONS) == build_graph([b, a], LOCATIONS)


def test_a_shared_node_declared_with_a_cell_is_linked(monkeypatch):
    label = {"vi": "Nhóm", "en": "Group"}
    group = Node(label, "shared", {}, cell="Checklist!L7")
    monkeypatch.setitem(ontology.NODES, "Group", group)
    monkeypatch.setattr(ontology, "EDGES", (*EDGES, Edge("has_group", "Trip", "Group", label)))
    graph = build_graph([trip()], LOCATIONS)
    assert [(n.key, n.label) for n in graph.nodes if n.type == "Group"] == [("cap doi", "Cặp đôi")]
    [edge] = [e for e in graph.edges if e.type == "has_group"]
    assert (edge.source[0], edge.target) == ("Trip", ("Group", "cap doi"))


def test_same_content_has_the_same_key():
    assert trip_key(trip()) == trip_key(trip())
    assert trip_key(trip()) != trip_key(replace(trip(), destination="Huế"))
