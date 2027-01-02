"""The ontology of the shared trip collection: every node, property and edge, the Excel cell each
property comes from, and the other names of a place.

Change this file and import the Excel files again; no migration is needed. A property with a ``cell``
is read by ``utils.xlsx_reader`` without further code; one without is set by code. The module checks
itself when it loads."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from domain.plan import CATEGORY_LABELS_VI, Category
from domain.trip_request import STYLE_LABELS, Language
from utils.text import fold_place, place_key

PropType = Literal["text", "integer", "number", "money", "date"]
Group = Literal["request", "trip", "shared"]
Label = Mapping[Language, str]

SHEETS = ("Itinerary", "Checklist", "Summary")
# The sheet whose rows make each node; a property of these nodes comes from a column of that sheet
ROW_SHEETS: Mapping[str, str] = {
    "Visit": "Itinerary",
    "Leg": "Itinerary",
    "Expense": "Summary",
}
CELL = re.compile(rf"({'|'.join(SHEETS)})!([A-Z]+)([1-9]\d*)?")


# One property. money is VND; choices maps fold_place(text) to the stored value, and any other text
# is left out with a warning
@dataclass(frozen=True)
class Prop:
    type: PropType
    label: Label
    cell: str | None = None
    required: bool = False
    choices: Mapping[str, str] | None = None


# One node type. A shared node with a cell gets one node per comma-separated value of that cell;
# choices maps fold_place(value) to the node's key, and any other value is an error
@dataclass(frozen=True)
class Node:
    label: Label
    group: Group
    props: Mapping[str, Prop]
    cell: str | None = None
    choices: Mapping[str, str] | None = None
    stored: bool = True


# One relation between two node types
@dataclass(frozen=True)
class Edge:
    type: str
    source: str
    target: str
    label: Label


CATEGORY_LABELS_EN: Mapping[Category, str] = {
    "transport": "Transport",
    "accommodation": "Stay",
    "food": "Food",
    "shopping": "Shopping",
    "service": "Service",
    "sightseeing": "Sightseeing",
}
CATEGORY_CHOICES: Mapping[str, str] = {
    fold_place(label): code
    for labels in (CATEGORY_LABELS_VI, CATEGORY_LABELS_EN)
    for code, label in labels.items()
}
GROUP_CHOICES: Mapping[str, str] = {
    fold_place(label): code
    for code, labels in {
        "solo": ("Một mình", "Solo"),
        "couple": ("Cặp đôi", "Couple"),
        "family": ("Gia đình", "Family"),
        "friends": ("Bạn bè", "Friends"),
    }.items()
    for label in labels
}
STYLE_CHOICES: Mapping[str, str] = {
    **{code: code for code in STYLE_LABELS["en"]},
    **{fold_place(text): code for labels in STYLE_LABELS.values() for code, text in labels.items()},
    # The form's Vietnamese name for this style
    fold_place("Về đêm"): "nightlife",
}

NODES: Mapping[str, Node] = {
    # Only for the diagram: the real data is conversations.request_draft
    "Request": Node({"vi": "Nhu cầu", "en": "Request"}, "request", {}, stored=False),
    "Trip": Node(
        {"vi": "Chuyến đi", "en": "Trip"},
        "trip",
        {
            "start_date": Prop("date", {"vi": "Ngày đi", "en": "Start date"}, required=True),
            "end_date": Prop("date", {"vi": "Ngày về", "en": "End date"}, required=True),
            "days": Prop("integer", {"vi": "Số ngày", "en": "Days"}, required=True),
            "travelers": Prop(
                "integer", {"vi": "Số người", "en": "Travelers"}, "Itinerary!K8", required=True
            ),
            "origin": Prop("text", {"vi": "Xuất phát", "en": "From"}, "Checklist!L3"),
            "group": Prop(
                "text", {"vi": "Nhóm", "en": "Group"}, "Checklist!L7", choices=GROUP_CHOICES
            ),
            "budget_per_person": Prop(
                "money", {"vi": "Budget/người", "en": "Budget/person"}, "Checklist!L9"
            ),
            "weather": Prop("text", {"vi": "Thời tiết", "en": "Weather"}, "Checklist!L14"),
            "tips": Prop("text", {"vi": "Lưu ý", "en": "Good to know"}, "Checklist!L15"),
        },
    ),
    "Visit": Node(
        {"vi": "Lượt ghé", "en": "Visit"},
        "trip",
        {
            "name": Prop("text", {"vi": "Tên", "en": "Name"}, required=True),
            "date": Prop("date", {"vi": "Ngày", "en": "Date"}, required=True),
            "time": Prop("text", {"vi": "Giờ", "en": "Time"}),
            "note": Prop("text", {"vi": "Ghi chú", "en": "Note"}, "Itinerary!G"),
            "category": Prop(
                "text",
                {"vi": "Danh mục", "en": "Category"},
                "Itinerary!M",
                choices=CATEGORY_CHOICES,
            ),
            "rating": Prop("integer", {"vi": "Điểm (1-5)", "en": "Rating (1-5)"}, "Itinerary!N"),
        },
    ),
    "Leg": Node(
        {"vi": "Chặng đi", "en": "Leg"},
        "trip",
        {
            "name": Prop("text", {"vi": "Tên", "en": "Name"}, required=True),
            "date": Prop("date", {"vi": "Ngày", "en": "Date"}, required=True),
            "time": Prop("text", {"vi": "Giờ", "en": "Time"}),
            "mode": Prop(
                "text", {"vi": "Phương tiện", "en": "Transport"}, "Itinerary!D", required=True
            ),
            "price_per_person": Prop("money", {"vi": "Giá/người", "en": "Price/person"}),
            "note": Prop("text", {"vi": "Ghi chú", "en": "Note"}, "Itinerary!G"),
        },
    ),
    # kind is "actual" (from Summary) or "planned"; amounts are for the whole group
    "Expense": Node(
        {"vi": "Khoản chi", "en": "Expense"},
        "trip",
        {
            "name": Prop("text", {"vi": "Tên", "en": "Name"}, required=True),
            "category": Prop("text", {"vi": "Danh mục", "en": "Category"}),
            "kind": Prop("text", {"vi": "Loại", "en": "Kind"}, required=True),
            "amount": Prop("number", {"vi": "Số tiền", "en": "Amount"}, required=True),
            "currency": Prop("text", {"vi": "Tiền tệ", "en": "Currency"}, required=True),
            "amount_vnd": Prop("money", {"vi": "Thành tiền", "en": "Amount in VND"}, required=True),
        },
    ),
    "Place": Node(
        {"vi": "Địa điểm", "en": "Place"},
        "shared",
        {"name": Prop("text", {"vi": "Tên", "en": "Name"}, required=True)},
    ),
    "Destination": Node(
        {"vi": "Điểm đến", "en": "Destination"},
        "shared",
        {
            "name": Prop("text", {"vi": "Tên", "en": "Name"}, required=True),
            "country": Prop("text", {"vi": "Mã nước", "en": "Country code"}, required=True),
            "lat": Prop("number", {"vi": "Vĩ độ", "en": "Latitude"}, required=True),
            "lon": Prop("number", {"vi": "Kinh độ", "en": "Longitude"}, required=True),
        },
    ),
    "Style": Node(
        {"vi": "Phong cách", "en": "Style"},
        "shared",
        {},
        cell="Checklist!L8",
        choices=STYLE_CHOICES,
    ),
    # A month some trip was made in; it does not say that the month is a good one
    "Season": Node({"vi": "Tháng", "en": "Month"}, "shared", {}),
}

EDGES: tuple[Edge, ...] = (
    Edge("wants_style", "Request", "Style", {"vi": "muốn", "en": "wants"}),
    Edge("travels_in", "Request", "Season", {"vi": "đi vào", "en": "travels in"}),
    Edge("suggested", "Request", "Destination", {"vi": "được gợi ý", "en": "suggested"}),
    Edge("to", "Trip", "Destination", {"vi": "đến", "en": "to"}),
    Edge("has_style", "Trip", "Style", {"vi": "theo", "en": "has style"}),
    Edge("in_season", "Trip", "Season", {"vi": "vào", "en": "in"}),
    Edge("has_visit", "Trip", "Visit", {"vi": "gồm lượt ghé", "en": "has visit"}),
    Edge("has_leg", "Trip", "Leg", {"vi": "gồm chặng", "en": "has leg"}),
    Edge("has_expense", "Trip", "Expense", {"vi": "gồm khoản chi", "en": "has expense"}),
    Edge("at", "Visit", "Place", {"vi": "tại", "en": "at"}),
    Edge("in_destination", "Place", "Destination", {"vi": "thuộc", "en": "in"}),
)

# Other names of one place, by node type: alias to the name that is kept. The Destination ones also
# apply to where a trip starts, and are what the geocoder is asked: it answers "Sapa" with a place
# in Romania
ALIASES: Mapping[str, Mapping[str, str]] = {
    "Destination": {
        "Sapa": "Sa Pa",
        "Sài Gòn": "Hồ Chí Minh",
        "Ho Chi Minh City": "Hồ Chí Minh",
        "HCM": "Hồ Chí Minh",
        "TPHCM": "Hồ Chí Minh",
        "HCMC": "Hồ Chí Minh",
        "Băng Cốc": "Bangkok",
    },
    "Place": {"Bà Nà": "Bà Nà Hills"},
}


# Raise ValueError when an edge or alias names a node that is not there, or a cell cannot be read
def check_definition(
    nodes: Mapping[str, Node], edges: tuple[Edge, ...], aliases: Mapping[str, Mapping[str, str]]
) -> None:
    for edge in edges:
        for end in (edge.source, edge.target):
            if end not in nodes:
                raise ValueError(f"edge {edge.type!r} names an unknown node {end!r}")
    for name in aliases:
        if name not in nodes:
            raise ValueError(f"aliases name an unknown node {name!r}")

    for name, node in nodes.items():
        for prop, spec in node.props.items():
            if spec.cell is None:
                continue
            match = CELL.fullmatch(spec.cell)
            if match is None:
                raise ValueError(f"{name}.{prop}: {spec.cell!r} is not a cell of the template")
            sheet, _, row = match.groups()
            if name == "Trip" and row is None:
                raise ValueError(f"{name}.{prop}: {spec.cell!r} needs a row")
            if name in ROW_SHEETS and (row is not None or sheet != ROW_SHEETS[name]):
                raise ValueError(
                    f"{name}.{prop}: {spec.cell!r} is not a column of {ROW_SHEETS[name]}"
                )
            if name != "Trip" and name not in ROW_SHEETS:
                raise ValueError(f"{name}.{prop}: {spec.cell!r} is never read for this node")
        if node.cell is None:
            continue
        match = CELL.fullmatch(node.cell)
        if match is None or match[3] is None or node.group != "shared":
            raise ValueError(f"{name}: {node.cell!r} is not one cell for a shared node")
        if not any((e.source, e.target) == ("Trip", name) for e in edges):
            raise ValueError(f"{name} has a cell but no edge from Trip")


# The name kept for a place that has several; any other name comes back as it is
def canonical(node_type: str, name: str) -> str:
    kept = {place_key(alias): target for alias, target in ALIASES.get(node_type, {}).items()}
    return kept.get(place_key(name), name)


# The type of the edge that links a trip to a node type
def edge_from_trip(node_type: str) -> str:
    return next(e.type for e in EDGES if (e.source, e.target) == ("Trip", node_type))


check_definition(NODES, EDGES, ALIASES)
