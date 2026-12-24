"""One web search of a chat flow that never ends the reply: a failure or a used-up quota becomes a
status the flow can be honest about."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

from core.exceptions import QuotaExhausted, ResearchFailed
from service.tavily.search import SearchHit
from utils.domain import SearchTask

if TYPE_CHECKING:
    # Imported for annotations only: orchestrator imports the flows, which import this module
    from orchestration.orchestrator import ChatDeps

logger = logging.getLogger(__name__)

# How the search of a reply went, saved as messages.metadata.search
SearchStatus = Literal["ok", "empty", "failed", "quota"]
# Added by code under an answer written without a search, as (English, Vietnamese)
NOT_SEARCHED = (
    "I could not search the web just now, so this answer has no checked sources.",
    "Mình không tra web được lúc này, câu trả lời chưa có nguồn kiểm chứng.",
)


# The hits of one search and how it went. The quota here is the web search's own: running out of
# it must not look like running out of AI calls, which locks the chat
def search_web(
    deps: ChatDeps, query: str, task: SearchTask, country_code: str | None = None
) -> tuple[list[SearchHit], SearchStatus]:
    try:
        hits = deps.search(query, task, country_code)
    except QuotaExhausted as exc:
        logger.warning("%s search has no quota left: %s", task, exc)
        return [], "quota"
    except ResearchFailed as exc:
        logger.warning("%s search failed: %s", task, exc)
        return [], "failed"
    return hits, "ok" if hits else "empty"


# How several searches went together: ok when any found something, empty only when all of them ran
def combined_status(statuses: Sequence[SearchStatus]) -> SearchStatus:
    order: tuple[SearchStatus, ...] = ("ok", "quota", "failed")
    return next((s for s in order if s in statuses), "empty")
