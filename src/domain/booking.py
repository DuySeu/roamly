"""Hotel and ticket searches from the chat: the dates they need, the cards they show and the links to
booking sites.

The model writes the cards from search results; code keeps the cards whose source is known and sets
their urls. The sites show their live price for the dates, so the links are where the visitor checks
the real price; the cards' prices stay a guide."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import quote, urlencode

from pydantic import BaseModel, ConfigDict, Field

from domain.plan import CurrencyCode
from domain.trip_request import MAX_TRIP_DAYS, TransportMode, TripRequest
from utils.text import fold_place

BookingKind = Literal["hotel", "flight"]
MAX_HOTEL_CARDS = 6
MAX_FLIGHT_CARDS = 6

# Airport codes of places in Vietnam, keyed by folded name, for sites that need a code
# ponytail: Vietnam only; a place abroad gets Google Flights alone, add codes when asked
AIRPORTS: dict[str, str] = {
    "ha noi": "HAN",
    "hanoi": "HAN",
    "ho chi minh": "SGN",
    "hcm": "SGN",
    "tphcm": "SGN",
    "tp.hcm": "SGN",
    "sai gon": "SGN",
    "saigon": "SGN",
    "da nang": "DAD",
    "danang": "DAD",
    "hoi an": "DAD",
    "nha trang": "CXR",
    "cam ranh": "CXR",
    "phu quoc": "PQC",
    "da lat": "DLI",
    "dalat": "DLI",
    "hue": "HUI",
    "hai phong": "HPH",
    "quy nhon": "UIH",
    "con dao": "VCS",
    "vinh": "VII",
    "buon ma thuot": "BMV",
    "pleiku": "PXU",
    "dong hoi": "VDH",
    "quang binh": "VDH",
    "chu lai": "VCL",
    "tuy hoa": "TBB",
    "can tho": "VCA",
    "rach gia": "VKG",
    "ca mau": "CAH",
    "dien bien": "DIN",
    "thanh hoa": "THD",
    "ha long": "VDO",
    "van don": "VDO",
    "quang ninh": "VDO",
}


# Hotel stays use check_in/check_out; flights use depart and an optional return
class BookingDates(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    check_in: date | None = None
    check_out: date | None = None
    depart: date | None = None
    return_: date | None = Field(default=None, alias="return")


# What is wrong with the dates for this kind of search; empty when they are fine
def dates_errors(kind: BookingKind, dates: BookingDates, today: date) -> list[str]:
    if kind == "hotel":
        if dates.check_in is None or dates.check_out is None:
            return ["check_in and check_out are required"]
        errors = [] if dates.check_in >= today else ["check_in must not be in the past"]
        nights = (dates.check_out - dates.check_in).days
        if nights <= 0:
            errors.append("check_out must be after check_in")
        elif nights > MAX_TRIP_DAYS:
            errors.append(f"a stay must be at most {MAX_TRIP_DAYS} nights")
        return errors
    if dates.depart is None:
        return ["depart is required"]
    errors = [] if dates.depart >= today else ["depart must not be in the past"]
    if dates.return_ is not None and dates.return_ < dates.depart:
        errors.append("return must not be before depart")
    return errors


# The dates the orchestrator read off the chat, else of the open trip, else of the draft; None
# when the search lacks them. Said dates count only when they are enough: two for a stay, one for
# a ticket
def dates_from(
    kind: BookingKind,
    request_draft: Mapping[str, Any] | None,
    trip: TripRequest | None,
    said: Sequence[date] = (),
) -> BookingDates | None:
    start: date | None
    end: date | None
    if len(said) >= (2 if kind == "hotel" else 1):
        start, end = said[0], said[1] if len(said) > 1 else None
    elif trip is not None:
        start, end = trip.start_date, trip.end_date
    else:
        draft = BookingDates.model_validate(
            {
                "check_in": (request_draft or {}).get("start_date"),
                "check_out": (request_draft or {}).get("end_date"),
            }
        )
        start, end = draft.check_in, draft.check_out
    if kind == "hotel":
        return None if start is None or end is None else BookingDates(check_in=start, check_out=end)
    return None if start is None else BookingDates.model_validate({"depart": start, "return": end})


# Base of every card and reply model: immutable
class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


# One hotel as a search result shows it; a price the result does not state stays empty
class HotelCard(_Frozen):
    name: str = Field(min_length=1)
    area: str = ""
    stars: int | None = Field(default=None, ge=1, le=5)
    price_per_night: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    price_currency: CurrencyCode = "VND"
    highlights: tuple[str, ...] = Field(default=(), max_length=3)
    source_id: int


# The model's answer: a short reply, the hotel cards, and the city or area the visitor wants to
# stay in ("" when unknown); code puts that place in the links to booking sites
class HotelOptionsReply(_Frozen):
    reply: str = Field(min_length=1)
    cards: tuple[HotelCard, ...] = ()
    place: str = Field(default="", max_length=200)


# The cards to show, as JSON with their source url: unknown sources dropped, priced cards first
def hotel_cards_out(
    cards: tuple[HotelCard, ...], sources: Mapping[int, str]
) -> list[dict[str, Any]]:
    known = [c for c in cards if c.source_id in sources]
    ordered = sorted(known, key=lambda c: c.price_per_night is None)[:MAX_HOTEL_CARDS]
    return [
        {
            **c.model_dump(mode="json"),
            "price_per_night": None if c.price_per_night is None else float(c.price_per_night),
            "url": sources[c.source_id],
        }
        for c in ordered
    ]


# One option as a search result shows it; a price the result does not state stays empty
class FlightCard(_Frozen):
    carrier: str = Field(min_length=1)
    mode: TransportMode = "flight"
    route: str = Field(min_length=1)
    duration_text: str = ""
    price_from: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    price_currency: CurrencyCode = "VND"
    highlights: tuple[str, ...] = Field(default=(), max_length=3)
    source_id: int


# The model's answer: a short reply, the cards, the origin the visitor named in the message (None
# when the message names none; code still checks the message before trusting it) and the place
# the visitor travels to (None when unknown), which code puts in the links to ticket sites
class FlightOptionsReply(_Frozen):
    reply: str = Field(min_length=1)
    cards: tuple[FlightCard, ...] = ()
    origin: str | None = Field(default=None, max_length=200)
    destination: str | None = Field(default=None, max_length=200)


# The cards to show, as JSON with their source url: unknown sources dropped, priced cards first
def flight_cards_out(
    cards: tuple[FlightCard, ...], sources: Mapping[int, str]
) -> list[dict[str, Any]]:
    known = [c for c in cards if c.source_id in sources]
    ordered = sorted(known, key=lambda c: c.price_from is None)[:MAX_FLIGHT_CARDS]
    return [
        {
            **c.model_dump(mode="json"),
            "price_from": None if c.price_from is None else float(c.price_from),
            "url": sources[c.source_id],
        }
        for c in ordered
    ]


# Booking.com and Agoda searches for a hotel or a place, with the stay and the guests (two a room)
def hotel_links(search: str, dates: BookingDates, adults: int) -> list[dict[str, str]]:
    assert dates.check_in is not None and dates.check_out is not None
    check_in, check_out = dates.check_in.isoformat(), dates.check_out.isoformat()
    rooms = (adults + 1) // 2
    booking = {
        "ss": search,
        "checkin": check_in,
        "checkout": check_out,
        "group_adults": adults,
        "no_rooms": rooms,
        "group_children": 0,
        "selected_currency": "VND",
    }
    agoda = {
        "textToSearch": search,
        "checkIn": check_in,
        "checkOut": check_out,
        "los": (dates.check_out - dates.check_in).days,
        "rooms": rooms,
        "adults": adults,
        "children": 0,
    }
    return [
        {
            "site": "Booking.com",
            "url": f"https://www.booking.com/searchresults.html?{_query(booking)}",
        },
        {"site": "Agoda", "url": f"https://www.agoda.com/search?{_query(agoda)}"},
    ]


# Google Flights for the route and dates; Skyscanner too when both places have a known airport
def flight_links(
    origin: str, destination: str, dates: BookingDates, adults: int
) -> list[dict[str, str]]:
    assert dates.depart is not None
    back = f" through {dates.return_.isoformat()}" if dates.return_ else " oneway"
    ask = f"Flights to {destination} from {origin} on {dates.depart.isoformat()}{back}"
    links = [
        {
            "site": "Google Flights",
            "url": f"https://www.google.com/travel/flights?{_query({'q': ask, 'curr': 'VND'})}",
        }
    ]
    codes = [_airport(origin), _airport(destination)]
    if codes[0] and codes[1] and codes[0] != codes[1]:
        days = "/".join(f"{d:%y%m%d}" for d in (dates.depart, dates.return_) if d is not None)
        path = f"{codes[0].lower()}/{codes[1].lower()}/{days}/"
        links.append(
            {
                "site": "Skyscanner",
                "url": f"https://www.skyscanner.com.vn/transport/flights/{path}?adultsv2={adults}",
            }
        )
    return links


# A query string with spaces as %20, which every site above reads
def _query(params: dict[str, object]) -> str:
    return urlencode(params, quote_via=quote)


# The airport code of a place name such as "TP. Hồ Chí Minh, Việt Nam"; None when unknown
def _airport(place: str) -> str | None:
    name = fold_place(place.split(",")[0])
    for prefix in ("thanh pho ", "tp. ", "tp "):
        name = name.removeprefix(prefix)
    return AIRPORTS.get(name)
