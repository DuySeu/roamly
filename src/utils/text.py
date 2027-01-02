"""Clean and compare text a visitor typed."""

from __future__ import annotations

import re
import unicodedata

# Control characters kept in free text: line breaks and tabs from a textarea
KEPT_CONTROLS = {"\n", "\t"}
D_LETTERS = str.maketrans("đĐðÐ", "dDdD")
# "City" before or after a folded name, and "Vietnam" after a comma
CITY_WORDS = re.compile(r"^(tp\.\s*|tp\s+|thanh pho\s+)|(\s+city)?(\s*,\s*(viet nam|vietnam|vn))?$")


# NFC-normalize, drop control characters, trim; raise if longer than max_len
def clean_text(value: str, max_len: int) -> str:
    normalized = unicodedata.normalize("NFC", value)
    kept = "".join(
        ch for ch in normalized if ch in KEPT_CONTROLS or unicodedata.category(ch) != "Cc"
    )
    cleaned = kept.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"must be at most {max_len} characters")
    return cleaned


# Text for matching place names: no accents (đ as d, and ð, which some sources write for it),
# lower case, single spaces
def fold_place(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.translate(D_LETTERS))
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).casefold().split())


# One key for every spelling of a place name: "TP. Hà Nội", "Hanoi" and "Ha Noi City" are "hanoi"
def place_key(text: str) -> str:
    return "".join(c for c in CITY_WORDS.sub("", fold_place(text)) if c.isalnum())
