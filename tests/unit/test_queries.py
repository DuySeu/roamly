from __future__ import annotations

import calendar

from research.queries import build_queries
from tests.fixtures.builders import bangkok_request, dalat_fixed_request, dalat_request

KINDS = {"accommodation", "transport", "local_transport", "activities", "food", "tips"}


def test_build_queries_returns_six_kinds_in_vietnamese_for_vn():
    queries = build_queries(dalat_request())

    assert set(queries) == KINDS
    assert all("Đà Lạt" in q for q in queries.values())
    assert "khách sạn" in queries["accommodation"]
    assert "Ho Chi Minh City" in queries["transport"]


def test_build_queries_uses_english_abroad():
    queries = build_queries(bangkok_request())

    assert set(queries) == KINDS
    assert all("Bangkok" in q for q in queries.values())
    assert "hotels" in queries["accommodation"]
    assert not any("khách sạn" in q for q in queries.values())


def test_build_queries_transport_names_origin_and_destination():
    queries = build_queries(bangkok_request())

    assert "Ho Chi Minh City" in queries["transport"] and "Bangkok" in queries["transport"]


def test_build_queries_names_the_travel_styles_in_activities():
    queries = build_queries(bangkok_request(travel_styles=["culture", "nightlife"]))

    assert "culture" in queries["activities"] and "nightlife" in queries["activities"]


def test_build_queries_tips_name_the_place_and_month():
    vn = build_queries(dalat_request())
    abroad = build_queries(bangkok_request())

    assert "lưu ý" in vn["tips"] and f"tháng {dalat_request().start_date.month}" in vn["tips"]
    assert "travel tips" in abroad["tips"]
    assert calendar.month_name[bangkok_request().start_date.month] in abroad["tips"]


def test_fixed_transport_skips_the_transport_search():
    assert "transport" not in build_queries(dalat_fixed_request())


def test_fixed_stay_searches_near_the_hotel():
    queries = build_queries(dalat_fixed_request())

    assert "accommodation" not in queries
    assert "gần Hotel A" in queries["activities"]


def test_fixed_stay_abroad_searches_near_the_hotel_in_english():
    queries = build_queries(bangkok_request(stay={"text": "Hotel A"}))

    assert "near Hotel A" in queries["activities"]
    assert "accommodation" not in queries
