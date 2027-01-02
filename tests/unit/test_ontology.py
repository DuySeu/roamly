from __future__ import annotations

import re
from dataclasses import replace

import pytest

from domain.ontology import (
    EDGES,
    NODES,
    Edge,
    Node,
    Prop,
    canonical,
    check_definition,
    edge_from_trip,
)

NODE = Node(label={"vi": "A", "en": "A"}, group="shared", props={})


def test_edge_to_an_unknown_node_is_refused():
    with pytest.raises(ValueError, match="Ghost"):
        check_definition({"A": NODE}, (Edge("to", "A", "Ghost", NODE.label),), {})


@pytest.mark.parametrize("cell", ["Budget!A1", "Itinerary", "Itinerary!7"])
def test_cell_outside_the_template_is_refused(cell):
    prop = Prop("text", NODE.label, cell=cell)
    with pytest.raises(ValueError, match=re.escape(cell)):
        check_definition({"A": replace(NODE, props={"x": prop})}, (), {})


# A row property needs a column of the sheet its rows are on, a Trip property needs one cell
@pytest.mark.parametrize(
    ("node", "cell"),
    [("Trip", "Checklist!L"), ("Visit", "Itinerary!G4"), ("Leg", "Checklist!B")],
)
def test_cell_of_the_wrong_shape_is_refused(node, cell):
    prop = Prop("text", NODE.label, cell=cell)
    with pytest.raises(ValueError, match=re.escape(cell)):
        check_definition({node: replace(NODE, group="trip", props={"x": prop})}, (), {})


def test_shared_node_with_a_cell_needs_an_edge_from_trip():
    with pytest.raises(ValueError, match="Trip"):
        check_definition({"Trip": NODE, "A": replace(NODE, cell="Checklist!L7")}, (), {})


def test_alias_for_an_unknown_node_is_refused():
    with pytest.raises(ValueError, match="Ghost"):
        check_definition({"A": NODE}, (), {"Ghost": {"a": "b"}})


def test_every_label_has_both_languages():
    labels = [n.label for n in NODES.values()] + [e.label for e in EDGES]
    labels += [p.label for n in NODES.values() for p in n.props.values()]
    assert all(set(label) == {"vi", "en"} for label in labels)


def test_canonical_joins_aliases():
    assert canonical("Destination", "TP. Ho Chi Minh City") == "Hồ Chí Minh"
    assert canonical("Destination", "sapa") == "Sa Pa"
    assert canonical("Destination", "Quy Nhơn") == "Quy Nhơn"


def test_edge_from_trip_names_the_edge():
    assert edge_from_trip("Style") == "has_style"


@pytest.mark.parametrize("name", ["TP.HCM", "HCM", "TPHCM", "Sài Gòn", "Saigon", "TP. Hồ Chí Minh"])
def test_ho_chi_minh_city_has_one_name(name):
    assert canonical("Destination", name) == "Hồ Chí Minh"
