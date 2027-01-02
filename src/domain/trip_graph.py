"""Real trips: one as read from its Excel file, and all of them as the nodes and edges to store."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Literal

from domain.ontology import canonical, edge_from_trip
from utils.text import place_key

# The type and key of a node
NodeRef = tuple[str, str]


# One visit, leg or expense; ref is where it was read, such as "Itinerary!5", and props are JSON-ready
@dataclass(frozen=True)
class TripRow:
    type: Literal["Visit", "Leg", "Expense"]
    ref: str
    label: str
    props: Mapping[str, Any]
    place: str | None = None


# One file; shared holds the (key, label) pairs of every shared node that has a cell
@dataclass(frozen=True)
class ParsedTrip:
    destination: str
    start: date
    end: date
    has_foreign_currency: bool
    props: Mapping[str, Any]
    shared: Mapping[str, tuple[tuple[str, str], ...]]
    rows: tuple[TripRow, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class GraphNode:
    type: str
    key: str
    label: str
    props: Mapping[str, Any]


@dataclass(frozen=True)
class GraphEdge:
    type: str
    source: NodeRef
    target: NodeRef


@dataclass(frozen=True)
class Graph:
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]


# Where a destination is; its name stays the one in the file
@dataclass(frozen=True)
class Location:
    country: str
    lat: float
    lon: float


# The same content gives the same key, whatever the file is called and whoever saved it last
def trip_key(trip: ParsedTrip) -> str:
    content = json.dumps(asdict(trip), sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()


# The key of a destination, one for every spelling of its name
def destination_key(country: str, name: str) -> str:
    return f"{country}:{place_key(canonical('Destination', name))}"


# Every trip as nodes and edges, shared nodes once; locations is keyed by ParsedTrip.destination.
# The order of the trips does not change the result
def build_graph(trips: Sequence[ParsedTrip], locations: Mapping[str, Location]) -> Graph:
    nodes: dict[NodeRef, GraphNode] = {}
    edges: set[GraphEdge] = set()

    # Keep the first node of a key and return its reference
    def add(type_: str, key: str, label: str, props: Mapping[str, Any]) -> NodeRef:
        nodes.setdefault((type_, key), GraphNode(type_, key, label, props))
        return type_, key

    for key, trip in sorted({trip_key(t): t for t in trips}.items(), key=lambda kt: kt[0]):
        location = locations[trip.destination]
        source = add("Trip", key, f"{trip.destination} {trip.start:%m/%Y}", trip.props)
        place = add(
            "Destination",
            destination_key(location.country, trip.destination),
            trip.destination,
            {"name": trip.destination, **asdict(location)},
        )
        targets = [place]
        days = (trip.end - trip.start).days + 1
        for month in sorted({(trip.start + timedelta(days=n)).month for n in range(days)}):
            targets.append(add("Season", str(month), f"Tháng {month}", {}))
        for type_, values in trip.shared.items():
            targets += [add(type_, value, label, {}) for value, label in values]

        for row in trip.rows:
            step = add(row.type, f"{key}/{row.ref}", row.label, row.props)
            targets.append(step)
            if row.place is not None:
                name = canonical("Place", row.place)
                spot = add("Place", f"{place[1]}/{place_key(name)}", name, {"name": name})
                edges |= {GraphEdge("at", step, spot), GraphEdge("in_destination", spot, place)}
        edges |= {GraphEdge(edge_from_trip(t[0]), source, t) for t in targets}

    return Graph(
        tuple(nodes[ref] for ref in sorted(nodes)),
        tuple(sorted(edges, key=lambda e: (e.type, e.source, e.target))),
    )
