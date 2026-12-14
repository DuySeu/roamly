from __future__ import annotations

from datetime import date

import pytest

from domain.plan_edit import find_day
from tests.fixtures.builders import dalat_plan

PLAN = dalat_plan()


@pytest.mark.parametrize(
    ("message", "day"),
    [
        ("bỏ thác Datanla đi", date(2026, 12, 21)),
        ("bo vuon hoa thanh pho", date(2026, 12, 22)),
        ("đổi nem nướng sang món khác", date(2026, 12, 22)),
        ("bỏ cơm trưa", None),
        ("đổi giúp mình", None),
        ("", None),
    ],
)
def test_find_day(message: str, day: date | None):
    assert find_day(PLAN, message) == day
