"""The trip request from the form or the chat, and its rules."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from domain.currency import local_currency_for
from utils.text import clean_text

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
MAX_TRIP_DAYS = 30
NAME_MAX_LEN = 50
PLACE_MAX_LEN = 200
NOTES_MAX_LEN = 2000
VIETNAMESE_LETTER = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE
)

TravelStyle = Literal[
    "relax", "adventure", "culture", "food", "nature", "nightlife", "shopping", "luxury", "budget"
]
LegMode = Literal["flight", "train", "bus", "car", "motorbike", "boat"]
TransportMode = Literal[LegMode, "walk"]
LocalMode = Literal["walk", "motorbike", "car", "bus"]
Language = Literal["en", "vi"]
BudgetScope = Literal["per_person", "total"]

# The travel styles as the Excel file names them
STYLE_LABELS: Mapping[Language, Mapping[TravelStyle, str]] = {
    "en": {
        "relax": "Relax",
        "adventure": "Adventure",
        "culture": "Culture",
        "food": "Food",
        "nature": "Nature",
        "nightlife": "Nightlife",
        "shopping": "Shopping",
        "luxury": "Luxury",
        "budget": "Budget",
    },
    "vi": {
        "relax": "Nghỉ dưỡng",
        "adventure": "Phiêu lưu",
        "culture": "Văn hóa",
        "food": "Ẩm thực",
        "nature": "Thiên nhiên",
        "nightlife": "Cuộc sống về đêm",
        "shopping": "Mua sắm",
        "luxury": "Sang trọng",
        "budget": "Tiết kiệm",
    },
}


# "vi" when the text has a Vietnamese letter, else "en".
# ponytail: a diacritics check; Vietnamese typed without accents gets English, add a detector if it matters
def language_of(text: str) -> Language:
    return "vi" if VIETNAMESE_LETTER.search(text) else "en"


# A user name as stored: NFC, trimmed, 1 to 50 characters
def normalize_name(name: str) -> str:
    cleaned = clean_text(name, NAME_MAX_LEN)
    if not cleaned:
        raise ValueError("name must not be empty")
    return cleaned


# Clean a required single place or origin field
def _clean_place(value: str) -> str:
    cleaned = clean_text(value, PLACE_MAX_LEN)
    if not cleaned:
        raise ValueError("must not be empty")
    return cleaned


PlaceText = Annotated[str, AfterValidator(_clean_place)]


# A place picked from the place search
class Destination(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: PlaceText
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


# One way of the trip as the visitor chose it; time and price are optional
class LegChoice(BaseModel):
    model_config = ConfigDict(frozen=True)

    mode: LegMode
    depart_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    price_per_person: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)


# How the visitor gets there, back and around; the return leg is "return" in JSON
class TransportChoice(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    outbound: LegChoice
    return_: LegChoice = Field(alias="return")
    local_mode: LocalMode


# Where the visitor sleeps: free text and an optional price in VND
class StayChoice(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: PlaceText
    price_per_night: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)


# What the visitor asked for; cross-field rules live in validate_request
class TripRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    destination: Destination
    origin: PlaceText
    start_date: date
    end_date: date
    travelers: int = Field(ge=1, le=50)
    travel_styles: tuple[TravelStyle, ...] = Field(min_length=1)
    # Both null: no budget given, the planner picks a sensible cost and the plan's total is its suggestion
    budget_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    budget_scope: BudgetScope | None = None
    language: Language = "en"
    notes: str | None = None
    transport: TransportChoice | None = None
    stay: StayChoice | None = None

    # Blank notes are no notes
    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_text(value, NOTES_MAX_LEN) or None

    # Drop repeated styles, keeping the first order
    @field_validator("travel_styles")
    @classmethod
    def _dedupe(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(value))

    # An amount needs its scope and a scope needs its amount
    @model_validator(mode="after")
    def _budget_pair(self) -> TripRequest:
        if (self.budget_amount is None) != (self.budget_scope is None):
            raise ValueError("budget_amount and budget_scope are given together or not at all")
        return self


ProblemCode = Literal[
    "start_in_past",
    "end_before_start",
    "too_long",
    "same_day_stay",
    "country_unsupported",
    "no_such_day",
    "all_days_removed",
    "no_stay",
]


# A broken cross-field rule, without wording: the API and the chat word it their own way
@dataclass(frozen=True)
class RequestProblem:
    code: ProblemCode
    day: date | None = None
    count: int = 0
    country: str = ""


# Rules that need more than one field or today's date; empty means valid
def request_problems(request: TripRequest, today: date) -> list[RequestProblem]:
    problems = []
    if request.start_date < today:
        problems.append(RequestProblem("start_in_past", day=today))
    if request.end_date < request.start_date:
        problems.append(RequestProblem("end_before_start"))
    elif request.end_date - request.start_date >= timedelta(days=MAX_TRIP_DAYS):
        problems.append(RequestProblem("too_long", count=MAX_TRIP_DAYS))
    if request.stay is not None and request.start_date == request.end_date:
        problems.append(RequestProblem("same_day_stay"))
    try:
        local_currency_for(request.destination.country_code)
    except ValueError:
        problems.append(
            RequestProblem("country_unsupported", country=request.destination.country_code)
        )
    return problems


# The problems as the API's English messages; empty means valid
def validate_request(request: TripRequest, today: date) -> list[str]:
    messages = {
        "start_in_past": "start_date must be today ({day}) or later",
        "end_before_start": "end_date must not be before start_date",
        "too_long": "a trip lasts at most {count} days",
        "same_day_stay": "a same-day trip has no hotel",
        "country_unsupported": "destination country {country} is not supported",
    }
    return [
        messages[p.code].format(
            day=p.day.isoformat() if p.day else "", count=p.count, country=p.country
        )
        for p in request_problems(request, today)
    ]


# Today's date in Vietnam, whatever the server's time zone
def today_in_vietnam(now: datetime) -> date:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(VIETNAM_TZ).date()


# The whole group's budget in VND; None when the visitor left the budget to the planner
def budget_total_vnd(request: TripRequest) -> Decimal | None:
    if request.budget_amount is None:
        return None
    if request.budget_scope == "per_person":
        return request.budget_amount * request.travelers
    return request.budget_amount
