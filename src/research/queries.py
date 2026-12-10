"""The web search query for each kind of trip research, in the language of the destination."""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from typing import Literal

from domain.trip_request import TripRequest

ResearchKind = Literal[
    "accommodation", "transport", "local_transport", "activities", "food", "tips"
]

VIETNAM = "VN"
STYLES_VI: Mapping[str, str] = {
    "relax": "nghỉ dưỡng",
    "adventure": "phiêu lưu",
    "culture": "văn hóa",
    "food": "ẩm thực",
    "nature": "thiên nhiên",
    "nightlife": "cuộc sống về đêm",
    "shopping": "mua sắm",
    "luxury": "sang trọng",
    "budget": "tiết kiệm",
}


# One query per research kind, in Vietnamese for a destination in Vietnam and in English otherwise.
# Dates are only a month, so trips to one place in one month share cache rows.
# A kind the visitor has fixed (transport, stay) is left out, so it is never searched.
def build_queries(request: TripRequest) -> dict[ResearchKind, str]:
    queries = _all_queries(request)
    if request.transport is not None:
        del queries["transport"]
    if request.stay is not None:
        del queries["accommodation"]
    return queries


# Every kind's query; build_queries drops the kinds the visitor has already fixed.
def _all_queries(request: TripRequest) -> dict[ResearchKind, str]:
    place, origin = request.destination.name, request.origin
    start = request.start_date

    if request.destination.country_code == VIETNAM:
        styles = ", ".join(STYLES_VI[s] for s in request.travel_styles)
        activities = (
            f"địa điểm tham quan gần {request.stay.text} {place} {styles}"
            if request.stay is not None
            else f"địa điểm tham quan hoạt động ở {place} {styles}"
        )
        return {
            "accommodation": f"khách sạn nơi ở {place} tháng {start.month} {start.year} giá mỗi đêm",
            "transport": f"đi từ {origin} đến {place} giá vé lịch trình",
            "local_transport": f"di chuyển tại {place} giá taxi xe buýt thuê xe máy",
            "activities": activities,
            "food": f"quán ăn món ngon ở {place} giá",
            "tips": f"kinh nghiệm lưu ý khi du lịch {place} tháng {start.month} an toàn phong tục",
        }

    styles = ", ".join(request.travel_styles)
    activities = (
        f"top things to do near {request.stay.text} {place} {styles}"
        if request.stay is not None
        else f"top things to do in {place} {styles}"
    )
    return {
        "accommodation": f"best hotels where to stay in {place} {calendar.month_name[start.month]}"
        f" {start.year} price per night",
        "transport": f"how to get from {origin} to {place} price schedule",
        "local_transport": f"getting around {place} local transport taxi bus prices",
        "activities": activities,
        "food": f"best local food and restaurants in {place} prices",
        "tips": f"{place} travel tips things to know safety etiquette scams "
        f"{calendar.month_name[start.month]}",
    }
