"""Clean and compare text a visitor typed."""

from __future__ import annotations

import unicodedata

# Control characters kept in free text: line breaks and tabs from a textarea
KEPT_CONTROLS = {"\n", "\t"}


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


# Text for matching place names: no accents (đ as d), lower case, single spaces
def fold_place(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).casefold().split())
