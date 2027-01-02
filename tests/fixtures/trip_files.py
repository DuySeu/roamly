"""Excel files of real trips: the app's template with cells filled in."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook  # type: ignore[import-untyped]

TEMPLATE = Path(__file__).parents[2] / "data" / "trip-template.xlsx"
# Two people from Hà Nội to Quy Nhơn: a flight, a beach with its place, a dinner without one
BASE: Mapping[str, Any] = {
    "Itinerary!K8": 2,
    "Itinerary!A3": date(2025, 12, 20),
    "Itinerary!B3": "08:00-09:30",
    "Itinerary!C3": "Bay Hà Nội → Quy Nhơn",
    "Itinerary!D3": "Máy bay",
    "Itinerary!E3": 1_200_000,
    "Itinerary!B4": "15:00",
    "Itinerary!C4": "Tắm biển (Kỳ Co)",
    "Itinerary!A5": date(2025, 12, 21),
    "Itinerary!C5": "Ăn hải sản",
    "Checklist!A3": "☐",
    "Checklist!B3": "Ăn uống",
    "Checklist!C3": 500_000,
    "Checklist!E3": "VND",
    "Checklist!L2": "Quy Nhơn",
    "Checklist!L3": "Hà Nội",
    "Checklist!L4": "20/12/2025 - 22/12/2025",
    "Checklist!L7": "Cặp đôi",
    "Checklist!L8": "Nghỉ dưỡng, Ẩm thực",
    "Checklist!L9": 3_000_000,
    "Checklist!L15": "• Gọi 0905 123 456 để giữ bàn",
}


# The base trip with these cells laid over it ("Itinerary!E3": value); None clears a cell
def trip_file(cells: Mapping[str, Any] | None = None) -> bytes:
    wb = load_workbook(TEMPLATE)
    for ref, value in {**BASE, **(cells or {})}.items():
        sheet, cell = ref.split("!")
        wb[sheet][cell] = value
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
