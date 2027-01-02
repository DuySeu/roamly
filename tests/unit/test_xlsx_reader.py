from __future__ import annotations

import re
import zipfile
from dataclasses import replace
from datetime import date, datetime, time
from io import BytesIO
from typing import Any

import pytest
from openpyxl import load_workbook  # type: ignore[import-untyped]

from domain import ontology
from domain.budget import total_cost_vnd
from domain.ontology import Prop
from domain.trip_graph import ParsedTrip
from tests.fixtures.builders import bangkok_plan, bangkok_request, dalat_plan, dalat_request
from tests.fixtures.trip_files import TEMPLATE, trip_file
from utils.xlsx_exporter import export_plan
from utils.xlsx_reader import TripFileError, read_trip


def expenses(trip: ParsedTrip) -> list[Any]:
    return [r.props for r in trip.rows if r.type == "Expense"]


def total(trip: ParsedTrip) -> float:
    return sum(e["amount_vnd"] for e in expenses(trip))


def visit(trip: ParsedTrip) -> Any:
    return next(r for r in trip.rows if r.type == "Visit")


# The problems of a file that must be refused
def problems(cells: dict[str, Any]) -> tuple[str, ...]:
    with pytest.raises(TripFileError) as error:
        read_trip(trip_file(cells))
    return error.value.problems


def test_reads_the_base_trip():
    trip = read_trip(trip_file())
    assert (trip.destination, trip.start, trip.end) == (
        "Quy Nhơn",
        date(2025, 12, 20),
        date(2025, 12, 22),
    )
    assert (trip.props["days"], trip.props["travelers"], trip.props["group"]) == (3, 2, "couple")
    assert (trip.props["origin"], trip.props["budget_per_person"]) == ("Hà Nội", 3_000_000)
    assert [k for k, _ in trip.shared["Style"]] == ["relax", "food"]
    leg, beach, dinner = [r for r in trip.rows if r.type != "Expense"]
    assert (leg.type, leg.props["price_per_person"]) == ("Leg", 1_200_000)
    assert (leg.props["mode"], leg.props["time"]) == ("Máy bay", "08:00-09:30")
    assert (beach.label, beach.place, beach.props["date"]) == ("Tắm biển", "Kỳ Co", "2025-12-20")
    assert (dinner.place, dinner.props["date"]) == (None, "2025-12-21")
    assert any("Itinerary!C5" in w for w in trip.warnings)
    assert not trip.has_foreign_currency


def test_planned_cost_counts_transport_once():
    trip = read_trip(trip_file())
    assert total(trip) == (1_200_000 + 500_000) * 2
    assert {e["kind"] for e in expenses(trip)} == {"planned"}
    assert [e["category"] for e in expenses(trip)] == ["transport", "food"]


def test_summary_replaces_planned_cost_and_is_for_the_group():
    cells = {
        "Summary!A3": "Vé",
        "Summary!B3": "Đi lại",
        "Summary!C3": 2_600_000,
        "Summary!A4": "Hải sản",
        "Summary!B4": "Ăn uống",
        "Summary!C4": 900_000,
    }
    trip = read_trip(trip_file(cells))
    assert total(trip) == 3_500_000
    assert {e["kind"] for e in expenses(trip)} == {"actual"}


def test_foreign_currency_uses_the_file_rate():
    cells = {
        "Itinerary!J4": "THB",
        "Itinerary!K4": 720.5,
        "Itinerary!E3": 100,
        "Checklist!C3": 200,
        "Checklist!E3": "THB",
    }
    trip = read_trip(trip_file(cells))
    assert total(trip) == 300 * 720.5 * 2
    assert trip.has_foreign_currency


def test_dates_cross_new_year():
    cells = {
        "Checklist!L4": "30/12/2025 - 02/01/2026",
        "Itinerary!A3": "30/12",
        "Itinerary!A5": date(2025, 1, 1),
    }
    trip = read_trip(trip_file(cells))
    dates = [r.props["date"] for r in trip.rows if r.type == "Visit"]
    assert dates == ["2025-12-30", "2026-01-01"]


@pytest.mark.parametrize(
    ("cells", "where"),
    [
        ({"Checklist!L4": "tháng 12"}, "Checklist!L4"),
        ({"Checklist!L4": "31/02/2025 - 02/03/2025"}, "Checklist!L4"),
        ({"Checklist!L4": "22/12/2025 - 20/12/2025"}, "Checklist!L4"),
        ({"Checklist!L2": None}, "Checklist!L2"),
        ({"Checklist!L8": "Lặn"}, "Checklist!L8"),
        ({"Itinerary!A5": "25/12"}, "Itinerary!A5"),
        ({"Itinerary!A3": None}, "Itinerary!A3"),
        ({"Itinerary!C3": None}, "Itinerary!E3"),
        ({"Itinerary!E3": -5}, "Itinerary!E3"),
        ({"Itinerary!N4": 9}, "Itinerary!N4"),
        ({"Itinerary!K8": None}, "Itinerary!K8"),
        ({"Itinerary!K8": 0}, "Itinerary!K8"),
        ({"Itinerary!J3": "USD"}, "Itinerary!J3"),
        ({"Checklist!E3": "USD"}, "Checklist!E3"),
        ({"Summary!B3": "Lặn", "Summary!C3": 5}, "Summary!B3"),
        # A price typed as text: 300 or 300 000, so neither
        ({"Itinerary!E3": "300.000"}, "Itinerary!E3"),
        # A formula that no spreadsheet program has computed yet
        ({"Itinerary!E3": "=1000*3"}, "Itinerary!E3"),
        ({"Itinerary!A3": "=DATE(2025,12,20)"}, "Itinerary!A3"),
    ],
)
def test_bad_cell_is_named(cells, where):
    assert any(p.startswith(f"{where}:") for p in problems(cells))


def test_text_price_of_digits_is_a_number():
    trip = read_trip(trip_file({"Itinerary!E3": "1200000"}))
    assert total(trip) == 3_400_000


def test_all_problems_are_reported_together():
    found = problems({"Checklist!L4": "tháng 12", "Checklist!L8": "Lặn"})
    assert [p.split(":")[0] for p in found] == ["Checklist!L4", "Checklist!L8"]


def test_not_a_workbook_is_an_error():
    empty_zip = BytesIO()
    zipfile.ZipFile(empty_zip, "w").close()
    for content in (b"hello", empty_zip.getvalue()):
        with pytest.raises(TripFileError):
            read_trip(content)


def test_place_column_wins_over_the_brackets():
    found = visit(read_trip(trip_file({"Itinerary!L4": "Bãi Kỳ Co"})))
    assert (found.label, found.place) == ("Tắm biển (Kỳ Co)", "Bãi Kỳ Co")


def test_category_and_rating_columns_are_read():
    cells = {"Itinerary!M4": "Thăm quan", "Itinerary!N4": 5}
    props = visit(read_trip(trip_file(cells))).props
    assert (props["category"], props["rating"]) == ("sightseeing", 5)


def test_unknown_group_is_dropped_with_a_warning():
    trip = read_trip(trip_file({"Checklist!L7": "Anh Nam và chị Lan"}))
    assert "group" not in trip.props
    assert any(w.startswith("Checklist!L7:") for w in trip.warnings)


def test_time_cells_read_as_hours_and_minutes():
    assert visit(read_trip(trip_file({"Itinerary!B4": time(15, 5)}))).props["time"] == "15:05"


def test_personal_details_are_removed():
    note = (
        "Hỏi an@mail.com, +84 905 123 456, https://zalo.me/x, fb.com/an, "
        "giá 1.250.000 VND lúc 08:00-09:30 ngày 09-12-2025 08:00"
    )
    trip = read_trip(trip_file({"Itinerary!G4": note}))
    text = visit(trip).props["note"]
    assert not any(s in text for s in ("mail.com", "905", "zalo", "fb.com"))
    assert all(s in text for s in ("1.250.000 VND", "08:00-09:30", "09-12-2025"))
    assert "0905" not in trip.props["tips"] and "giữ bàn" in trip.props["tips"]


def test_personal_details_in_names_are_removed():
    trip = read_trip(trip_file({"Itinerary!C4": "Thuê xe 0905.123.456 (Kỳ Co)"}))
    assert visit(trip).label == "Thuê xe"


@pytest.mark.parametrize(
    ("plan", "request_"),
    [(dalat_plan(), dalat_request()), (bangkok_plan(), bangkok_request())],
    ids=["dalat", "bangkok"],
)
def test_reads_a_file_the_app_just_exported(plan, request_):
    trip = read_trip(export_plan(TEMPLATE, plan, request_))
    cost = float(total_cost_vnd(plan, request_.travelers))
    assert total(trip) == pytest.approx(cost, abs=1)
    assert trip.destination == request_.destination.name


def test_a_new_property_with_a_cell_needs_no_reader_change(monkeypatch):
    trip_node = ontology.NODES["Trip"]
    stay = Prop("text", {"vi": "Chỗ nghỉ", "en": "Stay"}, "Checklist!L12")
    node = replace(trip_node, props={**trip_node.props, "stay": stay})
    monkeypatch.setitem(ontology.NODES, "Trip", node)
    trip = read_trip(trip_file({"Checklist!L12": "Nhà nghỉ A"}))
    assert trip.props["stay"] == "Nhà nghỉ A"


# The note of the base visit once this text is read
def note_of(text: Any) -> str | None:
    return visit(read_trip(trip_file({"Itinerary!G4": text}))).props.get("note")


@pytest.mark.parametrize(
    "phone",
    [
        "(0256) 3822 123",
        "(0256)3822123",
        "(+84) 905 123 456",
        "+84 (0)905 123 456",
        "+84(905)123456",
        "84905123456",
        "0905 - 123 - 456",
        "0905  123 456",
        "0905/123/456",
        "09.05.12.34.56",
        "0905123456,0912345678",
        "+66 2 123 4567",
    ],
)
def test_phone_formats_are_removed(phone):
    text = note_of(f"Gọi {phone} nhé") or ""
    assert not any(c.isdigit() for c in text) and text.startswith("Gọi")


# Excel drops the zero of a phone number typed alone
def test_phone_stored_as_a_number_is_removed():
    assert note_of(905123456) is None


@pytest.mark.parametrize(
    "text",
    [
        "Xe TP.HCM/Vũng Tàu",
        "Phụ thu +10.000.000 VND",
        "phát sinh +12.500.000đ",
        "05.06.25-07.06.25",
        "từ 01/02/2025 - 05/02/2025",
        "0800-0930 5 người",
        "0-10.000.000 VND",
        "1.020.000.000 VND",
        "05/06/2025 08:00",
    ],
)
def test_prices_dates_and_places_are_kept(text):
    assert note_of(text) == text


def test_what_was_removed_is_reported():
    trip = read_trip(trip_file())
    assert any(w.startswith("Checklist!L15:") and "0905 123 456" in w for w in trip.warnings)


def test_rows_below_the_template_are_counted():
    more = {"Checklist!B32": "Quà", "Checklist!C32": 700_000}
    assert total(read_trip(trip_file(more))) == (1_700_000 + 700_000) * 2
    paid = {"Summary!A103": "Quà", "Summary!C103": 900_000}
    assert total(read_trip(trip_file(paid))) == 900_000


# Column D is the group's price; the template computes it from column C unless someone types it
def test_group_price_typed_in_the_checklist_is_counted():
    trip = read_trip(trip_file({"Checklist!B4": "Khách sạn", "Checklist!D4": 2_000_000}))
    assert total(trip) == 3_400_000 + 2_000_000


@pytest.mark.parametrize(
    ("cells", "where"),
    [
        ({"Checklist!L10": 9_999_999}, "Checklist!L10"),
        ({"Summary!C3": 5_000, "Summary!A3": "Vé", "Summary!G3": 7_000}, "Summary!G3"),
    ],
)
def test_a_total_that_differs_from_the_file_is_a_warning(cells, where):
    assert any(w.startswith(f"{where}:") for w in read_trip(trip_file(cells)).warnings)


def test_a_total_that_agrees_with_the_file_is_silent():
    warnings = read_trip(trip_file({"Checklist!L10": 3_400_000})).warnings
    assert not any("L10" in w for w in warnings)


# The base file after a row was inserted in a sheet, with every cell from there one row lower
def with_inserted_row(sheet: str, at: int, cells: dict[str, Any] | None = None) -> bytes:
    wb = load_workbook(BytesIO(trip_file(cells)))
    wb[sheet].insert_rows(at)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_labelled_cells_are_found_after_a_row_is_inserted():
    cells = {"Checklist!L14": "20-25°C", "Checklist!L13": "Booking.com"}
    trip = read_trip(with_inserted_row("Checklist", 11, cells))
    assert trip.props["weather"] == "20-25°C" and "giữ bàn" in trip.props["tips"]


def test_currency_and_travelers_are_found_after_a_row_is_inserted():
    cells = {"Itinerary!J4": "THB", "Itinerary!K4": 720.5, "Itinerary!E3": 100}
    trip = read_trip(with_inserted_row("Itinerary", 4, cells))
    assert trip.props["travelers"] == 2
    assert total(trip) == (100 * 720.5 + 500_000) * 2


def test_a_missing_label_is_an_error():
    assert any(p.startswith("Checklist!L2:") for p in problems({"Checklist!K2": "Ghi chú"}))


def test_category_column_decides_the_cost_category():
    trip = read_trip(trip_file({"Itinerary!E5": 300_000, "Itinerary!M5": "Ăn uống"}))
    assert [e["category"] for e in expenses(trip)] == ["transport", "food", "food"]


def test_origin_uses_the_kept_name():
    assert read_trip(trip_file({"Checklist!L3": "TP.HCM"})).props["origin"] == "Hồ Chí Minh"


# Typing "8-9" makes Excel store a date
def test_a_date_in_the_time_column_is_left_out_with_a_warning():
    trip = read_trip(trip_file({"Itinerary!B4": datetime(2025, 9, 8)}))
    assert "time" not in visit(trip).props
    assert any(w.startswith("Itinerary!B4:") for w in trip.warnings)


def test_a_row_with_only_a_place_is_reported():
    trip = read_trip(trip_file({"Itinerary!L6": "Eo Gió", "Itinerary!N6": 5}))
    assert any(w.startswith("Itinerary!C6:") for w in trip.warnings)


def test_a_damaged_workbook_is_an_error():
    content = bytearray(trip_file())
    with zipfile.ZipFile(BytesIO(bytes(content))) as archive:
        entry = archive.getinfo("xl/worksheets/sheet1.xml")
    start = entry.header_offset + 30 + len(entry.filename) + 5
    content[start : start + 40] = b"\xff" * 40
    with pytest.raises(TripFileError):
        read_trip(bytes(content))


def test_an_absurd_price_is_an_error():
    assert any(p.startswith("Itinerary!E3:") for p in problems({"Itinerary!E3": 1e30}))


# A formula Excel has computed as "" is an empty cell
def test_a_formula_with_an_empty_result_is_blank():
    source = BytesIO(trip_file({"Itinerary!E5": '=IF(B5="","",1)'}))
    out = BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            data = old.read(name)
            if name == "xl/worksheets/sheet1.xml":
                data, n = re.subn(
                    rb'<c r="E5"([^>]*)><f>(.*?)</f><v ?/?>(</v>)?</c>',
                    rb'<c r="E5"\1 t="str"><f>\2</f><v></v></c>',
                    data,
                )
                assert n == 1
            new.writestr(name, data)
    assert total(read_trip(out.getvalue())) == 3_400_000


def test_a_zero_in_summary_does_not_replace_the_plan():
    trip = read_trip(trip_file({"Summary!A3": "Vé", "Summary!C3": 0}))
    assert total(trip) == 3_400_000


def test_the_first_rate_of_a_currency_counts():
    cells = {
        "Itinerary!J4": "THB",
        "Itinerary!K4": 700,
        "Itinerary!J5": "THB",
        "Itinerary!K5": 800,
        "Itinerary!E3": 100,
    }
    assert total(read_trip(trip_file(cells))) == (100 * 700 + 500_000) * 2
