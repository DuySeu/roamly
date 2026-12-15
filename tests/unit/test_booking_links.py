from __future__ import annotations

from datetime import date
from urllib.parse import parse_qs, urlsplit

from domain.booking import BookingDates, flight_links, hotel_links


def params(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_hotel_links_carry_the_stay_and_guests():
    dates = BookingDates(check_in=date(2026, 12, 20), check_out=date(2026, 12, 23))
    booking, agoda = hotel_links("Mercure, Đà Nẵng", dates, 3)
    assert params(booking["url"]) == {
        "ss": "Mercure, Đà Nẵng",
        "checkin": "2026-12-20",
        "checkout": "2026-12-23",
        "group_adults": "3",
        "no_rooms": "2",
        "group_children": "0",
        "selected_currency": "VND",
    }
    assert agoda["site"] == "Agoda"
    assert params(agoda["url"])["los"] == "3"
    assert params(agoda["url"])["checkIn"] == "2026-12-20"


def test_flight_links_add_skyscanner_when_both_airports_are_known():
    dates = BookingDates.model_validate(
        {"depart": date(2026, 12, 20), "return": date(2026, 12, 23)}
    )
    google, skyscanner = flight_links("TP. Hồ Chí Minh, Việt Nam", "Đà Nẵng", dates, 2)
    assert params(google["url"])["q"] == (
        "Flights to Đà Nẵng from TP. Hồ Chí Minh, Việt Nam on 2026-12-20 through 2026-12-23"
    )
    assert skyscanner["url"] == (
        "https://www.skyscanner.com.vn/transport/flights/sgn/dad/261220/261223/?adultsv2=2"
    )


def test_flight_links_abroad_are_google_flights_only():
    dates = BookingDates(depart=date(2026, 12, 20))
    (google,) = flight_links("Hà Nội", "Bangkok", dates, 1)
    assert params(google["url"])["q"].endswith("on 2026-12-20 oneway")
