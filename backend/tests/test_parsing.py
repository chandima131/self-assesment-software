from datetime import date
from decimal import Decimal

import pytest

from app.importers.parsing import ParseError, parse_amount, parse_date


@pytest.mark.parametrize("raw,expected", [
    ("01/04/2025", date(2025, 4, 1)),
    ("01/04/25", date(2025, 4, 1)),
    ("2025-04-01", date(2025, 4, 1)),
    ("1 Apr 2025", date(2025, 4, 1)),
    ("01-Apr-2025", date(2025, 4, 1)),
    ("01/04/2025 09:12:00", date(2025, 4, 1)),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_parse_date_rejects_garbage():
    with pytest.raises(ParseError):
        parse_date("not a date")


@pytest.mark.parametrize("raw,expected", [
    ("£1,234.56", Decimal("1234.56")),
    ("-12.00", Decimal("-12.00")),
    ("(12.00)", Decimal("-12.00")),
    ("12.00 DR", Decimal("-12.00")),
    ("12.00CR", Decimal("12.00")),
    ("+5", Decimal("5")),
    ("", None),
    (None, None),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected
