"""The shared collection of real trips for the dashboard: its definition, and its nodes one step at
a time. Open to every caller; personal details are removed when the files are imported."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Path, Query

from api.deps import Conn
from api.envelope import ApiResponse
from db.repositories import ontology
from domain.destination_facts import RealTrips, summarize
from domain.ontology import EDGES, NODES, Group, Label, PropType
from utils.text import clean_text

MAX_QUERY_LEN = 100
MAX_BIGINT = 2**63 - 1

router = APIRouter()


@dataclass(frozen=True)
class PropOut:
    name: str
    type: PropType
    label: Label


# One node type; count is None for a type that only exists in the diagram
@dataclass(frozen=True)
class NodeTypeOut:
    type: str
    label: Label
    group: Group
    count: int | None
    props: list[PropOut]


@dataclass(frozen=True)
class EdgeTypeOut:
    type: str
    source: str
    target: str
    label: Label


@dataclass(frozen=True)
class OntologyOut:
    nodes: list[NodeTypeOut]
    edges: list[EdgeTypeOut]


# One node and what it is linked to; real_trips is set for a destination only
@dataclass(frozen=True)
class NodeDetailOut:
    node: ontology.NodeRow
    neighbours: list[ontology.Neighbour]
    truncated: bool
    real_trips: RealTrips | None


# GET /ontology - The node and edge types, with how many nodes of each are stored
@router.get("/ontology")
def get_ontology(conn: Conn) -> ApiResponse[OntologyOut]:
    counts = ontology.count_by_type(conn)
    nodes = [
        NodeTypeOut(
            type=name,
            label=node.label,
            group=node.group,
            count=counts.get(name, 0) if node.stored else None,
            props=[PropOut(prop, spec.type, spec.label) for prop, spec in node.props.items()],
        )
        for name, node in NODES.items()
    ]
    edges = [EdgeTypeOut(e.type, e.source, e.target, e.label) for e in EDGES]
    return ApiResponse(success=True, data=OntologyOut(nodes, edges))


# GET /ontology/nodes - Up to 50 nodes, by type and by text
@router.get("/ontology/nodes")
def list_nodes(
    conn: Conn,
    type_: Annotated[str | None, Query(alias="type")] = None,
    q: Annotated[str, Query(max_length=MAX_QUERY_LEN)] = "",
) -> ApiResponse[list[ontology.NodeRow]]:
    # Composing letters can make the text up to three times longer
    found = ontology.search_nodes(conn, type_, clean_text(q, 3 * MAX_QUERY_LEN))
    return ApiResponse(success=True, data=found)


# GET /ontology/nodes/{node_id} - One node, its neighbours and the numbers of a destination
@router.get("/ontology/nodes/{node_id}")
def get_node(
    conn: Conn, node_id: Annotated[int, Path(ge=1, le=MAX_BIGINT)]
) -> ApiResponse[NodeDetailOut]:
    node = ontology.get_node(conn, node_id)
    linked, truncated = ontology.neighbours(conn, node_id)
    facts = ontology.destination_facts(conn, node_id) if node.type == "Destination" else []
    real_trips = summarize(facts[0], None) if facts else None
    return ApiResponse(success=True, data=NodeDetailOut(node, linked, truncated, real_trips))
