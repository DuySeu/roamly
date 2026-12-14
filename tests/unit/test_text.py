from __future__ import annotations

from utils.text import clean_text, fold_place


def test_clean_text_keeps_line_breaks_and_drops_other_controls():
    assert clean_text(" a\tb\nc\x07 ", 10) == "a\tb\nc"


def test_fold_place_drops_accents_and_case():
    assert fold_place("  Đà   Nẵng ") == "da nang"
