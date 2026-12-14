from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from agents.orchestrator_agent import OrchestratorAgent
from core.constants import ModelId
from models.llm_factory import ProviderCallError
from models.model_router import CallContext, ModelRouter
from orchestration.routing_schema import AgentSpec, CallsParams, FunctionSpec
from tests.fakes import FakeProvider, FakeSink

MODEL_A = ModelId.LING_3_2_FLASH
MODEL_B = ModelId.NEMOTRON_3_5_SUPER_VL
CATALOG = [AgentSpec(name="advice", description="travel advice")]
MESSAGES = [{"role": "user", "content": "hi"}]


# The classifier's JSON for one routed step
def route_json(agent: str) -> str:
    step = {"id": "s1", "agent": agent, "task": "do it"}
    return json.dumps(
        {
            "status": "routed",
            "architecture": "router",
            "steps": [step],
            "aggregation": None,
            "clarification": None,
            "reasoning": "fits",
        }
    )


def make_router(
    provider: FakeProvider, models: Sequence[str] = (MODEL_A,)
) -> tuple[ModelRouter, FakeSink]:
    sink = FakeSink()
    router = ModelRouter(
        llm=provider,
        models={"orchestrate": list(models)},
        sink=sink,
        reset_hour_utc=0,
        now=lambda: datetime(2026, 11, 25, 15, 0, tzinfo=UTC),
    )
    return router, sink


def test_route_falls_back_then_repairs_and_reports_the_model_that_answered():
    # MODEL_A is down, MODEL_B names an unknown agent, then its repair names a catalog agent
    down = ProviderCallError("provider_error", "OpenRouterDefaultError: 503 down")
    provider = FakeProvider([down, route_json("nope"), down, route_json("advice")])
    router, sink = make_router(provider, (MODEL_A, MODEL_B))
    decision = OrchestratorAgent(router).route(MESSAGES, CATALOG, CallContext())
    assert decision.status == "routed" and decision.steps[0].agent == "advice"
    assert (decision.meta.model_id, decision.meta.attempts) == (MODEL_B, 2)
    assert [(r.purpose, r.model_id, r.outcome) for r in sink.logs] == [
        ("orchestrate", MODEL_A, "provider_error"),
        ("orchestrate", MODEL_B, "ok"),
        ("orchestrate", MODEL_A, "provider_error"),
        ("orchestrate", MODEL_B, "ok"),
    ]


def test_route_returns_fallback_when_repair_is_still_invalid():
    router, _ = make_router(FakeProvider([route_json("nope"), route_json("nope")]))
    decision = OrchestratorAgent(router).route(MESSAGES, CATALOG, CallContext())
    assert decision.status == "fallback"
    assert decision.meta.error and decision.meta.attempts == 2


def test_route_sends_today_and_draft_before_the_request():
    provider = FakeProvider([route_json("advice")])
    router, _ = make_router(provider)
    history = [{"role": "assistant", "content": "chào"}, *MESSAGES]
    OrchestratorAgent(router).route(
        history, CATALOG, CallContext(), today=date(2026, 12, 1), draft={"origin": "Hà Nội"}
    )
    content = provider.calls[0][0][-1]["content"]
    assert content == (
        "<today>\n2026-12-01\n</today>\n"
        '<draft>\n{"origin": "Hà Nội"}\n</draft>\n'
        "<conversation>\nassistant: chào\n</conversation>\n"
        "<request>\nhi\n</request>"
    )


def test_route_without_today_and_draft_sends_neither():
    provider = FakeProvider([route_json("advice")])
    router, _ = make_router(provider)
    OrchestratorAgent(router).route(MESSAGES, CATALOG, CallContext())
    assert provider.calls[0][0][-1]["content"] == "<request>\nhi\n</request>"


def test_prompt_lists_each_agent_with_its_params():
    class StayParams(BaseModel):
        place: str | None = Field(default=None, description="where to stay")

    catalog = [*CATALOG, AgentSpec(name="hotel_search", description="hotels", params=StayParams)]
    provider = FakeProvider([route_json("advice")])
    router, _ = make_router(provider)
    OrchestratorAgent(router).route(MESSAGES, catalog, CallContext())
    system_prompt = provider.calls[0][1]
    assert "- advice: travel advice\n  params: none\n" in system_prompt
    assert "- hotel_search: hotels\n  params: place (text): where to stay\n" in system_prompt


def test_route_sends_the_open_trip_after_today():
    provider = FakeProvider([route_json("advice")])
    router, _ = make_router(provider)
    trip = "2026-12-20 to 2026-12-23, 4 travelers"
    OrchestratorAgent(router).route(
        MESSAGES, CATALOG, CallContext(), today=date(2026, 12, 1), trip=trip
    )
    content = provider.calls[0][0][-1]["content"]
    assert content.startswith(f"<today>\n2026-12-01\n</today>\n<trip>\n{trip}\n</trip>\n")


def test_prompt_lists_the_functions_of_an_agent():
    function = FunctionSpec(name="edit_checklist", description="Change the checklist")
    spec = AgentSpec(
        name="edit_plan", description="edits", params=CallsParams, functions=(function,)
    )
    provider = FakeProvider([route_json("advice")])
    router, _ = make_router(provider)
    OrchestratorAgent(router).route(MESSAGES, [*CATALOG, spec], CallContext())
    assert (
        "- edit_plan: edits\n  functions, for calls:\n"
        "    - edit_checklist: Change the checklist\n      params: none\n"
    ) in provider.calls[0][1]
