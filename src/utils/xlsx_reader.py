"""Read the Excel file of a real trip, filled in on the app's template, into a ParsedTrip.

Every problem of a file is collected and raised at once, each with its cell. Values come from the
cells themselves, and totals are never read: a file the app just exported has no computed formulas."""

from __future__ import annotations

import re
import zlib
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from typing import Any, Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook  # type: ignore[import-untyped]
from openpyxl.utils.exceptions import InvalidFileException  # type: ignore[import-untyped]

from domain.currency import HOME_CURRENCY
from domain.ontology import CATEGORY_CHOICES, NODES, SHEETS, Prop, canonical
from domain.trip_graph import ParsedTrip, TripRow
from domain.trip_request import MAX_TRIP_DAYS, STYLE_LABELS
from utils.text import clean_text, fold_place, place_key
from utils.xlsx_exporter import LABELS_EN

FIRST_ROW = 3
CELL_MAX_LEN = 32_767
MAX_AMOUNT = Decimal(10) ** 15
MIN_RATING, MAX_RATING = 1, 5
# Totals of the file and the reader may differ by rounding, in VND
TOTAL_TOLERANCE = 1

# The label next to each cell of the two information tables, one column to its left. A row inserted
# in Excel moves the cell and its label together, so the label says where the cell is now
LABELS: Mapping[str, str] = {
    "Itinerary!K2": "Tiền tệ",
    "Itinerary!K8": "Số người",
    "Checklist!L2": "Điểm đến",
    "Checklist!L3": "Xuất phát",
    "Checklist!L4": "Ngày đi/về",
    "Checklist!L5": "Số đêm",
    "Checklist!L7": "Nhóm",
    "Checklist!L8": "Phong cách",
    "Checklist!L9": "Budget/người",
    "Checklist!L10": "Tổng chi phí dự kiến",
    "Checklist!L12": "Chỗ nghỉ",
    "Checklist!L13": "Link đặt phòng",
    "Checklist!L14": "Thời tiết",
    "Checklist!L15": "Lưu ý",
}
LABEL_COLUMNS = {"Itinerary": "J", "Checklist": "K"}

DATE_RANGE = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})\s*[-–—]\s*(\d{1,2}/\d{1,2}/\d{4})")
DAY_MONTH = re.compile(r"(\d{1,2})/(\d{1,2})(?:/\d{4})?")
LAST_BRACKETS = re.compile(r"\s*\(([^()]+)\)\s*$")
# What people write between the digits of a phone number
GAP = r"[\s.()/-]{0,3}"
# Emails, links and phone numbers are the "personal" group. The other alternatives are prices, dates
# and times that look like a phone number; matching them first keeps them
PERSONAL = re.compile(
    rf"""
    (?P<personal>
        [\w.+-]+@[\w-]+(?:\.[\w-]+)+
      | (?:https?://|www\.)\S+
      | \b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|vn|me|io|gl|ly|co|app|info|page|link)/\S+
      | (?<!\d)\(?(?:\+|00)?84{GAP}0?{GAP}(?:[35789](?:{GAP}\d){{8}}|2(?:{GAP}\d){{8,9}})(?!\d)
    )
  | \+?(?<!\d)[1-9]\d{{0,2}}(?:[.,]\d{{3}})*[.,]000(?!\d)
  | (?<![\d+])[1-9]\d{{0,2}}(?:[.,]\d{{3}})+(?!\d)
  | (?<!\d)(?:0?[1-9]|[12]\d|3[01])(?P<sep>[./-])(?:0?[1-9]|1[0-2])(?P=sep)(?:20)?\d\d(?!\d|(?P=sep)\d)
  | (?<!\d)(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])(?!/?\d)
  | (?<!\d)(?:[01]\d|2[0-3])[0-5]\d-(?:[01]\d|2[0-3])[0-5]\d(?![\d.-])
  | (?P<phone>
        (?<!\d)\(?0(?:[35789](?:{GAP}\d){{8}}|2(?:{GAP}\d){{8,9}})(?!\d)
      | \+\d{{1,3}}(?:{GAP}\d){{6,12}}(?!\d)
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
# A phone number typed alone in a cell, which Excel stores as a number without its first 0
BARE_PHONE = re.compile(r"[35789]\d{8}")


# A file that cannot be imported; each problem starts with its cell, such as "Checklist!L4: ..."
class TripFileError(Exception):
    def __init__(self, problems: tuple[str, ...]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# Read one file; raises TripFileError with everything that is wrong in it
def read_trip(content: bytes) -> ParsedTrip:
    return _Reader(content).read()


# The two views of one workbook and what was found wrong while reading it
class _Reader:
    def __init__(self, content: bytes) -> None:
        try:
            self._typed = load_workbook(BytesIO(content))
            self._saved = load_workbook(BytesIO(content), data_only=True)
        except (
            BadZipFile, zlib.error, InvalidFileException, KeyError, OSError, ParseError, TypeError, ValueError,
        ) as exc:  # fmt: skip
            raise TripFileError((f"not a readable .xlsx file: {exc}",)) from exc
        missing = [name for name in SHEETS if name not in self._typed.sheetnames]
        if missing:
            raise TripFileError((f"no sheet named {', '.join(missing)}",))
        self._problems: list[str] = []
        self._warnings: list[str] = []

    def read(self) -> ParsedTrip:
        ref = self._at("Checklist!L2")
        destination = self._text(ref)
        if destination is None:
            self._problem(ref, "the destination is empty")
        period = self._period()
        props = self._props("Trip", None)
        if "origin" in props:
            props["origin"] = canonical("Destination", props["origin"])
        travelers = props.get("travelers")
        if travelers == 0:
            self._problem(self._at("Itinerary!K8"), "there must be at least one traveler")
        rates = self._rates()
        shared = self._shared()
        steps, planned = self._itinerary(period, rates, travelers or 1)
        planned += self._checklist(rates, travelers or 1)
        actual = self._summary(rates)
        self._compare_total(*(("Summary!G3", actual) if actual else ("Checklist!L10", planned)))

        if self._problems or destination is None or period is None:
            raise TripFileError(tuple(dict.fromkeys(self._problems)))
        start, end = period
        dates = {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "days": (end - start).days + 1,
        }
        return ParsedTrip(
            destination=canonical("Destination", destination),
            start=start,
            end=end,
            has_foreign_currency=len(rates) > 1,
            props={**dates, **props},
            shared=shared,
            rows=(*steps, *(actual or planned)),
            warnings=tuple(dict.fromkeys(self._warnings)),
        )

    def _problem(self, ref: str, message: str) -> None:
        self._problems.append(f"{ref}: {message}")

    def _warn(self, ref: str, message: str) -> None:
        self._warnings.append(f"{ref}: {message}")

    # Where a labelled cell is now; a cell without a label, or whose label is gone, stays in place
    def _find(self, ref: str) -> tuple[str, bool]:
        label = LABELS.get(ref)
        if label is None:
            return ref, True
        sheet, name = ref.split("!")
        wanted = {fold_place(label), fold_place(LABELS_EN.get(label, label))}
        for cell in self._typed[sheet][LABEL_COLUMNS[sheet]]:
            if isinstance(cell.value, str) and fold_place(cell.value) in wanted:
                return f"{sheet}!{name.rstrip('0123456789')}{cell.row}", True
        return ref, False

    # The same, for a cell the import needs: a missing label is a problem
    def _at(self, ref: str) -> str:
        found, is_there = self._find(ref)
        if not is_there:
            column = LABEL_COLUMNS[ref.split("!")[0]]
            self._problem(ref, f"the label {LABELS[ref]!r} is missing from column {column}")
        return found

    # What a cell holds, None when blank; a formula gives the value Excel saved with it
    def _value(self, ref: str) -> Any:
        sheet, name = ref.split("!")
        cell = self._typed[sheet][name]
        if cell.data_type == "f":
            cell = self._saved[sheet][name]
            # A formula whose result is "" is saved as text without a value
            if cell.value is None and cell.data_type == "n":
                self._problem(
                    ref, "the formula has no saved result; open the file in Excel and save it"
                )
        if cell.data_type == "e":
            self._problem(ref, f"the cell shows an error, {cell.value}")
            return None
        value = cell.value
        return (value.strip() or None) if isinstance(value, str) else value

    # A cell as text without personal details, which are listed as warnings; None when nothing is left
    def _text(self, ref: str) -> str | None:
        value = self._value(ref)
        if value is None:
            return None
        text = clean_text(str(value), CELL_MAX_LEN)
        removed = [text] if BARE_PHONE.fullmatch(text) else []

        def keep(match: re.Match[str]) -> str:
            if match["personal"] is None and match["phone"] is None:
                return match[0]
            removed.append(match[0])
            return ""

        kept = "" if removed else PERSONAL.sub(keep, text)
        if removed:
            self._warn(ref, f"removed as a phone number, email or link: {', '.join(removed)}")
        return re.sub(r"[ \t]{2,}", " ", kept).strip() or None

    # A cell as an amount: a number, or text of digits only ("300.000" could be 300 or 300000)
    def _number(self, ref: str) -> Decimal | None:
        value = self._value(ref)
        if value is None:
            return None
        is_number = isinstance(value, int | float) and not isinstance(value, bool)
        if is_number or (isinstance(value, str) and value.isdecimal()):
            number = Decimal(str(value))
            if number.is_finite() and 0 <= number < MAX_AMOUNT:
                return number
        self._problem(ref, f"{value!r} is not a number of 0 or more, written with digits only")
        return None

    # Warn when the total Excel saved is not the one read, whatever the reason
    def _compare_total(self, ref: str, costs: Sequence[TripRow]) -> None:
        ref, _ = self._find(ref)
        sheet, name = ref.split("!")
        shown = self._saved[sheet][name].value
        total = sum(row.props["amount_vnd"] for row in costs)
        if isinstance(shown, int | float) and abs(shown - total) > TOTAL_TOLERANCE:
            self._warn(
                ref, f"the file shows a total of {shown:,.0f} VND, but {total:,.0f} was read"
            )

    # The first and last day, from "d/m/yyyy - d/m/yyyy"
    def _period(self) -> tuple[date, date] | None:
        ref = self._at("Checklist!L4")
        match = DATE_RANGE.fullmatch(str(self._value(ref) or ""))
        try:
            if match is None:
                raise ValueError
            start, end = (datetime.strptime(text, "%d/%m/%Y").date() for text in match.groups())
        except ValueError:
            self._problem(ref, "write the dates as dd/mm/yyyy - dd/mm/yyyy")
            return None
        if end < start:
            self._problem(ref, "the trip ends before it starts")
            return None
        if (end - start).days >= MAX_TRIP_DAYS:
            self._warn(ref, f"the trip is {(end - start).days + 1} days long; check the years")
        return start, end

    # The day of the trip a date cell means. Only its day and month count: Excel stores the year
    # of typing when "20/12" is typed
    def _day(self, ref: str, value: Any, period: tuple[date, date]) -> date | None:
        if isinstance(value, date):
            day_month = (value.day, value.month)
        else:
            match = DAY_MONTH.fullmatch(str(value))
            day_month = (int(match[1]), int(match[2])) if match else (0, 0)
        start, end = period
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            if (day.day, day.month) == day_month:
                return day
        self._problem(ref, f"{value} is not a day between {start:%d/%m/%Y} and {end:%d/%m/%Y}")
        return None

    # The properties of a node that have a cell, blank ones left out; row picks the row of a column
    def _props(
        self, node: Literal["Trip", "Visit", "Leg", "Expense"], row: int | None
    ) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for name, prop in NODES[node].props.items():
            if prop.cell is None:
                continue
            ref = self._at(prop.cell) if row is None else f"{prop.cell}{row}"
            value = self._prop(ref, prop)
            if value is not None:
                found[name] = value
            elif prop.required:
                self._problem(ref, f"{prop.label['en']} is empty")
        return found

    # One cell as a property's type
    def _prop(self, ref: str, prop: Prop) -> Any:
        if prop.type == "text":
            text = self._text(ref)
            if text is None or prop.choices is None:
                return text
            if fold_place(text) not in prop.choices:
                self._warn(ref, f"{text!r} is not one of the known values, left out")
            return prop.choices.get(fold_place(text))
        if prop.type == "date":
            value = self._value(ref)
            if value is None or isinstance(value, date):
                return None if value is None else value.strftime("%Y-%m-%d")
            self._problem(ref, f"{value!r} is not a date")
            return None
        number = self._number(ref)
        if number is None:
            return None
        if prop.type == "integer" and number != number.to_integral_value():
            self._problem(ref, f"{number} is not a whole number")
            return None
        return _json(number)

    # The nodes named in one cell of the file, such as the travel styles
    def _shared(self) -> dict[str, tuple[tuple[str, str], ...]]:
        found: dict[str, tuple[tuple[str, str], ...]] = {}
        for name, node in NODES.items():
            if node.cell is None:
                continue
            ref = self._at(node.cell)
            keys: dict[str, str] = {}
            for text in filter(None, (t.strip() for t in (self._text(ref) or "").split(","))):
                key = fold_place(text)
                if node.choices is not None:
                    if key not in node.choices:
                        self._problem(ref, f"{text!r} is not a known {node.label['en']}")
                        continue
                    key = node.choices[key]
                label = STYLE_LABELS["vi"][key] if name == "Style" else text  # type: ignore[index]
                keys.setdefault(key, label)
            found[name] = tuple(keys.items())
        return found

    # VND per unit of each currency in the file's own table, which ends above the traveler count.
    # VND comes first, then the currency of the Itinerary prices
    def _rates(self) -> dict[str, Decimal]:
        first = _row_of(self._at("Itinerary!K2")) + 1
        home = str(self._value(f"Itinerary!J{first}") or HOME_CURRENCY).upper()
        if home != HOME_CURRENCY:
            self._problem(f"Itinerary!J{first}", f"the first currency must be {HOME_CURRENCY}")
        rates = {HOME_CURRENCY: Decimal(1)}
        for row in range(first + 1, _row_of(self._at("Itinerary!K8"))):
            code = self._value(f"Itinerary!J{row}")
            if code is None:
                continue
            rate = self._number(f"Itinerary!K{row}")
            if not rate:
                self._problem(f"Itinerary!K{row}", f"{code} has no exchange rate")
                continue
            # Excel's own lookup takes the first of two equal codes
            rates.setdefault(str(code).upper(), rate)
        return rates

    # The currency in a cell, VND when blank; None when the file has no rate for it
    def _currency(self, ref: str, rates: Mapping[str, Decimal]) -> str | None:
        code = str(self._value(ref) or HOME_CURRENCY).upper()
        if code in rates:
            return code
        self._problem(ref, f"{code} has no exchange rate in Itinerary!J3:K6")
        return None

    # The visits and legs, and the planned transport cost of their price column
    def _itinerary(
        self, period: tuple[date, date] | None, rates: Mapping[str, Decimal], travelers: int
    ) -> tuple[list[TripRow], list[TripRow]]:
        steps: list[TripRow] = []
        costs: list[TripRow] = []
        currency, rate = list(rates.items())[:2][-1]
        day: date | None = None
        has_day = False
        for row in range(FIRST_ROW, self._typed["Itinerary"].max_row + 1):
            at = f"Itinerary!{{}}{row}".format
            typed_day = self._value(at("A"))
            if typed_day is not None:
                has_day = True
                day = self._day(at("A"), typed_day, period) if period else None
            price = self._number(at("E"))
            title = self._text(at("C"))
            if title is None:
                if price:
                    self._problem(at("E"), "a price without a name in column C")
                elif any(self._value(at(column)) is not None for column in "BDGLMN"):
                    self._warn(at("C"), "a row without a name, left out")
                continue
            if not has_day:
                self._problem(at("A"), "no date on this row or above it")
                has_day = True

            is_leg = self._value(at("D")) is not None
            props = self._props("Leg" if is_leg else "Visit", row)
            props["date"] = day.isoformat() if day else ""
            hours = self._value(at("B"))
            if isinstance(hours, time):
                props["time"] = f"{hours:%H:%M}"
            elif isinstance(hours, str):
                if text := self._text(at("B")):
                    props["time"] = text
            elif hours is not None:
                self._warn(at("B"), f"{hours} is not a time, left out")
            place = None
            if is_leg:
                if price:
                    props["price_per_person"] = _json(price * rate)
            else:
                rating = props.get("rating")
                if rating is not None and not MIN_RATING <= rating <= MAX_RATING:
                    self._problem(at("N"), f"the rating must be {MIN_RATING} to {MAX_RATING}")
                title, place = self._place(at, title)
            props["name"] = title
            steps.append(
                TripRow("Leg" if is_leg else "Visit", f"Itinerary!{row}", title, props, place)
            )
            if price:
                costs.append(
                    _expense(
                        at(""),
                        title,
                        props.get("category", "transport"),
                        "planned",
                        price * travelers,
                        currency,
                        rate,
                    )
                )
        return steps, costs

    # A visit's name and place: the place column, else the last brackets of the name
    def _place(self, at: Any, title: str) -> tuple[str, str | None]:
        place = self._text(at("L"))
        if place is None and (match := LAST_BRACKETS.search(title)):
            place = match[1].strip()
            title = title[: match.start()].strip() or place
        if place is None or not place_key(place):
            self._warn(at("C"), f"no place found in {title!r}")
            return title, None
        return title, place

    # The planned costs of the Checklist. Row 2 is the sum of the Itinerary prices, already counted
    def _checklist(self, rates: Mapping[str, Decimal], travelers: int) -> list[TripRow]:
        if self._typed["Checklist"]["C2"].data_type == "n" and self._value("Checklist!C2"):
            self._warn("Checklist!C2", "typed over the sum of the Itinerary prices, left out")
        costs = []
        for row in range(FIRST_ROW, self._typed["Checklist"].max_row + 1):
            price = self._number(f"Checklist!C{row}")
            amount = price * travelers if price else None
            # Column D is the group's price: a formula on C, unless someone typed over it
            if price is None and self._typed["Checklist"][f"D{row}"].data_type != "f":
                amount = self._number(f"Checklist!D{row}")
            if not amount:
                continue
            name = self._text(f"Checklist!B{row}")
            if name is None:
                self._problem(f"Checklist!C{row}", "a price without a name in column B")
                continue
            currency = self._currency(f"Checklist!E{row}", rates)
            if currency is not None:
                category = CATEGORY_CHOICES.get(fold_place(name))
                costs.append(
                    _expense(
                        f"Checklist!{row}",
                        name,
                        category,
                        "planned",
                        amount,
                        currency,
                        rates[currency],
                    )
                )
        return costs

    # What the group really paid
    def _summary(self, rates: Mapping[str, Decimal]) -> list[TripRow]:
        costs = []
        for row in range(FIRST_ROW, self._typed["Summary"].max_row + 1):
            name = self._text(f"Summary!A{row}")
            price = self._number(f"Summary!C{row}")
            if not price:
                if name is not None:
                    self._warn(f"Summary!C{row}", f"{name!r} has no price, left out")
                continue
            label = self._text(f"Summary!B{row}")
            category = CATEGORY_CHOICES.get(fold_place(label)) if label else None
            if label and category is None:
                self._problem(f"Summary!B{row}", f"{label!r} is not a known category")
            currency = self._currency(f"Summary!D{row}", rates)
            if currency is not None:
                ref, title = f"Summary!{row}", name or label or "-"
                more = self._props("Expense", row)
                costs.append(
                    _expense(ref, title, category, "actual", price, currency, rates[currency], more)
                )
        return costs


# The row number of a cell
def _row_of(ref: str) -> int:
    return int(ref.split("!")[1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))


# One cost of the whole group
def _expense(
    ref: str,
    name: str,
    category: str | None,
    kind: Literal["actual", "planned"],
    amount: Decimal,
    currency: str,
    rate: Decimal,
    more: Mapping[str, Any] | None = None,
) -> TripRow:
    props = {
        **(more or {}),
        "name": name,
        "kind": kind,
        "amount": _json(amount),
        "currency": currency,
        "amount_vnd": _json(amount * rate),
    }
    return TripRow("Expense", ref, name, props | ({"category": category} if category else {}))


# A number as JSON holds it, to 2 decimals: a whole one stays whole
def _json(number: Decimal) -> int | float:
    rounded = round(number, 2)
    return int(rounded) if rounded == rounded.to_integral_value() else float(rounded)
