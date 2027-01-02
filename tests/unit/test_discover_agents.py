from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from agents.destination_suggest_agent import DestinationSuggestAgent
from core.constants import ModelId
from domain.discovery import (
    MAX_CARDS,
    SuggestionsReply,
)
from models.model_router import CallContext, ModelRouter
from tests.fakes import FakeProvider, FakeSink

MODEL = ModelId.LING_3_2_FLASH
TODAY = date(2026, 11, 17)
DRAFT = {"origin": "Hanoi", "travelers": 2}
CONVERSATION = "<conversation>\nuser: hi\nassistant: hello\n</conversation>"
SOURCES = '<source id="1" kind="chat" title="Krabi" url="https://example.com/krabi">Dry.</source>'
CTX = CallContext()


# A router whose only model answers from the provider; the sink records every call
def make_router(provider: FakeProvider) -> tuple[ModelRouter, FakeSink]:
    sink = FakeSink()
    router = ModelRouter(
        llm=provider,
        models={"suggest_destinations": [MODEL], "repair": [MODEL]},
        sink=sink,
        reset_hour_utc=0,
        now=lambda: datetime(2026, 11, 17, 15, 0, tzinfo=UTC),
    )
    return router, sink


def card(name: str, country: str, source_ids: Sequence[int] = ()) -> dict[str, Any]:
    return {
        "name": name,
        "country_code": country,
        "fit": {"level": "good", "label": "Great for a beach break"},
        "scenery": "Limestone cliffs over the sea",
        "downside": "Crowded at New Year",
        "fit_if": "you want quiet beaches",
        "length_days": 4,
        "est_cost_per_person_vnd": "9000000",
        "source_ids": list(source_ids),
    }


def suggest_answer(*cards: dict[str, Any], rankings: Sequence[dict[str, Any]] = ()) -> str:
    return json.dumps({"reply": "Try these.", "cards": list(cards), "rankings": list(rankings)})


def suggest(provider: FakeProvider, known: frozenset[int] = frozenset({1})) -> SuggestionsReply:
    router, _ = make_router(provider)
    return DestinationSuggestAgent(router).run(
        DRAFT, TODAY, CONVERSATION, SOURCES, known, "where to go?", CTX
    )


def user_content(provider: FakeProvider, call: int = 0) -> str:
    return provider.calls[call][0][0]["content"]


def test_suggest_agent_makes_one_suggest_call_and_returns_the_cards():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH", [1]))])
    router, sink = make_router(provider)
    result = DestinationSuggestAgent(router).run(
        DRAFT, TODAY, CONVERSATION, SOURCES, frozenset({1}), "where to go?", CTX
    )
    assert [(c.name, c.source_ids) for c in result.cards] == [("Krabi", (1,))]
    assert len(provider.calls) == 1
    assert [r.purpose for r in sink.logs] == ["suggest_destinations"]


def test_suggest_prompt_holds_the_sources_block_and_the_draft_json():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH"))])
    suggest(provider)
    content = user_content(provider)
    assert f"<sources>\n{SOURCES}\n</sources>" in content
    assert f"<draft>\n{json.dumps(DRAFT)}\n</draft>" in content
    assert CONVERSATION in content
    assert content.index("<draft>") < content.index("<sources>") < content.index("<conversation>")
    assert content.endswith("<request>\nwhere to go?\n</request>")


def test_suggest_prompt_says_none_when_there_are_no_sources():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH"))])
    router, _ = make_router(provider)
    DestinationSuggestAgent(router).run(DRAFT, TODAY, "", "", frozenset(), "where to go?", CTX)
    content = user_content(provider)
    assert "<sources>\nnone\n</sources>" in content
    assert "<conversation>" not in content


def test_suggest_prompt_holds_the_real_trips_after_the_sources():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH"))])
    router, _ = make_router(provider)
    DestinationSuggestAgent(router).run(
        DRAFT, TODAY, "", SOURCES, frozenset(), "where to go?", CTX, "Huế (VN)"
    )
    content = user_content(provider)
    assert f"{SOURCES}\n</sources>\n\n<real_trips>\nHuế (VN)\n</real_trips>" in content


def test_suggest_agent_drops_a_card_with_an_unsupported_country():
    provider = FakeProvider([suggest_answer(card("Atlantis", "ZZ"), card("Krabi", "TH"))])
    result = suggest(provider)
    assert [c.name for c in result.cards] == ["Krabi"]
    assert len(provider.calls) == 1


def test_suggest_agent_strips_source_ids_the_research_does_not_hold():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH", [1, 99]))])
    assert suggest(provider).cards[0].source_ids == (1,)


def test_suggest_agent_cuts_the_cards_to_the_maximum():
    cards = [card(f"Place {n}", "TH") for n in range(MAX_CARDS + 2)]
    provider = FakeProvider([suggest_answer(*cards)])
    assert len(suggest(provider).cards) == MAX_CARDS


def test_suggest_rankings_name_only_places_among_the_cards():
    rankings = [
        {"criterion": "Beach", "places": ["Atlantis", "Krabi", "Krabi", "Sapa"]},
        {"criterion": "Myths", "places": ["Atlantis"]},
    ]
    cards = [card("Atlantis", "ZZ"), card("Krabi", "TH"), card("Sapa", "VN")]
    result = suggest(FakeProvider([suggest_answer(*cards, rankings=rankings)]))
    assert [(r.criterion, r.places) for r in result.rankings] == [("Beach", ("Krabi", "Sapa"))]


def test_suggest_has_no_rankings_for_a_single_card():
    rankings = [{"criterion": "Beach", "places": ["Krabi"]}]
    provider = FakeProvider([suggest_answer(card("Krabi", "TH"), rankings=rankings)])
    assert suggest(provider).rankings == ()


def test_suggest_repairs_a_card_without_a_downside():
    provider = FakeProvider(
        [
            suggest_answer({**card("Krabi", "TH"), "downside": ""}),
            suggest_answer(card("Krabi", "TH")),
        ]
    )
    assert suggest(provider).cards[0].downside == "Crowded at New Year"
    assert len(provider.calls) == 2


# The questionnaire already asked for the needs, so the model is not asked to work them out
def test_suggest_prompt_does_not_ask_for_the_draft_back():
    provider = FakeProvider([suggest_answer(card("Krabi", "TH"))])
    suggest(provider)
    system = provider.calls[0][1]
    assert "request_draft" not in system and "{schema}" not in system
    assert '"downside"' in system and '"rankings"' in system


def test_suggest_agent_repairs_once_when_no_usable_card_is_left():
    provider = FakeProvider(
        [suggest_answer(card("Atlantis", "ZZ")), suggest_answer(card("Krabi", "TH"))]
    )
    router, sink = make_router(provider)
    result = DestinationSuggestAgent(router).run(
        DRAFT, TODAY, CONVERSATION, SOURCES, frozenset({1}), "where to go?", CTX
    )
    assert [c.name for c in result.cards] == ["Krabi"]
    assert len(provider.calls) == 2
    assert [r.purpose for r in sink.logs] == ["suggest_destinations", "repair"]
    assert "country_code" in provider.calls[1][0][2]["content"]
