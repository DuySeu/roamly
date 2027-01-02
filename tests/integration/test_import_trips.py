from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest

from db.repositories.ontology import count_by_type, replace_all
from research.places import Place
from scripts import import_trips
from scripts.import_trips import ImportRefused, load_graph, main
from tests.fixtures.trip_files import trip_file

QUY_NHON = Place("Quy Nhơn", "Gia Lai", "VN", 13.77, 109.22)
HUE = {"Checklist!L2": "Huế"}


def found(name: str) -> Place | None:
    return QUY_NHON


def write(folder: Path, name: str, cells: dict[str, Any] | None = None) -> None:
    (folder / name).write_bytes(trip_file(cells))


def refused(folder: Path, locate: import_trips.Locate = found) -> str:
    with pytest.raises(ImportRefused) as error:
        load_graph(folder, locate)
    return "\n".join(error.value.problems)


# Excel keeps "~$name.xlsx" next to a workbook that is open
def test_excel_lock_files_are_skipped(tmp_path):
    write(tmp_path, "a.xlsx")
    (tmp_path / "~$a.xlsx").write_bytes(b"lock")
    graph, _ = load_graph(tmp_path, found)
    assert len([n for n in graph.nodes if n.type == "Trip"]) == 1


def test_empty_folder_is_refused(tmp_path):
    assert "no .xlsx file" in refused(tmp_path)


def test_same_trip_twice_is_refused(tmp_path):
    write(tmp_path, "a.xlsx")
    write(tmp_path, "b.xlsx")
    problem = refused(tmp_path)
    assert "a.xlsx" in problem and "b.xlsx" in problem


def test_unknown_destination_is_refused(tmp_path):
    write(tmp_path, "a.xlsx")
    assert "a.xlsx: Checklist!L2:" in refused(tmp_path, lambda name: None)


def test_all_bad_files_are_listed(tmp_path):
    write(tmp_path, "a.xlsx", {"Checklist!L4": "tháng 12"})
    write(tmp_path, "b.xlsx", {"Checklist!L8": "Lặn"})
    problem = refused(tmp_path)
    assert "a.xlsx: Checklist!L4:" in problem and "b.xlsx: Checklist!L8:" in problem


def test_a_destination_is_looked_up_once(tmp_path):
    asked: list[str] = []
    write(tmp_path, "a.xlsx")
    write(tmp_path, "b.xlsx", {"Itinerary!C4": "Lặn (Hòn Khô)"})
    load_graph(tmp_path, lambda name: asked.append(name) or QUY_NHON)  # type: ignore[func-returns-value]
    assert asked == ["Quy Nhơn"]


# No foreign currency in the file, yet the geocoder answers with a place abroad
def test_domestic_looking_trip_matched_abroad_is_flagged(tmp_path):
    write(tmp_path, "a.xlsx")
    _, report = load_graph(tmp_path, lambda name: Place("Sapa", "Gorj", "RO", 45.0, 23.0))
    assert "a.xlsx: Checklist!L2:" in report and "RO" in report


def test_report_lists_matches_and_notes(tmp_path):
    write(tmp_path, "a.xlsx", {"Itinerary!G4": "Đi sớm cho mát"})
    _, report = load_graph(tmp_path, found)
    for text in ("Gia Lai", "13.77", "Đi sớm cho mát", "giữ bàn", "Hà Nội", "Kỳ Co", "Trip: 1"):
        assert text in report
    assert "0905" not in report.split("Texts everyone")[1]


# Names of people can be in any text, not only in notes
def test_report_shows_every_stored_text(tmp_path):
    write(tmp_path, "a.xlsx", {"Itinerary!D3": "Xe anh Nam", "Itinerary!B4": "15h hẹn chị Lan"})
    _, report = load_graph(tmp_path, found)
    assert "Xe anh Nam" in report and "15h hẹn chị Lan" in report


# An import replaces everything, so a trip that is not read is a trip that disappears
def test_files_that_are_not_read_are_named(tmp_path):
    write(tmp_path, "a.xlsx")
    write(tmp_path, "b.xlsm", HUE)
    (tmp_path / "2024").mkdir()
    _, report = load_graph(tmp_path, found)
    assert "b.xlsm" in report and "2024" in report


# Run the command against the test database, with a fixed answer from the geocoder
@pytest.fixture
def command(migrated_db, monkeypatch):
    monkeypatch.setattr(import_trips, "geocode", lambda client, cache, name: found(name))
    monkeypatch.setattr(import_trips, "conninfo", lambda: migrated_db)
    return main


def test_import_stores_the_graph(tmp_path, db_conn, command):
    write(tmp_path, "a.xlsx")
    assert command([str(tmp_path)]) == 0
    first = count_by_type(db_conn)
    assert first["Trip"] == 1 and first["Expense"] == 2
    assert command([str(tmp_path)]) == 0
    assert count_by_type(db_conn) == first


def test_one_bad_file_keeps_the_old_store(tmp_path, db_conn, command, capsys):
    write(tmp_path, "a.xlsx")
    graph, _ = load_graph(tmp_path, found)
    replace_all(db_conn, graph)
    before = count_by_type(db_conn)
    write(tmp_path, "b.xlsx", {**HUE, "Checklist!L4": "tháng 12"})
    assert command([str(tmp_path)]) == 1
    assert count_by_type(db_conn) == before
    assert "b.xlsx: Checklist!L4:" in capsys.readouterr().out


def test_check_does_not_touch_the_database(tmp_path, command, monkeypatch, capsys):
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("--check opened a database connection")

    monkeypatch.setattr(psycopg, "connect", refuse)
    write(tmp_path, "a.xlsx")
    assert command([str(tmp_path), "--check"]) == 0
    assert "Quy Nhơn" in capsys.readouterr().out


def test_database_failure_is_a_message(tmp_path, command, monkeypatch, capsys):
    monkeypatch.setattr(import_trips, "conninfo", lambda: "host=localhost port=1 connect_timeout=2")
    write(tmp_path, "a.xlsx")
    assert command([str(tmp_path)]) == 1
    assert "Nothing was imported" in capsys.readouterr().out


def test_missing_tables_say_to_migrate(tmp_path, command, monkeypatch, capsys):
    def no_table(*args: Any) -> None:
        raise psycopg.errors.UndefinedTable("relation does not exist")

    monkeypatch.setattr(import_trips, "replace_all", no_table)
    write(tmp_path, "a.xlsx")
    assert command([str(tmp_path)]) == 1
    assert "migrate.py" in capsys.readouterr().out
