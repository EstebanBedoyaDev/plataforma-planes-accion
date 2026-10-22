from datetime import date

import pytest

from app.domain.dates import SHORTCUT_MONTHS, add_months, shortcut_due_date

AS_OF = date(2026, 10, 11)


@pytest.mark.parametrize(
    ("base", "n", "expected"),
    [
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # bisiesto
        (date(2027, 1, 31), 1, date(2027, 2, 28)),  # no bisiesto
        (date(2027, 2, 28), 1, date(2027, 3, 28)),  # no "salta" al fin de mes
        (date(2026, 3, 31), 1, date(2026, 4, 30)),
        (date(2026, 4, 30), 1, date(2026, 5, 30)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),  # cruza el año y recorta
        (date(2026, 12, 31), 1, date(2027, 1, 31)),
        (date(2026, 12, 31), 2, date(2027, 2, 28)),
        (date(2026, 10, 11), 2, date(2026, 12, 11)),
        (date(2028, 2, 29), 12, date(2029, 2, 28)),
        (date(2026, 10, 11), 0, date(2026, 10, 11)),
    ],
)
def test_add_months(base, n, expected):
    assert add_months(base, n) == expected


def test_shortcuts_are_one_two_three_months():
    assert SHORTCUT_MONTHS == (1, 2, 3)


def test_shortcut_counts_from_start_date():
    assert shortcut_due_date(date(2026, 1, 31), today=AS_OF, months=1) == date(2026, 2, 28)


def test_shortcut_without_start_date_counts_from_today():
    assert shortcut_due_date(None, today=AS_OF, months=3) == date(2027, 1, 11)


@pytest.mark.parametrize("months", [0, 4, -1, 12])
def test_shortcut_rejects_other_values(months):
    with pytest.raises(ValueError):
        shortcut_due_date(None, today=AS_OF, months=months)
