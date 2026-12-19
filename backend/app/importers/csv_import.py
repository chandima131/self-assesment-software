"""Turn a bank CSV file into a list of NormalisedTransaction."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .models import NormalisedTransaction
from .parsing import ParseError, parse_amount, parse_date
from .profiles import HEADERLESS, BankProfile, detect_profile

MAX_PREAMBLE_ROWS = 15  # Nationwide etc. put account details above the header


@dataclass
class RowError:
    line: int
    message: str


@dataclass
class ParseResult:
    bank: str
    transactions: list[NormalisedTransaction] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Statement period as printed on the statement (PDF), else derived from rows
    period_start: date | None = None
    period_end: date | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    holder_name: str | None = None

    def fill_summary(self) -> None:
        """Work out period and opening/closing balance from the main-account rows."""
        rows = [t for t in self.transactions if t.section == "account"]
        if not rows:
            return
        dates = [t.date for t in rows]
        self.period_start = self.period_start or min(dates)
        self.period_end = self.period_end or max(dates)
        if any(t.balance is None for t in rows):
            return
        newest_first = rows[0].date > rows[-1].date
        first, last = (rows[-1], rows[0]) if newest_first else (rows[0], rows[-1])
        self.opening_balance = first.balance - first.amount
        self.closing_balance = last.balance


class UnsupportedFormat(ValueError):
    pass


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UnsupportedFormat("Could not read file encoding")


def _is_date(value: str) -> bool:
    try:
        parse_date(value)
        return True
    except ParseError:
        return False


def _locate_header(rows: list[list[str]]) -> tuple[int, BankProfile]:
    """Return (index of first data row, profile)."""
    for i, row in enumerate(rows[:MAX_PREAMBLE_ROWS]):
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        profile = detect_profile(cells)
        if profile is not None:
            return i + 1, profile
        if len(cells) >= 3 and _is_date(cells[0]):
            return i, HEADERLESS
    raise UnsupportedFormat(
        "Could not find the date, description and amount columns in this CSV"
    )


def _cell(row: dict[str, str], col: str | None) -> str | None:
    if col is None:
        return None
    v = row.get(col)
    return v.strip() if isinstance(v, str) else v


def _row_to_tx(row: dict[str, str], p: BankProfile) -> NormalisedTransaction | None:
    date_raw = _cell(row, p.date)
    if not date_raw:
        return None  # blank / footer line
    tx_date = parse_date(date_raw)
    desc = " ".join(
        part for c in p.description if (part := _cell(row, c)) and part
    ).strip()
    if p.amount is not None:
        amount = parse_amount(_cell(row, p.amount))
    else:
        out_amt = parse_amount(_cell(row, p.paid_out))
        in_amt = parse_amount(_cell(row, p.paid_in))
        if out_amt is None and in_amt is None:
            amount = None
        else:
            amount = (in_amt or 0) - abs(out_amt or 0)
    if amount is None:
        raise ParseError("Missing amount")
    if amount == 0:
        return None  # card authorisations / zero rows carry no tax meaning
    return NormalisedTransaction(
        date=tx_date,
        description=desc,
        amount=amount,
        balance=parse_amount(_cell(row, p.balance)),
        bank_type=_cell(row, p.bank_type) or None,
        raw=dict(row),
    )


def parse_csv(data: bytes | str) -> ParseResult:
    text = decode(data) if isinstance(data, bytes) else data
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    start, profile = _locate_header(rows)
    headers = (
        [str(i) for i in range(max(len(r) for r in rows))]
        if profile is HEADERLESS
        else [c.strip() for c in rows[start - 1]]
    )
    result = ParseResult(bank=profile.name)
    for idx in range(start, len(rows)):
        values = rows[idx]
        if not any(v.strip() for v in values):
            continue
        row = dict(zip(headers, values))
        try:
            tx = _row_to_tx(row, profile)
        except ParseError as exc:
            result.errors.append(RowError(line=idx + 1, message=str(exc)))
            continue
        if tx is not None:
            result.transactions.append(tx)
    if not result.transactions and result.errors:
        raise UnsupportedFormat(
            f"No rows could be read; first error on line {result.errors[0].line}: {result.errors[0].message}"
        )
    result.fill_summary()
    return result
