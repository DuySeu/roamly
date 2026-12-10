"""Transport and hotel choices of the trip form, as plan parts and back."""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from typing import get_args

from domain.plan import Accommodation, Leg, Plan, TransportOption
from domain.trip_request import (
    Language,
    LegChoice,
    LegMode,
    LocalMode,
    StayChoice,
    TransportChoice,
    TransportMode,
    TripRequest,
)

PLACE_MAX_LEN = 200
LEG_MODES: tuple[str, ...] = get_args(LegMode)
LOCAL_MODES: tuple[str, ...] = get_args(LocalMode)

MODE_LABELS: Mapping[Language, Mapping[TransportMode, str]] = {
    "en": {
        "flight": "Flight",
        "train": "Train",
        "bus": "Bus",
        "car": "Car",
        "motorbike": "Motorbike",
        "boat": "Boat",
        "walk": "Walk",
    },
    "vi": {
        "flight": "Máy bay",
        "train": "Tàu hỏa",
        "bus": "Xe khách",
        "car": "Ô tô",
        "motorbike": "Xe máy",
        "boat": "Tàu thuyền",
        "walk": "Đi bộ",
    },
}


# The visitor's own price in VND, else the model's estimate with its currency, else 0 VND
def _price(
    visitor: Decimal | None, estimate: tuple[Decimal, str] | None
) -> tuple[Decimal, str, str]:
    if visitor is not None:
        return visitor, "VND", "visitor"
    if estimate is not None:
        return estimate[0], estimate[1], "estimate"
    return Decimal(0), "VND", "estimate"


# The three chosen options of a request's transport, with the visitor's mode, time and price
def fixed_transport_options(
    request: TripRequest, estimates: Mapping[Leg, TransportOption]
) -> tuple[TransportOption, ...]:
    transport = request.transport
    if transport is None:
        return ()
    labels = MODE_LABELS[request.language]
    place = request.destination.name
    legs: tuple[tuple[Leg, TransportMode, LegChoice | None], ...] = (
        ("outbound", transport.outbound.mode, transport.outbound),
        ("return", transport.return_.mode, transport.return_),
        ("local", transport.local_mode, None),
    )
    options = []
    for leg, mode, choice in legs:
        day = request.end_date if leg == "return" else request.start_date
        depart = (
            f"{day.isoformat()}T{choice.depart_time}" if choice and choice.depart_time else None
        )
        estimate = estimates.get(leg)
        price, currency, basis = _price(
            choice.price_per_person if choice else None,
            (estimate.price_per_person, estimate.price_currency) if estimate else None,
        )
        match leg:
            case "outbound":
                summary = f"{labels[mode]} {request.origin} → {place}"
            case "return":
                summary = f"{labels[mode]} {place} → {request.origin}"
            case _:
                summary = f"{labels[mode]} – {place}"
        options.append(
            TransportOption(
                leg=leg,
                mode=mode,
                summary=summary,
                depart=depart,
                price_per_person=price,
                price_currency=currency,
                price_basis=basis,  # type: ignore[arg-type]
                chosen=True,
            )
        )
    return tuple(options)


# The visitor's hotel as the plan's chosen stay; None without one
def fixed_stay(request: TripRequest, estimate: Accommodation | None) -> Accommodation | None:
    stay = request.stay
    if stay is None:
        return None
    price, currency, basis = _price(
        stay.price_per_night,
        (estimate.price_per_night, estimate.price_currency) if estimate else None,
    )
    return Accommodation(
        name=stay.text,
        area="",
        check_in=request.start_date,
        check_out=request.end_date,
        price_per_night=price,
        price_currency=currency,
        rooms=math.ceil(request.travelers / 2),
        price_basis=basis,  # type: ignore[arg-type]
        chosen=True,
    )


# A price the visitor can have typed or a source gave; the model's own estimate is not a choice
def _kept_price(price: Decimal, basis: str) -> Decimal | None:
    return price if basis in ("visitor", "source") and price > 0 else None


# The request's choices re-read from the plan's chosen options; a part without one stays as it was
def choices_from_plan(plan: Plan, request: TripRequest) -> TripRequest:
    chosen = {o.leg: o for o in plan.transport_options if o.chosen}
    transport = request.transport
    if transport is not None:

        def leg_choice(leg: Leg, old: LegChoice) -> LegChoice:
            option = chosen.get(leg)
            if option is None or option.mode not in LEG_MODES:
                return old
            return LegChoice(
                mode=option.mode,  # type: ignore[arg-type]
                depart_time=option.depart[11:16] if option.depart else None,
                price_per_person=_kept_price(option.price_per_person, option.price_basis),
            )

        local = chosen.get("local")
        local_mode = transport.local_mode
        if local is not None and local.mode in LOCAL_MODES:
            local_mode = local.mode  # type: ignore[assignment]
        transport = TransportChoice.model_validate(
            {
                "outbound": leg_choice("outbound", transport.outbound),
                "return": leg_choice("return", transport.return_),
                "local_mode": local_mode,
            }
        )
    stay = request.stay
    hotel = next((a for a in plan.accommodation if a.chosen), None)
    if stay is not None and hotel is not None:
        text = f"{hotel.name}, {hotel.area}" if hotel.area else hotel.name
        stay = StayChoice(
            text=text[:PLACE_MAX_LEN],
            price_per_night=_kept_price(hotel.price_per_night, hotel.price_basis),
        )
    return request.model_copy(update={"transport": transport, "stay": stay})
