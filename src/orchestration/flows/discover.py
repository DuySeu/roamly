"""Help a visitor who does not know where to go: a questionnaire card, then destination suggestions.

The orchestrator picks ``discover`` once; the card's answers come back through PATCH, and the visitor asks
for suggestions with ``POST /chat`` and the card's id, which skips the orchestrator."""

from __future__ import annotations

import calendar
import logging
from collections.abc import Iterator, Mapping
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from agents.destination_suggest_agent import DestinationSuggestAgent
from core.exceptions import Conflict
from db.repositories import conversations, messages, ontology, research
from db.repositories.research import SourceInput
from domain.destination_ranking import needs_of, rank_places
from domain.discovery import (
    RequestDraft,
    draft_month,
    drop_past_dates,
    first_missing_step,
    merge_draft,
    questionnaire_metadata,
)
from domain.trip_graph import destination_key
from domain.trip_request import (
    VIETNAMESE_LETTER,
    BudgetScope,
    Language,
    PlaceText,
    TravelStyle,
    today_in_vietnam,
)
from models.model_router import CallContext
from orchestration.events import ChatEvent, metadata_event, progress_event, token_events
from orchestration.flows.advice import cited_sources
from orchestration.prompt_text import conversation_text, localized, real_trips_text, sources_text
from orchestration.state_manager import HISTORY_MESSAGES
from orchestration.web_search import NOT_SEARCHED, SearchStatus, combined_status, search_web
from research.queries import STYLES_VI
from service.tavily.search import SearchHit

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from orchestration.orchestrator import ChatDeps
    from orchestration.state_manager import ChatTurn

logger = logging.getLogger(__name__)

MAX_QUERIES = 3
MAX_CARD_SOURCES = 3


# What the orchestrator read off the chat for a discover turn
class DiscoverParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    origin: PlaceText | None = Field(default=None, description="where the trip starts")
    start_date: date | None = None
    end_date: date | None = None
    month: str | None = Field(default=None, description="English month name")
    length_days: int | None = Field(default=None, ge=1, le=30)
    travelers: int | None = Field(default=None, ge=1, le=50)
    travel_styles: tuple[TravelStyle, ...] = ()
    budget_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2, description="in VND"
    )
    budget_scope: BudgetScope | None = None


# Web search queries from the draft, in Vietnamese or English
def discovery_queries(draft: RequestDraft, language: Language) -> tuple[str, ...]:
    month = draft_month(draft)
    if language == "vi":
        style = ", ".join(STYLES_VI[s] for s in draft.travel_styles)
        when = f"tháng {month}" if month else ""
        origin = f"từ {draft.origin}" if draft.origin else ""
        days = f"{draft.length_days} ngày" if draft.length_days else ""
        raw = (
            f"địa điểm du lịch {style} đẹp {when} {origin}",
            f"du lịch {days} {style} giá rẻ {when} {origin}",
            f"nên đi đâu {when} {origin} {style}",
        )
    else:
        style = " and ".join(draft.travel_styles)
        when = f"in {calendar.month_name[month]}" if month else ""
        origin = f"from {draft.origin}" if draft.origin else ""
        days = f"{draft.length_days}-day" if draft.length_days else ""
        raw = (
            f"best {style} travel destinations {when} {origin}",
            f"affordable {days} {style} trip ideas {when} {origin}",
            f"where to go {when} {origin} {style} holiday",
        )
    return tuple(dict.fromkeys(" ".join(q.split()) for q in raw))


# The orchestrator picked discover: lay the params it read over the draft, then suggest when the
# draft answers every question or a card is already open (the visitor typed instead of pressing
# it); else save a questionnaire card that starts at the first unanswered question
def run(
    turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext, params: DiscoverParams
) -> Iterator[ChatEvent]:
    with deps.pool.connection() as conn:
        known = conversations.get_conversation(conn, turn.conversation_id).request_draft or {}
    learned = drop_past_dates(
        RequestDraft.model_validate(params.model_dump()), today_in_vietnam(deps.now())
    )
    draft = merge_draft(known, learned)

    with deps.pool.connection() as conn:
        conversations.save_draft(conn, turn.conversation_id, draft)
        card = messages.find_open_questionnaire(conn, turn.conversation_id)
        if card is not None:
            _close(conn, card.id, card.metadata or {})
        elif first_missing_step(draft) is not None:
            metadata = questionnaire_metadata(draft)
            card = messages.add_message(
                conn, turn.conversation_id, "assistant", "", "discover", metadata
            )
            logger.info("discover: questionnaire card %s at step %d", card.id, metadata["step"])
            yield metadata_event(card.id, metadata)
            return
    yield from _suggest(turn, deps, call_ctx, draft)


# The visitor pressed suggest on the card (prepare_message closed it): suggest from the draft as it is
def run_follow_up(turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext) -> Iterator[ChatEvent]:
    with deps.pool.connection() as conn:
        draft = conversations.get_conversation(conn, turn.conversation_id).request_draft or {}
    yield from _suggest(turn, deps, call_ctx, draft)


# Mark an open questionnaire card done; Conflict when another request closed it first
def _close(conn: Any, card_id: Any, metadata: Mapping[str, Any]) -> None:
    done = {**metadata, "status": "done"}
    if messages.update_open_metadata(conn, card_id, {"status": "open"}, done) is None:
        raise Conflict(f"questionnaire {card_id} is already closed")


# Search with queries made from the draft, pick the stored real trips that suit it, ask the model
# once for the reply and the cards, stream the reply, then send the cards; the message is saved when the stream ends, fails or is closed
def _suggest(
    turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext, known: Mapping[str, Any]
) -> Iterator[ChatEvent]:
    message = turn.message.content
    with deps.pool.connection() as conn:
        recent = messages.recent_messages(conn, turn.conversation_id, HISTORY_MESSAGES + 1)
    history = tuple(m for m in recent if m.id != turn.message.id)[-HISTORY_MESSAGES:]

    # The search and the model see the visitor's current city when the draft names no origin;
    # the saved draft does not
    seen = known if known.get("origin") else {**known, "origin": turn.default_origin}
    draft_now = RequestDraft.model_validate(seen)
    language: Language = draft_now.language or ("vi" if VIETNAMESE_LETTER.search(message) else "en")
    queries = discovery_queries(draft_now, language)[:MAX_QUERIES]
    yield progress_event("searching_web", " · ".join(queries))
    hits, status = _search(deps, queries)
    with deps.pool.connection() as conn:
        saved = research.save_sources(
            conn,
            conversation_id=turn.conversation_id,
            kind="chat",
            items=[SourceInput(h.title, h.url, h.content) for h in hits],
        )
        places = rank_places(ontology.destination_facts(conn), needs_of(draft_now))
    yield progress_event("suggesting_destinations")
    result = DestinationSuggestAgent(deps.router).run(
        seen,
        today_in_vietnam(deps.now()),
        conversation_text(history),
        sources_text(saved),
        frozenset(s.id for s in saved),
        message,
        call_ctx,
        real_trips_text(places),
    )
    # Only a place the model was shown this turn: the card's text then rests on the same numbers
    shown = {destination_key(p.facts.country, p.facts.name): asdict(p.real_trips) for p in places}
    metadata: dict[str, Any] = {
        "kind": "suggestions",
        "search": status,
        "cards": [],
        "rankings": [],
    }
    reply = result.reply
    if status in ("failed", "quota"):
        reply += f"\n\n{localized(turn.message.content, NOT_SEARCHED)}"
    spoken: list[str] = []
    try:
        for event in token_events(reply):
            spoken.append(event.data["text"])
            yield event
        # Each card carries its pages' links, so a saved message still opens them
        for card in result.cards:
            cited = cited_sources([s for s in saved if s.id in card.source_ids])
            shown_card = {
                **card.model_dump(mode="json"),
                "sources": [source for source, _ in cited][:MAX_CARD_SOURCES],
            }
            if real_trips := shown.get(destination_key(card.country_code, card.name)):
                shown_card["real_trips"] = real_trips
            metadata["cards"].append(shown_card)
        metadata["rankings"] = [r.model_dump(mode="json") for r in result.rankings]
        yield metadata_event(None, metadata)
    finally:
        if spoken:
            with deps.pool.connection() as conn:
                messages.add_message(
                    conn, turn.conversation_id, "assistant", "".join(spoken), "discover", metadata
                )


# Search each query and say how it went; a failed search is skipped, a repeated url is kept once
def _search(deps: ChatDeps, queries: tuple[str, ...]) -> tuple[list[SearchHit], SearchStatus]:
    hits: dict[str, SearchHit] = {}
    statuses: list[SearchStatus] = []
    for query in queries:
        found, status = search_web(deps, query, "discovery")
        statuses.append(status)
        for hit in found:
            hits.setdefault(hit.url, hit)
    return list(hits.values()), combined_status(statuses)
