from __future__ import annotations

from datetime import date
from typing import Any, Literal

from orchestration.flows.booking import FlightParams, HotelParams
from orchestration.routing_schema import (
    CallsParams,
    FunctionCall,
    NoParams,
    RoutingDecision,
    RoutingMeta,
    RoutingStep,
)
from orchestration.task_planner import FLOW_INTENT, FLOW_WORK, Task, plan_task

MESSAGE = "Tìm khách sạn ở Đà Nẵng"
META = RoutingMeta(model_id="m", attempts=1, input_tokens=0, output_tokens=0, error=None)


def decision(status: Literal["routed", "fallback"], steps: list[Any]) -> RoutingDecision:
    return RoutingDecision(
        status=status,
        architecture="router" if len(steps) == 1 else ("sequential" if steps else None),
        steps=steps,
        aggregation=None,
        clarification=None,
        reasoning="r",
        meta=META,
    )


def step(agent: str, task: str = "hotels in Da Nang") -> RoutingStep:
    return RoutingStep(id="s1", agent=agent, task=task)


def test_routed_step_gives_its_flow_and_task():
    got = plan_task(decision("routed", [step("hotel_search")]), MESSAGE)
    assert got == Task(
        flow="hotel_search", picked="hotel_search", text="hotels in Da Nang", params=HotelParams()
    )


def test_flow_not_in_catalog_falls_back_to_normal_answer():
    got = plan_task(decision("routed", [step("weather")]), MESSAGE)
    assert got == Task(
        flow="normal_answer", picked="weather", text="hotels in Da Nang", params=NoParams()
    )


def test_web_lookup_is_no_longer_a_flow():
    got = plan_task(decision("routed", [step("web_lookup", "festivals")]), MESSAGE)
    assert got == Task(
        flow="normal_answer", picked="web_lookup", text="festivals", params=NoParams()
    )


def test_fallback_without_steps_runs_normal_answer_on_the_message():
    got = plan_task(decision("fallback", []), MESSAGE)
    assert got == Task(flow="normal_answer", picked="none", text=MESSAGE, params=NoParams())


def test_multi_step_decision_runs_only_the_first_step():
    steps = [step("advice", "find events"), step("edit_plan", "add them")]
    got = plan_task(decision("routed", steps), MESSAGE)
    assert got == Task(
        flow="advice", picked="advice", text="find events", params=NoParams(), has_more=True
    )


def test_blank_task_uses_the_message():
    blank = RoutingStep.model_construct(id="s1", agent="advice", task="   ")
    got = plan_task(decision("routed", [blank]), MESSAGE)
    assert got == Task(flow="advice", picked="advice", text=MESSAGE, params=NoParams())


def test_routed_step_gives_its_params():
    params = {"origin": "Hà Nội", "return": "2026-12-20"}
    flight = RoutingStep(id="s1", agent="flight_search", task="vé Hà Nội Đà Nẵng", params=params)
    got = plan_task(decision("routed", [flight]), MESSAGE)
    assert got.params == FlightParams(origin="Hà Nội", return_=date(2026, 12, 20))


def test_fallback_gives_empty_params():
    assert plan_task(decision("fallback", []), MESSAGE).params == NoParams()


def test_flow_not_in_catalog_gives_empty_params():
    weather = RoutingStep(id="s1", agent="weather", task="t", params={"city": "Huế"})
    assert plan_task(decision("routed", [weather]), MESSAGE).params == NoParams()


def test_edit_plan_step_gives_its_calls():
    params = {"calls": [{"name": "set_travelers", "params": {"travelers": 5}}]}
    edit = RoutingStep(id="s1", agent="edit_plan", task="5 people", params=params)
    assert plan_task(decision("routed", [edit]), MESSAGE).params == CallsParams(
        calls=(FunctionCall(name="set_travelers", params={"travelers": 5}),)
    )


def test_every_flow_has_a_name_for_the_note_on_the_rest():
    assert set(FLOW_WORK) == set(FLOW_INTENT)
