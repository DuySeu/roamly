"""Replace the stored collection of real trips with the Excel files of a folder.

Run from the repo root: PYTHONPATH=src uv run python scripts/import_trips.py <folder> [--check]
--check only prints the report. Without it everything stored is replaced, so the folder must hold
every trip; one bad file and nothing is written. DB_* says which database (the environment or .env).
"""

from __future__ import annotations

import argparse
import functools
import io
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
import psycopg

from core.config import config
from core.exceptions import ResearchFailed
from core.settings import load_db_settings
from db.repositories.ontology import replace_all
from domain.ontology import NODES
from domain.trip_graph import Graph, Location, ParsedTrip, build_graph, trip_key
from research.cache import Cache, MemoryCache
from research.places import Place, search_places
from utils.xlsx_reader import TripFileError, read_trip

HOME_COUNTRY = "VN"
# Excel's own lock files for the workbooks that are open
LOCK_PREFIX = "~$"
# Text properties whose values code chooses, so they need no reading
CODED_TEXTS = {"category", "kind", "currency"}

# Where a destination is, None when the geocoder does not know it
Locate = Callable[[str], Place | None]


# The folder cannot be imported; each problem starts with its file
class ImportRefused(Exception):
    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


# Read every file of the folder into one graph and a report to look through before importing
def load_graph(folder: Path, locate: Locate) -> tuple[Graph, str]:
    if not folder.is_dir():
        raise ImportRefused([f"{folder}: no such folder"])
    entries = sorted(p for p in folder.iterdir() if not p.name.startswith(LOCK_PREFIX))
    files = [p for p in entries if p.is_file() and p.suffix.lower() == ".xlsx"]
    if not files:
        raise ImportRefused([f"{folder}: no .xlsx file here"])

    problems: list[str] = []
    trips: dict[str, ParsedTrip] = {}
    names: dict[str, str] = {}
    for path in files:
        try:
            trip = read_trip(path.read_bytes())
        except TripFileError as exc:
            problems += [f"{path.name}: {problem}" for problem in exc.problems]
            continue
        except OSError as exc:
            problems.append(f"{path.name}: cannot be read: {exc}")
            continue
        first = names.setdefault(trip_key(trip), path.name)
        if first != path.name:
            problems.append(f"{path.name}: the same trip as {first}")
        trips[path.name] = trip

    # Look every destination up once, whatever the number of trips to it
    places: dict[str, Place] = {}
    failures: dict[str, str] = {}
    for name in dict.fromkeys(t.destination for t in trips.values()):
        try:
            place = locate(name)
        except ResearchFailed as exc:
            failures[name] = str(exc)
            continue
        if place is None:
            failures[name] = "no such place; correct the name or add it to ALIASES"
        else:
            places[name] = place
    problems += [
        f"{file}: Checklist!L2: {trip.destination}: {failures[trip.destination]}"
        for file, trip in trips.items()
        if trip.destination in failures
    ]
    if problems:
        raise ImportRefused(problems)

    locations = {name: Location(p.country_code, p.lat, p.lon) for name, p in places.items()}
    graph = build_graph(tuple(trips.values()), locations)
    skipped = [p.name for p in entries if p not in files]
    return graph, _report(graph, trips, places, skipped)


# The first hit: the geocoder ranks by size, and an exact name can be a hamlet elsewhere
def geocode(client: httpx.Client, cache: Cache, name: str) -> Place | None:
    return next(iter(search_places(client, cache, name, "vi")), None)


# The database DB_* points at
def conninfo() -> str:
    return load_db_settings(config.ENV).conninfo()


# Run the command; 0 when it did what was asked, 1 when the folder was refused
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import the Excel files of real trips.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true", help="print the report, write nothing")
    args = parser.parse_args(argv)
    # A Windows console is not UTF-8 by default and fails on Vietnamese
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    # openpyxl warns about the parts of a workbook it does not keep; nothing is saved here
    warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

    try:
        with httpx.Client() as client:
            graph, report = load_graph(
                args.folder, functools.partial(geocode, client, MemoryCache())
            )
    except ImportRefused as exc:
        print("Nothing was imported:")
        print("\n".join(f"  {problem}" for problem in exc.problems))
        return 1
    print(report)
    if args.check:
        print("\nCheck only: nothing was written.")
        return 0
    try:
        with psycopg.connect(conninfo()) as conn:
            replace_all(conn, graph)
            target = f"{conn.info.dbname} on {conn.info.host}"
    except psycopg.errors.UndefinedTable:
        print("\nNothing was imported: run scripts/migrate.py first, the tables are missing.")
        return 1
    except psycopg.Error as exc:
        print(f"\nNothing was imported: {exc}")
        return 1
    print(f"\nImported into {target}.")
    return 0


# What was read: counts, where each destination is, warnings, and every free text, to be checked
# for names of people, which code cannot find
def _report(
    graph: Graph, trips: dict[str, ParsedTrip], places: dict[str, Place], skipped: Sequence[str]
) -> str:
    lines = ["Nodes"]
    lines += [
        f"  {type_}: {n}" for type_, n in sorted(Counter(n.type for n in graph.nodes).items())
    ]
    lines.append("\nDestinations (is this the right place?)")
    for name, p in places.items():
        lines.append(f"  {name} -> {p.name}, {p.admin1}, {p.country_code} ({p.lat}, {p.lon})")

    lines.append("\nWarnings")
    found = [f"  {name}: not read, only .xlsx files directly in the folder are" for name in skipped]
    for file, trip in trips.items():
        found += [f"  {file}: {warning}" for warning in trip.warnings]
        country = places[trip.destination].country_code
        if country != HOME_COUNTRY and not trip.has_foreign_currency:
            found.append(
                f"  {file}: Checklist!L2: matched in {country}, but the file has no foreign currency"
            )
    lines += found or ["  none"]

    lines.append("\nTexts everyone will be able to read (any names of people?)")
    for file, trip in trips.items():
        lines.append(f"  {file}")
        lines += [f"    {k}: {v}" for k, v in trip.props.items() if isinstance(v, str)]
        for row in trip.rows:
            texts = [
                f"{name}: {row.props[name]}"
                for name, prop in NODES[row.type].props.items()
                if prop.type == "text" and name not in CODED_TEXTS and name in row.props
            ]
            texts += [f"place: {row.place}"] if row.place else []
            lines.append(f"    {row.ref}: {' | '.join(texts)}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
