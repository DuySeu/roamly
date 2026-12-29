"""The advice flow: search the web, keep the hits as sources, answer from them citing each as [n]."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, TypedDict

from agents.advice_agent import AdviceAgent
from db.repositories import research
from db.repositories.research import SourceInput, SourceRow
from models.model_router import CallContext
from orchestration.events import ChatEvent, progress_event, token_events
from orchestration.prompt_text import build_prompt, data_text, localized
from orchestration.state_manager import ChatContext, Reply
from orchestration.web_search import NOT_SEARCHED, SearchStatus, search_web
from service.tavily.search import SearchHit

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports this module
    from collections.abc import Iterator

    from orchestration.orchestrator import ChatDeps
    from orchestration.state_manager import ChatTurn

# What the prompt gets for the results of a search that did not run
UNAVAILABLE = "unavailable"


# One source of a web answer as messages.metadata.sources keeps it; n is the [n] the answer cites
class CitedSource(TypedDict):
    n: int
    title: str | None
    url: str


# Search the web once (twice when the first search finds nothing), favouring the open trip's
# country, keep the hits, answer from them citing each as [n]; the numbered sources go in the
# reply's metadata. When the search failed the answer still comes, with a line saying so under it
def run(
    data: ChatContext,
    turn: ChatTurn,
    deps: ChatDeps,
    call_ctx: CallContext,
    query: str,
    reply: Reply,
) -> Iterator[ChatEvent]:
    yield progress_event("searching_web", query)
    hits: list[SearchHit] = []
    status: SearchStatus = "empty"
    country = data.request.destination.country_code if data.request else None
    for text in (query, f"{query} travel guide"):
        hits, status = search_web(deps, text, "chat", country)
        if status != "empty":
            break
    is_searched = status in ("ok", "empty")

    # Keep the hits as sources of the trip, or of the conversation when no trip is open
    saved: list[SourceRow] = []
    if hits:
        with deps.pool.connection() as conn:
            saved = research.save_sources(
                conn,
                trip_id=turn.trip_id,
                conversation_id=None if turn.trip_id else turn.conversation_id,
                kind="chat",
                items=[SourceInput(h.title, h.url, h.content) for h in hits],
            )

    cited = cited_sources(saved)
    reply.metadata = {"searched": True, "search": status, "sources": [c for c, _ in cited]}
    results = numbered_results_text(cited) if is_searched else UNAVAILABLE
    content = build_prompt(data, turn.message.content, search_results=results)
    yield progress_event("writing_answer")
    for text in AdviceAgent(deps.router).from_sources(content, call_ctx):
        yield ChatEvent("token", {"text": text})
    if not is_searched:
        yield from token_events(f"\n\n{localized(turn.message.content, NOT_SEARCHED)}")


# The http(s) sources numbered from 1 in saved order, each with its row; the model cites them as
# [n] and the UI links [n] to its url, so a source without a usable url gets no number
def cited_sources(rows: Sequence[SourceRow]) -> list[tuple[CitedSource, SourceRow]]:
    usable = [s for s in rows if s.url and s.url.startswith(("http://", "https://"))]
    return [(CitedSource(n=n, title=s.title, url=s.url or ""), s) for n, s in enumerate(usable, 1)]


# The cited sources as <result n title url>snippet</result> lines
def numbered_results_text(cited: Sequence[tuple[CitedSource, SourceRow]]) -> str:
    return "\n".join(
        f'<result n="{c["n"]}" title="{data_text(c["title"])}" '
        f'url="{data_text(c["url"])}">{data_text(s.snippet)}</result>'
        for c, s in cited
    )
