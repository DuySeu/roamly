"""Routing contract: the decision the orchestrator returns, its semantic checks, and the parser
that turns the orchestrator LLM's raw text into a validated LLMRoutingOutput.

Pydantic holds only per-field constraints. Every cross-field rule lives in
``check_semantics`` so the code-built fallback ``RoutingDecision`` (no steps,
no architecture) is never rejected by a validator.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from types import NoneType, UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from utils.validators import parse_json_as

logger = logging.getLogger(__name__)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Architecture = Literal["router", "sequential", "parallel"]
KINDS: Mapping[type, str] = {str: "text", date: "date", int: "number", Decimal: "number"}


# The params of an agent that takes none
class NoParams(BaseModel):
    model_config = ConfigDict(frozen=True)


# One function an agent can run: its name, when to call it, and the flat model of its params
class FunctionSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: NonEmptyStr
    description: NonEmptyStr
    params: type[BaseModel] = NoParams


# One call of a function, as the orchestrator wrote it and code cleaned it
class FunctionCall(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    params: dict[str, Any] = Field(default_factory=dict)


# The params of an agent that runs functions
class CallsParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    calls: tuple[FunctionCall, ...] = ()


# One agent the caller offers for routing; frozen so a validated name cannot be blanked later.
# params is the flat model its step's params must fit, or CallsParams when the agent has functions
class AgentSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: NonEmptyStr
    description: NonEmptyStr
    params: type[BaseModel] = NoParams
    functions: tuple[FunctionSpec, ...] = ()


# One unit of work for one agent; params the model wrote that are not an object become {}
class RoutingStep(BaseModel):
    id: NonEmptyStr
    agent: NonEmptyStr
    task: NonEmptyStr
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("params", mode="before")
    @classmethod
    def _object_or_empty(cls, value: Any) -> Any:
        return value if isinstance(value, dict) else {}


# How parallel results are merged
class Aggregation(BaseModel):
    strategy: Literal["concat", "synthesize"]
    agent: NonEmptyStr | None


# What the LLM is asked to produce (no meta, no fallback status)
class LLMRoutingOutput(BaseModel):
    status: Literal["routed", "needs_clarification"]
    architecture: Architecture | None
    steps: list[RoutingStep]
    aggregation: Aggregation | None
    clarification: NonEmptyStr | None
    reasoning: NonEmptyStr


# Filled by code, never by the LLM
class RoutingMeta(BaseModel):
    model_id: str
    attempts: int
    input_tokens: int
    output_tokens: int
    error: str | None


# The public decision consumed by the dispatching system
class RoutingDecision(BaseModel):
    status: Literal["routed", "needs_clarification", "fallback"]
    architecture: Architecture | None
    steps: list[RoutingStep]
    aggregation: Aggregation | None
    clarification: str | None
    reasoning: str
    meta: RoutingMeta


# Check cross-field rules; return a copy with agent names canonicalized plus the errors
def check_semantics(
    output: LLMRoutingOutput, catalog: Sequence[AgentSpec]
) -> tuple[LLMRoutingOutput, list[str]]:
    canonical = {spec.name.casefold(): spec.name for spec in catalog}
    valid_names = ", ".join(spec.name for spec in catalog)
    errors: list[str] = []

    # Map each agent name to its catalog spelling, or record an error
    def resolve(name: str, path: str) -> str:
        match = canonical.get(name.strip().casefold())
        if match is None:
            errors.append(f"{path}: {name!r} is not in the catalog; use one of: {valid_names}")
            return name
        return match

    steps = [
        step.model_copy(update={"agent": resolve(step.agent, f"steps[{i}].agent")})
        for i, step in enumerate(output.steps)
    ]

    # Keep only the params that fit the agent's model; a dropped one is logged, never an error
    specs = {spec.name: spec for spec in catalog}
    for i, step in enumerate(steps):
        spec = specs.get(step.agent)
        if spec is None:
            continue
        path = f"steps[{i}].params"
        if spec.functions:
            calls, dropped = clean_calls(spec.functions, step.params.get("calls"), f"{path}.calls")
            kept: dict[str, Any] = {"calls": calls}
        else:
            kept, dropped = clean_params(spec.params, step.params, path, step.agent)
        if dropped:
            logger.info("routing params dropped: %s", "; ".join(dropped))
        steps[i] = step.model_copy(update={"params": kept})
    aggregation = output.aggregation
    if aggregation is not None and aggregation.agent is not None:
        aggregation = aggregation.model_copy(
            update={"agent": resolve(aggregation.agent, "aggregation.agent")}
        )

    # Step ids must be unique
    ids = [step.id for step in steps]
    duplicates = sorted({step_id for step_id in ids if ids.count(step_id) > 1})
    if duplicates:
        errors.append(f"steps: duplicate step id(s) {duplicates}; each id must be unique")

    # Status-specific shape
    if output.status == "routed":
        if output.architecture is None:
            errors.append(
                "architecture: must be router, sequential or parallel when status is routed"
            )
        elif output.architecture == "router" and len(steps) != 1:
            errors.append(f"steps: router needs exactly 1 step, got {len(steps)}")
        elif output.architecture in ("sequential", "parallel") and len(steps) < 2:
            errors.append(f"steps: {output.architecture} needs at least 2 steps, got {len(steps)}")

        if output.architecture == "parallel" and aggregation is None:
            errors.append("aggregation: required when architecture is parallel")
        elif output.architecture in ("router", "sequential") and aggregation is not None:
            errors.append(f"aggregation: must be null when architecture is {output.architecture}")

        if output.clarification is not None:
            errors.append("clarification: must be null when status is routed")
    else:
        if output.clarification is None:
            errors.append("clarification: required when status is needs_clarification")
        if output.architecture is not None:
            errors.append("architecture: must be null when status is needs_clarification")
        if aggregation is not None:
            errors.append("aggregation: must be null when status is needs_clarification")
        if steps:
            errors.append("steps: must be empty when status is needs_clarification")

    # Strategy decides whether an aggregating agent is set
    if aggregation is not None:
        if aggregation.strategy == "synthesize" and aggregation.agent is None:
            errors.append("aggregation.agent: required when strategy is synthesize")
        elif aggregation.strategy == "concat" and aggregation.agent is not None:
            errors.append("aggregation.agent: must be null when strategy is concat")

    normalized = output.model_copy(update={"steps": steps, "aggregation": aggregation})
    return normalized, errors


# The params that validate one by one against the model, as JSON by alias, plus a note per
# dropped key; path and agent only name the key in the note
def clean_params(
    model: type[BaseModel], raw: Mapping[str, Any], path: str, agent: str
) -> tuple[dict[str, Any], list[str]]:
    names = {(field.alias or name): name for name, field in model.model_fields.items()}
    names.update({name: name for name in model.model_fields})
    kept: dict[str, Any] = {}
    dropped: list[str] = []
    for key, value in raw.items():
        name = names.get(key)
        if name is None:
            dropped.append(f"{path}.{key}: not a param of {agent}")
            continue
        try:
            one = model.model_validate({key: value})
        except ValidationError as e:
            dropped.append(f"{path}.{key}: {e.errors()[0]['msg']}")
            continue
        kept.update(one.model_dump(mode="json", by_alias=True, include={name}))
    return kept, dropped


# The calls of known functions with the params that fit, plus a note per dropped part; a call that
# should carry params but has none left is dropped
def clean_calls(
    functions: Sequence[FunctionSpec], raw: Any, path: str
) -> tuple[list[dict[str, Any]], list[str]]:
    if not isinstance(raw, list):
        return [], ([] if raw is None else [f"{path}: not a list"])
    models = {spec.name: spec.params for spec in functions}
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    for i, call in enumerate(raw):
        name = call.get("name") if isinstance(call, dict) else None
        if not isinstance(name, str) or name not in models:
            dropped.append(f"{path}[{i}]: not a known function")
            continue
        given = call.get("params")
        params, bad = clean_params(
            models[name], given if isinstance(given, dict) else {}, f"{path}[{i}]", name
        )
        dropped += bad
        params = {key: value for key, value in params.items() if value not in (None, [])}
        if models[name].model_fields and not params:
            dropped.append(f"{path}[{i}]: {name} has no usable params")
            continue
        kept.append({"name": name, "params": params})
    return kept, dropped


# The functions of an agent for the prompt, two lines each
def describe_functions(functions: Sequence[FunctionSpec]) -> str:
    return "\n".join(
        f"    - {spec.name}: {spec.description}\n      params: {describe_params(spec.params)}"
        for spec in functions
    )


# The params of a model as one line for the prompt: "name (kind): description; ..."
def describe_params(model: type[BaseModel]) -> str:
    parts = []
    for name, field in model.model_fields.items():
        about = f": {field.description}" if field.description else ""
        parts.append(f"{field.alias or name} ({_kind(field.annotation)}){about}")
    return "; ".join(parts) or "none"


# Extract, validate and semantically check one LLM answer; stop at the first failing layer
def parse_output(
    text: str | None, catalog: Sequence[AgentSpec]
) -> tuple[LLMRoutingOutput | None, list[str]]:
    # Layers 1 and 2: the first JSON object, then per-field format
    output, errors = parse_json_as(text, LLMRoutingOutput)
    if output is None:
        return None, errors

    # Layer 3: cross-field logic and agent names
    normalized, errors = check_semantics(output, catalog)
    if errors:
        return None, errors
    return normalized, []


# The kind of a params field for the prompt: text, date, number, "one of ..." or "list of ..."
def _kind(annotation: Any) -> str:
    origin = get_origin(annotation)
    if origin is Annotated:
        return _kind(get_args(annotation)[0])
    if origin in (Union, UnionType):
        return _kind(next(arg for arg in get_args(annotation) if arg is not NoneType))
    if origin is Literal:
        return f"one of {', '.join(str(arg) for arg in get_args(annotation))}"
    if origin is tuple:
        return f"list of {_kind(get_args(annotation)[0]).removeprefix('one of ')}"
    return KINDS.get(annotation, "text")
