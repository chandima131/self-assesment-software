"""Helpers for the messy values found in UK bank CSVs."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

DATE_FORMATS = (
    "%d/%m/%Y",
    "%d/%m/%y",
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %y",
)


class ParseError(ValueError):
    pass


def parse_date(value: str) -> date:
    value = (value or "").strip()
    # Some exports add a time: "01/04/2025 09:12:00" or ISO "2025-04-01T09:12:00Z"
    value = re.split(r"[ T](?=\d{1,2}:\d{2})", value)[0]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ParseError(f"Unrecognised date: {value!r}")


def parse_amount(value: str | None) -> Decimal | None:
    """Parse '£1,234.56', '-12.00', '(12.00)', '12.00 DR', '' -> Decimal or None."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    upper = s.upper()
    if upper.endswith("DR"):
        negative, s = True, s[:-2]
    elif upper.endswith("CR"):
        s = s[:-2]
    s = s.replace("£", "").replace("GBP", "").replace(",", "").replace(" ", "")
    if s.startswith("-"):
        negative, s = not negative, s[1:]
    elif s.startswith("+"):
        s = s[1:]
    try:
        amount = Decimal(s)
    except InvalidOperation as exc:
        raise ParseError(f"Unrecognised amount: {value!r}") from exc
    return -amount if negative else amount
