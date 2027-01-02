from __future__ import annotations

from typing import Any

import pytest

from db.repositories.ontology import count_by_type, replace_all
from domain.trip_graph import Graph, GraphEdge, GraphNode, Location, build_graph
from tests.fixtures.trip_files import trip_file
from utils.xlsx_reader import read_trip


# The graph of one trip to a destination with this name
def graph_of(name: str) -> Graph:
    trip = read_trip(trip_file({"Checklist!L2": name}))
    return build_graph([trip], {name: Location("VN", 13.77, 109.22)})


# What is stored, without ids
def stored(conn: Any) -> tuple[list[Any], list[Any]]:
    nodes = conn.execute("SELECT type, key, label, props FROM ontology_nodes ORDER BY type, key")
    edges = conn.execute(
        "SELECT e.type, s.type, s.key, t.type, t.key FROM ontology_edges e "
        "JOIN ontology_nodes s ON s.id = e.source_id JOIN ontology_nodes t ON t.id = e.target_id "
        "ORDER BY 1, 2, 3, 4, 5"
    )
    return nodes.fetchall(), edges.fetchall()


def test_replace_all_stores_the_whole_graph(db_conn):
    graph = graph_of("Quy Nhơn")
    replace_all(db_conn, graph)
    nodes, edges = stored(db_conn)
    assert sorted(nodes, key=lambda n: n[:2]) == [
        (n.type, n.key, n.label, dict(n.props)) for n in graph.nodes
    ]
    assert sorted(edges) == sorted((e.type, *e.source, *e.target) for e in graph.edges)


def test_replace_all_removes_what_was_there(db_conn):
    replace_all(db_conn, graph_of("Quy Nhơn"))
    replace_all(db_conn, graph_of("Huế"))
    keys = db_conn.execute("SELECT key FROM ontology_nodes WHERE type = 'Destination'").fetchall()
    assert keys == [("VN:hue",)]
    assert count_by_type(db_conn)["Trip"] == 1


def test_replacing_twice_gives_the_same_rows(db_conn):
    replace_all(db_conn, graph_of("Quy Nhơn"))
    first = stored(db_conn)
    replace_all(db_conn, graph_of("Quy Nhơn"))
    assert stored(db_conn) == first


def test_a_failed_replace_keeps_the_old_store(db_conn):
    replace_all(db_conn, graph_of("Quy Nhơn"))
    first = stored(db_conn)
    broken = Graph(
        (GraphNode("Trip", "a", "A", {}),),
        (GraphEdge("to", ("Trip", "a"), ("Destination", "missing")),),
    )
    with pytest.raises(ValueError, match="missing"):
        replace_all(db_conn, broken)
    assert stored(db_conn) == first


def test_deleting_a_node_deletes_its_edges(db_conn):
    replace_all(db_conn, graph_of("Quy Nhơn"))
    db_conn.execute("DELETE FROM ontology_nodes WHERE type = 'Trip'")
    assert {row[0] for row in stored(db_conn)[1]} == {"at", "in_destination"}
