"""Transport and hotel choices of the trip form, as plan parts and back."""

from __future__ import annotations

import contextlib
import math
from collections.abc import Mapping
from decimal import Decimal
from typing import get_args

from pydantic import ValidationError

from domain.currency import Currencies, to_vnd
from domain.plan import Accommodation, Leg, Plan, TransportOption
from domain.trip_request import (
    PLACE_MAX_LEN,
    Language,
    LegChoice,
    LegMode,
    LocalMode,
    StayChoice,
    TransportChoice,
    TransportMode,
    TripRequest,
)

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


# How an option is named, such as "Xe khách Hà Nội → Đà Lạt", in the trip's language
def option_summary(leg: Leg, mode: TransportMode, request: TripRequest) -> str:
    label, place = MODE_LABELS[request.language][mode], request.destination.name
    match leg:
        case "outbound":
            return f"{label} {request.origin} → {place}"
        case "return":
            return f"{label} {place} → {request.origin}"
        case "local":
            return f"{label} – {place}"


# The three chosen options of a request's transport, with the visitor's mode, time and price
def fixed_transport_options(
    request: TripRequest, estimates: Mapping[Leg, TransportOption]
) -> tuple[TransportOption, ...]:
    transport = request.transport
    if transport is None:
        return ()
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
        options.append(
            TransportOption(
                leg=leg,
                mode=mode,
                summary=option_summary(leg, mode, request),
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


# A price the visitor can have typed or a source gave, in VND; the model's own estimate is not a
# choice, and a price that cannot be converted is dropped
def _kept_price(
    price: Decimal, currency: str, basis: str, currencies: Currencies
) -> Decimal | None:
    if basis not in ("visitor", "source") or price <= 0:
        return None
    try:
        return to_vnd(price, currency, currencies).quantize(Decimal("0.01"))
    except (ValueError, ArithmeticError):
        return None


# The request's choices re-read from the plan's chosen options; a part without one stays as it was
def choices_from_plan(plan: Plan, request: TripRequest) -> TripRequest:
    chosen = {o.leg: o for o in plan.transport_options if o.chosen}
    transport = request.transport
    if transport is not None:

        def leg_choice(leg: Leg, old: LegChoice) -> LegChoice:
            option = chosen.get(leg)
            if option is None or option.mode not in LEG_MODES:
                return old
            try:
                return LegChoice(
                    mode=option.mode,  # type: ignore[arg-type]
                    depart_time=option.depart[11:16] if option.depart else None,
                    price_per_person=_kept_price(
                        option.price_per_person,
                        option.price_currency,
                        option.price_basis,
                        plan.currencies,
                    ),
                )
            except ValidationError:
                return old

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
        with contextlib.suppress(ValidationError):
            stay = StayChoice(
                text=text[:PLACE_MAX_LEN],
                price_per_night=_kept_price(
                    hotel.price_per_night,
                    hotel.price_currency,
                    hotel.price_basis,
                    plan.currencies,
                ),
            )
    return request.model_copy(update={"transport": transport, "stay": stay})
