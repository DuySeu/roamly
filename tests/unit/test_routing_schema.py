from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field

from orchestration.routing_schema import (
    AgentSpec,
    CallsParams,
    FunctionSpec,
    NoParams,
    clean_calls,
    describe_functions,
    describe_params,
    parse_output,
)


class StayParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    place: str | None = None
    check_in: date | None = None


CATALOG = [AgentSpec(name="hotel_search", description="hotels", params=StayParams)]


# The classifier's JSON for one routed step, with params when given
def route_json(agent: str = "hotel_search", **step: Any) -> str:
    return json.dumps(
        {
            "status": "routed",
            "architecture": "router",
            "steps": [{"id": "s1", "agent": agent, "task": "khách sạn", **step}],
            "aggregation": None,
            "clarification": None,
            "reasoning": "fits",
        }
    )


def test_params_default_to_empty_object():
    output, errors = parse_output(route_json(), CATALOG)
    assert errors == [] and output is not None and output.steps[0].params == {}


@pytest.mark.parametrize("params", ["Đà Nẵng", ["Huế"], None, 3])
def test_non_object_params_become_empty(params: Any):
    output, errors = parse_output(route_json(params=params), CATALOG)
    assert errors == [] and output is not None and output.steps[0].params == {}


def test_unknown_param_keys_are_dropped(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO)
    output, _ = parse_output(route_json(params={"place": "Đà Nẵng", "destination": "Huế"}), CATALOG)
    assert output is not None and output.steps[0].params == {"place": "Đà Nẵng"}
    assert "steps[0].params.destination: not a param of hotel_search" in caplog.text


def test_bad_field_is_dropped_others_kept():
    output, errors = parse_output(
        route_json(params={"place": "Huế", "check_in": "2026-02-31"}), CATALOG
    )
    assert errors == [] and output is not None and output.steps[0].params == {"place": "Huế"}


def test_good_date_is_kept_in_json_form():
    output, _ = parse_output(route_json(params={"check_in": "2026-12-20"}), CATALOG)
    assert output is not None and output.steps[0].params == {"check_in": "2026-12-20"}


def test_unknown_agent_is_still_a_routing_error():
    output, errors = parse_output(route_json("weather", params={"place": "Huế"}), CATALOG)
    assert output is None and errors[0].startswith("steps[0].agent:")


def test_describe_params_lists_alias_kind_and_description():
    class P(BaseModel):
        place: str | None = Field(default=None, description="where to stay")
        return_: date | None = Field(default=None, alias="return")
        scope: Literal["per_person", "total"] | None = None
        styles: tuple[Literal["beach", "food"], ...] = ()
        nights: int | None = None

    assert describe_params(P) == (
        "place (text): where to stay; return (date); scope (one of per_person, total); "
        "styles (list of beach, food); nights (number)"
    )


def test_describe_params_of_no_params_is_none():
    assert describe_params(NoParams) == "none"


class Travelers(BaseModel):
    travelers: int | None = Field(default=None, ge=1, le=50)


class Days(BaseModel):
    days: tuple[int, ...] = ()


FUNCTIONS = (
    FunctionSpec(name="set_travelers", description="New head count", params=Travelers),
    FunctionSpec(name="edit_days", description="Rewrite days", params=Days),
    FunctionSpec(name="edit_checklist", description="Change the checklist"),
)


def test_clean_calls_keeps_good_calls_and_drops_bad_ones():
    raw = [
        {"name": "set_travelers", "params": {"travelers": 3, "color": "red"}},
        {"name": "set_travelers", "params": {"travelers": 0}},
        {"name": "drop_table", "params": {}},
        {"name": "edit_checklist"},
        "junk",
    ]
    kept, dropped = clean_calls(FUNCTIONS, raw, "p")
    assert kept == [
        {"name": "set_travelers", "params": {"travelers": 3}},
        {"name": "edit_checklist", "params": {}},
    ]
    # color, travelers 0, its now empty call, drop_table, junk
    assert len(dropped) == 5


def test_calls_that_are_not_a_list_become_empty():
    assert clean_calls(FUNCTIONS, "set_travelers", "p")[0] == []


@pytest.mark.parametrize("params", [{"days": []}, {"days": None}, {}, "x"])
def test_call_without_any_value_is_dropped(params: Any):
    assert clean_calls(FUNCTIONS, [{"name": "edit_days", "params": params}], "p")[0] == []


def test_describe_functions_lists_each_with_its_params():
    assert describe_functions(FUNCTIONS[:2]) == (
        "    - set_travelers: New head count\n      params: travelers (number)\n"
        "    - edit_days: Rewrite days\n      params: days (list of number)"
    )


def test_parse_output_cleans_calls_of_an_agent_with_functions():
    catalog = [
        AgentSpec(name="edit_plan", description="d", params=CallsParams, functions=FUNCTIONS)
    ]
    good = {"name": "set_travelers", "params": {"travelers": 3}}
    params = {"calls": [good, {"name": "drop_table"}]}
    output, errors = parse_output(route_json("edit_plan", params=params), catalog)
    assert errors == [] and output is not None
    assert output.steps[0].params == {"calls": [good]}
