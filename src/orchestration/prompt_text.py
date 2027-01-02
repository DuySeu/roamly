"""The text the chat puts in front of the model: tagged context, sources, history, localized replies."""

from __future__ import annotations

import calendar
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal

from db.repositories.messages import MessageRow
from db.repositories.research import SourceRow
from domain.destination_ranking import RankedPlace
from domain.trip_request import VIETNAMESE_LETTER, budget_total_vnd
from orchestration.state_manager import ChatContext, message_for_model
from planning.plan_editor import compact_plan

MAX_SOURCES_PER_KIND = 3


# One of the (English, Vietnamese) texts, by whether the visitor's message looks Vietnamese.
# ponytail: a diacritics check; Vietnamese typed without accents gets English, add a detector if it matters
def localized(message: str, texts: tuple[str, str]) -> str:
    return texts[1] if VIETNAMESE_LETTER.search(message) else texts[0]


# Web text as data: angle brackets are replaced so it cannot close or open a tag
def data_text(text: str | None) -> str:
    return " ".join((text or "").replace("<", "(").replace(">", ")").split())


# The group's budget for a prompt; none when the planner suggested it
def _budget_text(budget: Decimal | None) -> str:
    return "none given" if budget is None else f"{budget:,.0f} VND for the whole group"


# The sources as <source id kind title url>snippet</source> lines
def sources_text(rows: Sequence[SourceRow]) -> str:
    return "\n".join(
        f'<source id="{s.id}" kind="{s.kind}" title="{data_text(s.title)}" '
        f'url="{data_text(s.url)}">{data_text(s.snippet)}</source>'
        for s in rows
    )


# The real trips as one line per destination; the cost is what the trip would cost this visitor
def real_trips_text(places: Sequence[RankedPlace]) -> str:
    lines = []
    for place in places:
        facts, seen = place.facts, place.real_trips
        if place.estimate_vnd is None:
            cost = "unknown"
        else:
            travel = "travel included" if seen.includes_travel else "travel not included"
            basis = "paid" if seen.basis == "actual" else "planned"
            cost = f"about {place.estimate_vnd:,} VND per person ({basis} costs, {travel})"
        months = sorted({month for trip in facts.trips for month in trip.months})
        parts = [
            f"{facts.name} ({facts.country})",
            f"trips: {seen.trips}",
            f"cost: {cost}",
            f"days: {seen.min_days} to {seen.max_days}",
            f"months: {', '.join(calendar.month_name[month] for month in months)}",
            f"places: {', '.join(facts.places)}" if facts.places else "",
            f"notes: {' / '.join(facts.notes)}" if facts.notes else "",
        ]
        lines.append(data_text("; ".join(part for part in parts if part)))
    return "\n".join(lines)


# The conversation as "role: text" lines inside <conversation>, or "" when there is none
def conversation_text(history: tuple[MessageRow, ...]) -> str:
    turns = "\n".join(f"{m.role}: {data_text(message_for_model(m))}" for m in history)
    return f"<conversation>\n{turns}\n</conversation>" if turns else ""


# The user message for the model: the tagged context, then the visitor's request
def build_prompt(
    data: ChatContext,
    message: str,
    trip_details: bool = True,
    search_results: str | None = None,
    starting_point: str | None = None,
) -> str:
    parts = [f"<trips>\n{data.trips}\n</trips>" if data.trips else ""]
    if trip_details and data.trip is not None and data.request is not None:
        r = data.request
        parts.append(
            f"<trip>\ndestination: {r.destination.name} ({r.destination.country_code})\n"
            f"origin: {r.origin}\ndates: {r.start_date.isoformat()} to {r.end_date.isoformat()}\n"
            f"travelers: {r.travelers}\nstyles: {', '.join(r.travel_styles)}\n"
            f"budget: {_budget_text(budget_total_vnd(r))}\n"
            f"status: {data.trip.status}\n</trip>"
        )
        if data.plan is not None:
            parts.append(f"<plan>\n{compact_plan(data.plan)}\n</plan>")
        if data.sources:
            # A few sources per kind keep the prompt short
            seen: Counter[str] = Counter()
            few = []
            for source in data.sources:
                seen[source.kind] += 1
                if seen[source.kind] <= MAX_SOURCES_PER_KIND:
                    few.append(source)
            parts.append(f"<sources>\n{sources_text(few)}\n</sources>")
    if search_results is not None:
        parts.append(f"<search_results>\n{search_results or 'none'}\n</search_results>")
    if starting_point is not None:
        parts.append(f"<visitor>\nstarting_point: {data_text(starting_point)}\n</visitor>")
    parts += [conversation_text(data.history), f"<request>\n{message}\n</request>"]
    return "\n\n".join(p for p in parts if p)
