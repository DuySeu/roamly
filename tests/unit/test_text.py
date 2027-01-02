from __future__ import annotations

import pytest

from utils.text import clean_text, fold_place, place_key


def test_clean_text_keeps_line_breaks_and_drops_other_controls():
    assert clean_text(" a\tb\nc\x07 ", 10) == "a\tb\nc"


def test_fold_place_drops_accents_and_case():
    assert fold_place("  Đà   Nẵng ") == "da nang"


# The geocoder writes some Vietnamese names with the Icelandic eth
def test_fold_place_reads_eth_as_d():
    assert fold_place("\u00d0à Lạt") == "da lat"


@pytest.mark.parametrize(
    "text",
    [
        "Hà Nội",
        "Hanoi",
        "TP. Hà Nội",
        "TP Hà Nội",
        "Thành phố Hà Nội",
        "Ha Noi City",
        "Hà Nội, Việt Nam",
    ],
)
def test_place_key_joins_spellings(text):
    assert place_key(text) == "hanoi"
