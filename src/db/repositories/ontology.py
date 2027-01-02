"""The stored graph of real trips (see domain.ontology for what its nodes and edges mean)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby
from typing import Any, Literal

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from core.exceptions import NotFound
from db.queries import QUERIES_DIR, load_queries
from domain.destination_facts import DestinationFacts, TripFacts
from domain.ontology import EDGES, NODES
from domain.trip_graph import Graph, NodeRef
from utils.text import place_key

QUERIES = load_queries(QUERIES_DIR / "ontology.sql")
# Rows of a type or edge that left the definition stay stored until the next import, but hidden
STORED_TYPES = [name for name, node in NODES.items() if node.stored]
SHARED_TYPES = [name for name in STORED_TYPES if NODES[name].group == "shared"]
EDGE_TYPES = [edge.type for edge in EDGES]
MAX_PLACES = 5
MAX_NOTES = 3
NOTE_LENGTH = 200


# A stored node with the properties its type still has
@dataclass(frozen=True)
class NodeRow:
    id: int
    type: str
    label: str
    props: dict[str, Any]


# A node one edge away; "out" when the edge starts at the node that was asked about
@dataclass(frozen=True)
class Neighbour:
    edge: str
    direction: Literal["out", "in"]
    node: NodeRow


# Put this graph in the place of everything stored, or change nothing when it fails
def replace_all(conn: Connection[Any], graph: Graph) -> None:
    with conn.transaction(), conn.cursor() as cur:
        # A second import waits here; readers go on seeing the old rows until the commit
        cur.execute(QUERIES["lock_nodes"])
        cur.execute(QUERIES["delete_nodes"])
        cur.executemany(
            QUERIES["insert_node"],
            [
                {"type": n.type, "key": n.key, "label": n.label, "props": Jsonb(dict(n.props))}
                for n in graph.nodes
            ],
        )

        ids: dict[NodeRef, int] = {
            (type_, key): id_ for type_, key, id_ in cur.execute(QUERIES["node_ids"])
        }
        missing = {ref for e in graph.edges for ref in (e.source, e.target) if ref not in ids}
        if missing:
            raise ValueError(f"edges name nodes that are not in the graph: {sorted(missing)}")
        cur.executemany(
            QUERIES["insert_edge"],
            [
                {"type": e.type, "source_id": ids[e.source], "target_id": ids[e.target]}
                for e in graph.edges
            ],
        )


# How many nodes of each type are stored
def count_by_type(conn: Connection[Any]) -> dict[str, int]:
    return dict(conn.execute(QUERIES["count_by_type"]).fetchall())


# Nodes whose label or place name contains the text, of one type or of all
def search_nodes(
    conn: Connection[Any], type_: str | None, q: str, limit: int = 50
) -> list[NodeRow]:
    types = STORED_TYPES if type_ is None else [t for t in STORED_TYPES if t == type_]
    params = {
        "types": types,
        "shared_types": SHARED_TYPES,
        "q": q,
        "name_key": place_key(q),
        "limit": limit,
    }
    with conn.cursor(row_factory=dict_row) as cur:
        return [_node(row) for row in cur.execute(QUERIES["search_nodes"], params)]


# One node; NotFound when it is not there, which every import makes true of the old ids
def get_node(conn: Connection[Any], node_id: int) -> NodeRow:
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(QUERIES["get_node"], {"id": node_id, "types": STORED_TYPES}).fetchone()
    if row is None:
        raise NotFound(f"Ontology node {node_id} not found")
    return _node(row)


# The nodes linked to one node, and whether there are more than the limit
def neighbours(
    conn: Connection[Any], node_id: int, limit: int = 100
) -> tuple[list[Neighbour], bool]:
    params = {"id": node_id, "edges": EDGE_TYPES, "types": STORED_TYPES, "limit": limit + 1}
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(QUERIES["neighbours"], params).fetchall()
    found = [Neighbour(row["edge"], row["direction"], _node(row)) for row in rows[:limit]]
    return found, len(rows) > limit


# What the trips show, for every destination or for one
def destination_facts(conn: Connection[Any], node_id: int | None = None) -> list[DestinationFacts]:
    with conn.cursor(row_factory=dict_row) as cur:
        trips = cur.execute(QUERIES["destination_trips"], {"id": node_id}).fetchall()
        places: defaultdict[int, list[str]] = defaultdict(list)
        for row in cur.execute(QUERIES["destination_places"], {"id": node_id}):
            places[row["id"]].append(row["label"])

    found = []
    for id_, group in groupby(trips, key=lambda row: row["id"]):
        rows = list(group)
        tips = dict.fromkeys(r["trip"]["tips"] for r in rows if r["trip"].get("tips"))
        found.append(
            DestinationFacts(
                name=rows[0]["name"],
                country=rows[0]["country"],
                trips=tuple(_trip_facts(row) for row in rows),
                places=tuple(places[id_][:MAX_PLACES]),
                notes=tuple(tip[:NOTE_LENGTH] for tip in list(tips)[:MAX_NOTES]),
            )
        )
    return found


# One row of destination_trips, its costs divided by the number of travelers
def _trip_facts(row: Mapping[str, Any]) -> TripFacts:
    trip = row["trip"]
    travelers = Decimal(trip["travelers"])
    return TripFacts(
        days=trip["days"],
        months=frozenset(row["months"]),
        origin=trip.get("origin"),
        styles=frozenset(row["styles"]),
        basis=row["kind"],
        travel_cost=row["travel"] / travelers,
        other_cost=row["other"] / travelers,
        rating=row["rating"],
    )


# A row as a node, without the properties its type no longer has
def _node(row: Mapping[str, Any]) -> NodeRow:
    declared = NODES[row["type"]].props
    props = {name: row["props"][name] for name in declared if name in row["props"]}
    return NodeRow(row["id"], row["type"], row["label"], props)
