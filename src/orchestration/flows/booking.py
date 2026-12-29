"""A hotel or ticket search needs dates: search when they are known, else save a card asking for them.

The card is a ``booking_search`` message with status ``need_dates``; the visitor's chosen dates come
back through ``POST /chat`` with the card's id and skip the orchestrator. Results go out as one
``metadata`` event and are saved in the message's metadata, so they come back on reload."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agents.booking_agent import BookingAgent
from db.repositories import conversations, messages, research
from db.repositories.research import SourceInput, SourceRow
from domain.booking import (
    BookingDates,
    BookingKind,
    dates_errors,
    dates_from,
    flight_cards_out,
    flight_links,
    hotel_cards_out,
    hotel_links,
)
from domain.trip_request import VIETNAMESE_LETTER, PlaceText, today_in_vietnam
from models.model_router import CallContext
from orchestration.events import ChatEvent, metadata_event, progress_event, token_events
from orchestration.prompt_text import build_prompt, localized, sources_text
from orchestration.state_manager import ChatContext
from orchestration.web_search import search_web
from utils.text import fold_place

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from orchestration.orchestrator import ChatDeps
    from orchestration.state_manager import ChatTurn

logger = logging.getLogger(__name__)

# The card's question, as (English, Vietnamese)
ASK_DATES: dict[BookingKind, tuple[str, str]] = {
    "hotel": ("Which dates do you want to stay?", "Bạn định nhận phòng và trả phòng ngày nào?"),
    "flight": ("When do you want to go and come back?", "Bạn định đi và về ngày nào?"),
}
# The reply to a search without results, or one that could not run, as (English, Vietnamese)
NO_RESULTS = (
    "I found no options for these dates.",
    "Không tìm được lựa chọn nào cho ngày này.",
)
SEARCH_FAILED = (
    "I could not search just now, so I do not know whether anything is still available.",
    "Mình chưa tra được lúc này, chưa rõ còn chỗ hay không.",
)
# What follows it: the links to look at, or the question for the place the links need
SEE_LINKS = (
    "You can check directly at the links below.",
    "Bạn xem trực tiếp ở các link dưới.",
)
SEE_LINKS_OR_RETRY = (
    "Check the links below or try again later.",
    "Bạn xem ở các link dưới hoặc thử lại sau.",
)
ASK_PLACE: dict[BookingKind, tuple[str, str]] = {
    "hotel": ("Which city or area do you want to stay in?", "Bạn muốn ở thành phố hay khu nào?"),
    "flight": ("Where do you want to go?", "Bạn muốn đi đến đâu?"),
}
# The search task and the research kind of each search
SEARCH_TASK: dict[BookingKind, Any] = {"hotel": "accommodation", "flight": "transport"}


# What the orchestrator read off the chat for a hotel search
class HotelParams(BaseModel):
    model_config = ConfigDict(frozen=True)

    place: PlaceText | None = Field(default=None, description="the city, area or hotel to stay in")
    check_in: date | None = None
    check_out: date | None = None


# What the orchestrator read off the chat for a ticket search
class FlightParams(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    origin: PlaceText | None = Field(default=None, description="where the trip starts")
    destination: PlaceText | None = Field(default=None, description="where the trip goes")
    depart: date | None = None
    return_: date | None = Field(default=None, alias="return")
    trip_type: Literal["round_trip", "one_way"] | None = Field(
        default=None,
        description="one_way only when the user asks for a one-way ticket (một chiều); "
        "round_trip when they ask for a return (khứ hồi)",
    )


# Search when the params, the open trip or the draft give dates that still keep the rules; else
# save a need_dates card and send it in one metadata event. Dates from the params go in the draft
# when it has none. A ticket is a round trip unless the params say one way: one way drops any
# return date, and a round trip without one opens the card with its depart date. A ticket search
# always has an origin: the params', else the open trip's, the draft's, the visitor's current city
# (or Hà Nội). The params' origin goes in the draft only when the message names it and it differs
# from the known one, so an echo of the draft is not learned. The card keeps what it can prefill
def run(
    data: ChatContext,
    turn: ChatTurn,
    deps: ChatDeps,
    call_ctx: CallContext,
    kind: BookingKind,
    query: str,
    params: HotelParams | FlightParams,
) -> Iterator[ChatEvent]:
    with deps.pool.connection() as conn:
        draft = conversations.get_conversation(conn, turn.conversation_id).request_draft or {}
    today = today_in_vietnam(deps.now())
    said: list[date] = []
    one_way = isinstance(params, FlightParams) and params.trip_type == "one_way"
    if isinstance(params, HotelParams):
        if params.check_in and params.check_out:
            said = [params.check_in, params.check_out]
        named, place = "", params.place
    else:
        if params.depart:
            back = [params.return_] if params.return_ and not one_way else []
            said = [params.depart, *back]
        named, place = (params.origin or "").strip(), params.destination
    dates = dates_from(kind, draft, data.request, said)
    if dates is not None and one_way:
        dates = dates.model_copy(update={"return_": None})
    if dates is None or dates_errors(kind, dates, today):
        dates = None
    known = _known_origin(data, turn, draft)
    learned = _learned_dates(kind, dates, draft) if dates is not None and said else {}
    if (
        named
        and fold_place(named) != fold_place(known)
        and fold_place(named) in fold_place(turn.message.content)
    ):
        learned["origin"] = named
    if learned:
        with deps.pool.connection() as conn:
            conversations.save_draft(conn, turn.conversation_id, {**draft, **learned})
    destination = place or _known_place(data, draft) or None
    if kind == "hotel":
        prefill: dict[str, Any] = {"destination": destination}
    else:
        trip_type = "one_way" if one_way else "round_trip"
        prefill = {"origin": named or known, "destination": destination, "trip_type": trip_type}
        if dates is not None and dates.depart and dates.return_ is None and not one_way:
            prefill["dates"] = {"depart": dates.depart.isoformat(), "return": None}
            dates = None
    if dates is None:
        yield from _ask_dates(turn, deps, kind, query, prefill)
        return
    yield from _search(data, turn, deps, call_ctx, kind, query, dates, named or known, place, draft)


# The visitor chose dates on a card (checked and closed by prepare_message): keep the dates (and
# origin) in the draft when it has none, then run the search the card was waiting for. Origin and
# destination are the sent ones, else the card's prefill; when either differs from the prefill the
# card's query names the wrong places, so code writes a new one
def run_follow_up(
    data: ChatContext, turn: ChatTurn, deps: ChatDeps, call_ctx: CallContext
) -> Iterator[ChatEvent]:
    follow_up = turn.follow_up
    assert follow_up is not None and follow_up.dates is not None
    dates = follow_up.dates
    with deps.pool.connection() as conn:
        card = messages.get_message(conn, follow_up.message_id)
        meta = card.metadata or {}
        draft = conversations.get_conversation(conn, turn.conversation_id).request_draft or {}
        kind: BookingKind = meta["kind"]
        learned = _learned_dates(kind, dates, draft)
        if follow_up.origin and not draft.get("origin"):
            learned["origin"] = follow_up.origin
        if learned:
            conversations.save_draft(conn, turn.conversation_id, {**draft, **learned})
    prefill = meta.get("prefill") or {}
    origin = follow_up.origin or prefill.get("origin") or _known_origin(data, turn, draft)
    place = follow_up.destination or prefill.get("destination")
    moved = any(
        sent and prefill.get(key) and fold_place(sent) != fold_place(prefill[key])
        for key, sent in (("origin", follow_up.origin), ("destination", follow_up.destination))
    )
    vietnamese = bool(VIETNAMESE_LETTER.search(card.content))
    query = rebuilt_query(kind, origin, place, vietnamese) if moved else meta["query"]
    yield from _search(data, turn, deps, call_ctx, kind, query, dates, origin, place, draft)


# A search query from the card's places, for when the visitor changed them on the card
def rebuilt_query(kind: BookingKind, origin: str, place: str | None, vietnamese: bool) -> str:
    where = place or ""
    if kind == "hotel":
        return f"khách sạn {where} giá" if vietnamese else f"hotels in {where} price"
    return (
        f"vé máy bay {origin} {where} giá" if vietnamese else f"flights {origin} to {where} price"
    )


# Search the booking or ticket sites with the month, ask the model once with the dates, stream the
# reply, then send the cards and the links to booking sites for these dates (each hotel card has
# its own); the message is saved when the stream ends, fails or is closed, with the cards and links
# only when the reply was sent whole. Without hits code writes the reply and the model is not
# asked: it says whether nothing was found or the search failed. place is the orchestrator's place to stay or destination;
# the links take it first, then the model's, then the open trip's or the draft's
def _search(
    data: ChatContext,
    turn: ChatTurn,
    deps: ChatDeps,
    call_ctx: CallContext,
    kind: BookingKind,
    query: str,
    dates: BookingDates,
    origin: str,
    place: str | None,
    draft: Mapping[str, Any],
) -> Iterator[ChatEvent]:
    if kind == "hotel":
        assert dates.check_in is not None and dates.check_out is not None
        month = dates.check_in
        when = f"check-in {dates.check_in.isoformat()}, check-out {dates.check_out.isoformat()}"
        when += f", place {place}" if place else ""
        shown = dates.model_dump(mode="json", include={"check_in", "check_out"})
    else:
        assert dates.depart is not None
        month = dates.depart
        back = f", return {dates.return_.isoformat()}" if dates.return_ else ""
        when = f"depart {dates.depart.isoformat()}{back}, known origin {origin}"
        when += f", destination {place}" if place else ""
        shown = dates.model_dump(mode="json", include={"depart", "return_"}, by_alias=True)

    task = SEARCH_TASK[kind]
    country = data.request.destination.country_code if data.request else None
    searched = f"{query} {month:%m/%Y}"
    yield progress_event("searching_hotels" if kind == "hotel" else "searching_flights", searched)
    hits, status = search_web(deps, searched, task, country)
    saved: list[SourceRow] = []
    if hits:
        with deps.pool.connection() as conn:
            saved = research.save_sources(
                conn,
                trip_id=turn.trip_id,
                conversation_id=None if turn.trip_id else turn.conversation_id,
                kind=task,
                items=[SourceInput(h.title, h.url, h.content) for h in hits],
            )

    content = build_prompt(
        data, f"{turn.message.content}\n({when})", search_results=sources_text(saved)
    )
    urls = {s.id: s.url for s in saved if s.url}
    # The open trip's or the draft's place and travellers fill the links when the model names none
    known_place = _known_place(data, draft)
    adults = (
        data.request.travelers
        if data.request
        else int(draft.get("travelers") or (2 if kind == "hotel" else 1))
    )
    links: list[dict[str, str]] = []
    cards: list[dict[str, Any]] = []
    written = 0
    if not hits:
        where = place or known_place
        if where and kind == "hotel":
            links = hotel_links(where, dates, adults)
        elif where:
            links = flight_links(origin, where, dates, adults)
        said, see = (
            (NO_RESULTS, SEE_LINKS) if status == "empty" else (SEARCH_FAILED, SEE_LINKS_OR_RETRY)
        )
        after = see if where else ASK_PLACE[kind]
        reply = " ".join(localized(turn.message.content, texts) for texts in (said, after))
    elif kind == "hotel":
        yield progress_event("writing_options")
        hotel = BookingAgent(deps.router).hotels(content, call_ctx)
        reply, written = hotel.reply, len(hotel.cards)
        stay = place or hotel.place.strip() or known_place
        cards = [
            {
                **card,
                "links": hotel_links(", ".join(filter(None, (card["name"], stay))), dates, adults),
            }
            for card in hotel_cards_out(hotel.cards, urls)
        ]
        if stay:
            links = hotel_links(stay, dates, adults)
    else:
        yield progress_event("writing_options")
        flight = BookingAgent(deps.router).flights(content, call_ctx)
        reply, written = flight.reply, len(flight.cards)
        cards = flight_cards_out(flight.cards, urls)
        destination = place or (flight.destination or "").strip() or known_place
        if destination:
            links = flight_links(origin, destination, dates, adults)
    logger.info(
        "%s options: %d results, model wrote %d cards, %d kept",
        kind,
        len(hits),
        written,
        len(cards),
    )

    metadata: dict[str, Any] = {
        "kind": kind,
        "status": "results",
        "search": status,
        "query": query,
        "dates": shown,
        "cards": [],
        "links": [],
    }
    spoken: list[str] = []
    try:
        for event in token_events(reply):
            spoken.append(event.data["text"])
            yield event
        metadata["cards"] = cards
        metadata["links"] = links
        yield metadata_event(None, metadata)
    finally:
        if spoken:
            with deps.pool.connection() as conn:
                messages.add_message(
                    conn,
                    turn.conversation_id,
                    "assistant",
                    "".join(spoken),
                    "booking_search",
                    metadata,
                )


# The origin of a ticket search when the visitor names none: the open trip's, the draft's, else
# the visitor's current city; the last one is never written to the draft
def _known_origin(data: ChatContext, turn: ChatTurn, draft: Mapping[str, Any]) -> str:
    if data.request is not None:
        return data.request.origin
    return str(draft.get("origin") or turn.default_origin)


# The open trip's destination name, else the draft's; "" when neither has one
def _known_place(data: ChatContext, draft: Mapping[str, Any]) -> str:
    if data.request is not None:
        return data.request.destination.name
    return str((draft.get("destination") or {}).get("name") or "")


# The dates to keep in the draft: none when it already has a start date
def _learned_dates(
    kind: BookingKind, dates: BookingDates, draft: Mapping[str, Any]
) -> dict[str, Any]:
    start, end = (
        (dates.check_in, dates.check_out) if kind == "hotel" else (dates.depart, dates.return_)
    )
    if draft.get("start_date") or start is None:
        return {}
    learned = {"start_date": start.isoformat()}
    if end is not None:
        learned["end_date"] = end.isoformat()
    return learned


# Save the card asking for dates with what it can prefill, then send its question and the card
def _ask_dates(
    turn: ChatTurn, deps: ChatDeps, kind: BookingKind, query: str, prefill: Mapping[str, Any]
) -> Iterator[ChatEvent]:
    metadata = {"kind": kind, "status": "need_dates", "query": query, "prefill": dict(prefill)}
    text = localized(turn.message.content, ASK_DATES[kind])
    with deps.pool.connection() as conn:
        card = messages.add_message(
            conn, turn.conversation_id, "assistant", text, "booking_search", metadata
        )
    logger.info("booking search %s: no dates yet, card %s", kind, card.id)
    yield from token_events(text)
    yield metadata_event(card.id, metadata)
