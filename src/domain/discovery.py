"""What a discovery turn knows and says: the trip draft, the model's reply, the suggestion cards and
the fixed questionnaire that draws out what a visitor wants before suggesting destinations."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.constants import COUNTRY_CURRENCY
from domain.trip_request import (
    NOTES_MAX_LEN,
    BudgetScope,
    Destination,
    Language,
    PlaceText,
    TravelStyle,
)
from utils.text import clean_text

MAX_CARDS = 3
MAX_RANKINGS = 5
MAX_RANKED_PLACES = 2


# Base of every discovery model: immutable
class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


# What is known about the trip so far; every field of a TripRequest is optional here
class RequestDraft(_Frozen):
    destination: Destination | None = None
    origin: PlaceText | None = None
    start_date: date | None = None
    end_date: date | None = None
    month: str | None = None
    length_days: int | None = Field(default=None, ge=1, le=30)
    travelers: int | None = Field(default=None, ge=1, le=50)
    travel_styles: tuple[TravelStyle, ...] = ()
    budget_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    budget_scope: BudgetScope | None = None
    language: Language | None = None
    notes: str | None = None


# How a destination suits the visitor's travel styles: good, or other when it leans another way
class Fit(_Frozen):
    level: Literal["good", "other"]
    label: str = Field(min_length=1)


# One suggested destination; the cost is always an estimate, "" is a line with nothing reliable to say
class SuggestionCard(_Frozen):
    name: str = Field(min_length=1)
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    fit: Fit
    scenery: str = ""
    relaxation: str = ""
    experience: str = ""
    downside: str = Field(min_length=1)
    fit_if: str = Field(min_length=1)
    length_days: int = Field(ge=1, le=30)
    est_cost_per_person_vnd: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    best_months: tuple[str, ...] = ()
    source_ids: tuple[int, ...] = ()


# One need and the cards that suit it best, by name
class Ranking(_Frozen):
    criterion: str = Field(min_length=1)
    places: tuple[str, ...] = ()


# The model's answer for a suggest turn: the text, the cards, and which card suits which need
class SuggestionsReply(_Frozen):
    reply: str = Field(min_length=1)
    cards: tuple[SuggestionCard, ...] = Field(min_length=1)
    rankings: tuple[Ranking, ...] = ()


# The draft with what this turn learned laid over what was known; nothing is forgotten
def merge_draft(old: Mapping[str, Any], new: RequestDraft) -> dict[str, Any]:
    learned = {k: v for k, v in new.model_dump(mode="json").items() if v not in (None, [], "")}
    return {**old, **learned}


# The draft without its dates when they start before today; the model sometimes invents them
def drop_past_dates(draft: RequestDraft, today: date) -> RequestDraft:
    if draft.start_date is not None and draft.start_date < today:
        return draft.model_copy(update={"start_date": None, "end_date": None})
    return draft


# The month of the trip, 1 to 12: from the start date, else from the English month name
def draft_month(draft: RequestDraft) -> int | None:
    if draft.start_date is not None:
        return draft.start_date.month
    name = (draft.month or "").strip().capitalize()
    return MONTHS.index(name) + 1 if name in MONTHS else None


# The cards worth showing: a supported country, and only source ids the research really holds
def usable_cards(
    cards: tuple[SuggestionCard, ...], known: frozenset[int]
) -> tuple[SuggestionCard, ...]:
    return tuple(
        c.model_copy(update={"source_ids": tuple(i for i in c.source_ids if i in known)})
        for c in cards
        if c.country_code in COUNTRY_CURRENCY
    )


# The rankings worth showing: only places among the cards, none when there is nothing to compare
def usable_rankings(
    rankings: tuple[Ranking, ...], cards: tuple[SuggestionCard, ...]
) -> tuple[Ranking, ...]:
    if len(cards) < 2:
        return ()
    names = {c.name for c in cards}
    kept = (
        r.model_copy(
            update={
                "places": tuple(p for p in dict.fromkeys(r.places) if p in names)[
                    :MAX_RANKED_PLACES
                ]
            }
        )
        for r in rankings
    )
    return tuple(r for r in kept if r.places)[:MAX_RANKINGS]


# The user message of a discovery call: the tagged context in a fixed order, empty parts left out
# sources is None for the actions that do not search; real_trips is "" when no stored trip suits
def discovery_content(
    today: date,
    draft: Mapping[str, Any],
    conversation: str,
    message: str,
    sources: str | None = None,
    real_trips: str = "",
) -> str:
    parts = [
        f"<today>{today.isoformat()}</today>",
        f"<draft>\n{json.dumps(draft, ensure_ascii=False, default=str)}\n</draft>",
        f"<sources>\n{sources or 'none'}\n</sources>" if sources is not None else "",
        f"<real_trips>\n{real_trips}\n</real_trips>" if real_trips else "",
        conversation,
        f"<request>\n{message}\n</request>",
    ]
    return "\n\n".join(p for p in parts if p)


# The questionnaire: six steps in a fixed order. Each button id maps to draft fields here, in one
# place; the frontend sends button ids, never values
STEPS: tuple[str, ...] = ("styles", "travelers", "budget", "origin", "when", "length")
# Draft fields a visitor may type in at each step instead of pressing a button
TYPED_FIELDS: Mapping[str, tuple[str, ...]] = {
    "styles": ("travel_styles",),
    "travelers": ("travelers",),
    "budget": ("budget_amount",),
    "origin": ("origin",),
    "when": ("start_date",),
    "length": ("length_days", "notes"),
}
# Draft fields the card shows as already answered
ANSWER_FIELDS = (
    "travel_styles", "travelers", "budget_amount", "budget_scope", "origin", "month",
    "start_date", "length_days", "notes",
)  # fmt: skip
MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip

STYLE_IDS = ("relax", "adventure", "culture", "food", "nature", "nightlife", "shopping")
TRAVELERS = {"1": 1, "2": 2, "3_4": 4, "5_plus": 5}
# Budget per person in VND, and the style it adds
BUDGETS: Mapping[str, tuple[Decimal, list[str]]] = {
    "saver": (Decimal("3000000"), ["budget"]),
    "moderate": (Decimal("6000000"), []),
    "comfort": (Decimal("12000000"), []),
    "premium": (Decimal("25000000"), ["luxury"]),
}
ORIGINS = {"hanoi": "Hà Nội", "hcmc": "TP. Hồ Chí Minh", "danang": "Đà Nẵng"}
# The starting point when the visitor's location is unknown and nothing else names one
DEFAULT_ORIGIN = ORIGINS["hanoi"]
HOLIDAY_MONTHS = {
    "holiday_30_4": "April",
    "holiday_2_9": "September",
    "holiday_new_year": "January",
    "christmas": "December",
}
LENGTHS = {"2_3": 3, "4_5": 5, "week": 7, "longer": 10}

OPTIONS: Mapping[str, tuple[str, ...]] = {
    "styles": STYLE_IDS,
    "travelers": tuple(TRAVELERS),
    "budget": tuple(BUDGETS),
    "origin": tuple(ORIGINS),
    "when": ("this_month", "next_month", *HOLIDAY_MONTHS),
    "length": tuple(LENGTHS),
}


# The draft fields one answer sets: from a button id, or from what the visitor typed when choice is
# None (an empty typed with no choice is a skipped step). The last step also takes typed notes next
# to a button. Raises ValueError on anything else
def answer_for(
    step: int, choice: str | list[str] | None, typed: Mapping[str, Any], today: date
) -> dict[str, Any]:
    if not 1 <= step <= len(STEPS):
        raise ValueError(f"step must be 1 to {len(STEPS)}")
    name = STEPS[step - 1]
    if choice is None:
        return _typed_answer(name, typed, today)
    if name == "length" and set(typed) <= {"notes"}:
        return _button_answer(name, choice, today) | _typed_answer(name, typed, today)
    if typed:
        raise ValueError(f"{name} takes a button or typed values, not both")
    return _button_answer(name, choice, today)


# The draft fields of one button
def _button_answer(name: str, choice: str | list[str], today: date) -> dict[str, Any]:
    if name == "styles":
        if not isinstance(choice, list) or not choice or set(choice) - set(STYLE_IDS):
            raise ValueError(f"styles must be a non-empty list of {STYLE_IDS}")
        return {"travel_styles": list(dict.fromkeys(choice))}
    if not isinstance(choice, str) or choice not in OPTIONS[name]:
        raise ValueError(f"{name} must be one of {OPTIONS[name]}")
    if name == "travelers":
        return {"travelers": TRAVELERS[choice]}
    if name == "budget":
        amount, styles = BUDGETS[choice]
        out: dict[str, Any] = {"budget_amount": amount, "budget_scope": "per_person"}
        return out | ({"travel_styles": styles} if styles else {})
    if name == "origin":
        return {"origin": ORIGINS[choice]}
    if name == "when":
        return {"month": _month_for(choice, today)}
    return {"length_days": LENGTHS[choice]}


# The month a "when" button means
def _month_for(choice: str, today: date) -> str:
    if choice == "this_month":
        return MONTHS[today.month - 1]
    if choice == "next_month":
        return MONTHS[today.month % 12]
    return HOLIDAY_MONTHS[choice]


# Validate typed values with the draft's own field rules
def _typed_answer(name: str, typed: Mapping[str, Any], today: date) -> dict[str, Any]:
    allowed = TYPED_FIELDS[name]
    if set(typed) - set(allowed):
        raise ValueError(f"{name} accepts only {allowed}")
    try:
        draft = RequestDraft.model_validate(dict(typed))
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc
    out = {k: getattr(draft, k) for k in typed}
    if out.get("notes") is not None:
        out["notes"] = clean_text(out["notes"], NOTES_MAX_LEN) or None
    if "travel_styles" in out:
        out["travel_styles"] = list(out["travel_styles"])
    if out.get("start_date") is not None and out["start_date"] < today:
        raise ValueError("start_date must not be in the past")
    if "budget_amount" in out:
        out["budget_scope"] = "per_person"
    return out


# Whether the draft already answers a step
def _answered(name: str, draft: Mapping[str, Any]) -> bool:
    if name == "styles":
        return bool(draft.get("travel_styles"))
    if name == "when":
        return bool(draft.get("month") or draft.get("start_date"))
    if name == "length":
        return bool(draft.get("length_days") or (draft.get("start_date") and draft.get("end_date")))
    field = {"travelers": "travelers", "budget": "budget_amount", "origin": "origin"}[name]
    return draft.get(field) is not None


# The first step (1-6) the draft does not answer yet; None when it answers all six
def first_missing_step(draft: Mapping[str, Any]) -> int | None:
    return next((n for n, name in enumerate(STEPS, 1) if not _answered(name, draft)), None)


# A new open questionnaire card that starts at the first step the draft does not answer
def questionnaire_metadata(draft: Mapping[str, Any]) -> dict[str, Any]:
    missing = first_missing_step(draft)
    return {
        "kind": "questionnaire",
        "status": "open",
        "step": len(STEPS) if missing is None else missing - 1,
        "answers": {k: draft[k] for k in ANSWER_FIELDS if draft.get(k) not in (None, [], "")},
        "choices": {},
    }
