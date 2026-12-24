"""Read transactions from PDF statements of banks without a dedicated parser.

Most UK bank statements print a table whose header names the columns, e.g.

    Date | Description | Paid out | Paid in | Balance          (Nationwide, HSBC, Lloyds)
    Date | Description | Money out | Money in | Balance        (Santander, Barclays)
    Date | Type | Description | Debit | Credit | Balance        (NatWest, Halifax)
    Date | Description | Amount | Balance                        (single signed column)

The header gives each money column's horizontal position. Every number on a
following line is assigned to the column it lines up with, so the sign comes
from the column (out = negative, in = positive) rather than from guesswork.
Rows that show no date take the date of the row above (HSBC prints the date only
on the first transaction of each day). Description text that wraps onto lines
without numbers is joined to the right transaction.

If no header is found, lines that start with a date and end with
"amount balance" are read instead, with signs taken from the change in balance.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .csv_import import ParseResult, RowError, UnsupportedFormat
from .models import NormalisedTransaction
from .parsing import ParseError, parse_amount, parse_date

MONTHS = {m: i + 1 for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
)}
_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"

# Dates as one or more words at the start of a line
_DATE_PATTERNS = [
    # 01/04/2025, 1-4-25, 01.04.2025
    (re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$"), "dmy", 1),
    # 2025-04-01
    (re.compile(r"^(\d{4})-(\d{2})-(\d{2})$"), "ymd", 1),
    # 01Apr25, 01-Apr-2025, 1APR
    (re.compile(rf"^(\d{{1,2}})[\-]?({_MON})[\-]?(\d{{2,4}})?$", re.I), "dMy", 1),
    # 01 Apr 2025 / 1 April 25
    (re.compile(rf"^(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MON})\s+(\d{{4}}|\d{{2}})$", re.I), "dMy", 3),
    # 01 Apr (year from the statement period)
    (re.compile(rf"^(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MON})$", re.I), "dMy", 2),
]
FULL_DATE_RE = re.compile(
    rf"\b(\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{4}}|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MON}\s+\d{{4}})\b", re.I
)
MONEY_RE = re.compile(
    r"^\(?[-+]?£?(\d{1,3}(,\d{3})+|\d+)\.\d{2}\)?(\s?(CR|DR|D|C))?-?$|^(CR|DR)$", re.I
)

# Header words for each money column (matched against 1-2 adjacent header words)
_COLUMN_WORDS = {
    "out": ("paid out", "money out", "out", "debit", "debits", "withdrawal", "withdrawals",
            "withdrawn", "payments", "payments out", "spent", "debit amount", "outgoings"),
    "in": ("paid in", "money in", "in", "credit", "credits", "deposit", "deposits",
           "receipts", "payments in", "received", "credit amount"),
    "amount": ("amount", "value", "amount (gbp)", "(gbp) amount", "amount gbp"),
    "balance": ("balance", "balance (gbp)", "(gbp) balance", "running balance", "balance gbp"),
}

# Rows that carry a balance but are not transactions
_BALANCE_ROW = re.compile(
    r"(balance\s+(brought|carried)\s+forward|(opening|closing|start|end|previous|new)\s+balance|"
    r"balance\s+(b/?f|c/?f)|brought\s+forward|carried\s+forward|^total)", re.I
)
# Text that ends a transaction table (footers, summaries)
_STOP_TEXT = re.compile(
    r"(financial services compensation scheme|registered in england|"
    r"authorised by the prudential|summary of interest|important information)", re.I
)

KNOWN_BANKS = (
    ("first direct", "first_direct"), ("hsbc", "hsbc"), ("barclays", "barclays"),
    ("lloyds", "lloyds"), ("halifax", "halifax"), ("bank of scotland", "bank_of_scotland"),
    ("natwest", "natwest"), ("national westminster", "natwest"), ("royal bank of scotland", "rbs"),
    ("santander", "santander"), ("nationwide", "nationwide"), ("starling", "starling"),
    ("revolut", "revolut"), ("tsb", "tsb"), ("metro bank", "metro"), ("co-operative bank", "coop"),
    ("virgin money", "virgin_money"), ("tide", "tide"), ("chase", "chase"), ("ulster bank", "ulster"),
)


@dataclass
class _Column:
    kind: str  # out | in | amount | balance
    x0: float
    x1: float

    @property
    def mid(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class _Row:
    page: int
    top: float
    date: date | None
    desc: list[str]
    out: str | None = None
    inn: str | None = None
    amount: str | None = None
    balance: str | None = None
    extra: list[str] = field(default_factory=list)  # wrapped description lines

    @property
    def has_money(self) -> bool:
        return any(v is not None for v in (self.out, self.inn, self.amount))


def detect_bank(text: str) -> str:
    low = text.lower()
    for needle, name in KNOWN_BANKS:
        if needle in low:
            return name
    return "generic"


# ---------------------------------------------------------------- dates

class _DateReader:
    """Parse row dates, filling in a missing year from the statement period."""

    def __init__(self, full_text: str):
        found = []
        for m in FULL_DATE_RE.finditer(full_text):
            try:
                found.append(parse_date(re.sub(r"(?<=\d)(st|nd|rd|th)", "", m.group(1)).replace(".", "/")))
            except ParseError:
                continue
        found = [d for d in found if 1990 < d.year < 2100]
        self.lo = min(found) if found else None
        self.hi = max(found) if found else None
        self.year = Counter(d.year for d in found).most_common(1)[0][0] if found else date.today().year

    def _make(self, d: int, m: int, y: int | None) -> date | None:
        if y is not None and y < 100:
            y += 2000
        try:
            if y is not None:
                return date(y, m, d)
            # No year printed: choose the one that puts the date inside the statement period
            for cand in ([self.hi.year, self.lo.year] if self.lo else [self.year]):
                dt = date(cand, m, d)
                if not self.lo or self.lo - timedelta(days=40) <= dt <= self.hi + timedelta(days=40):
                    return dt
            return date(self.year, m, d)
        except ValueError:
            return None

    def read(self, words: list[str]) -> tuple[date | None, int]:
        """Return (date, number of words used) for a date at the start of `words`."""
        for n in (3, 2, 1):
            if len(words) < n:
                continue
            chunk = " ".join(words[:n])
            for rx, order, need in _DATE_PATTERNS:
                if need != n:
                    continue
                m = rx.match(chunk)
                if not m:
                    continue
                if order == "dmy":
                    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                elif order == "ymd":
                    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                else:
                    d, mo = int(m.group(1)), MONTHS[m.group(2).lower()[:3]]
                    y = int(m.group(3)) if m.lastindex and m.lastindex >= 3 and m.group(3) else None
                if not 1 <= mo <= 12:
                    continue
                dt = self._make(d, mo, y)
                if dt:
                    return dt, n
        return None, 0


# ---------------------------------------------------------------- header

def _find_columns(line, next_line=None) -> list[_Column] | None:
    """If `line` is a table header, return its money columns."""
    words = list(line.words)
    # Two-line headers ("Money" over "out"): merge words that sit under each other
    if next_line is not None and 0 < next_line.top - line.top <= 14:
        words = words + list(next_line.words)
    words.sort(key=lambda w: w["x0"])
    texts = [w["text"].lower().strip(":") for w in words]
    if not any(t in ("date", "dates") or t.startswith("date") for t in texts):
        return None

    cols: list[_Column] = []
    used: set[int] = set()
    # Prefer two-word names ("paid out") over single words ("out")
    for size in (2, 1):
        for i in range(len(words) - size + 1):
            idx = list(range(i, i + size))
            if used & set(idx):
                continue
            # Words of a two-word name must be next to each other (or stacked)
            if size == 2 and abs(words[i + 1]["x0"] - words[i]["x1"]) > 25 and \
                    abs(words[i + 1]["x0"] - words[i]["x0"]) > 25:
                continue
            phrase = " ".join(texts[j] for j in idx)
            for kind, names in _COLUMN_WORDS.items():
                if phrase in names:
                    cols.append(_Column(kind, min(words[j]["x0"] for j in idx), max(words[j]["x1"] for j in idx)))
                    used.update(idx)
                    break
    kinds = {c.kind for c in cols}
    if not (("out" in kinds and "in" in kinds) or "amount" in kinds or
            (("out" in kinds or "in" in kinds) and "balance" in kinds)):
        return None
    # One column per kind: keep the rightmost (labels like "in" can appear in other words)
    best: dict[str, _Column] = {}
    for c in cols:
        if c.kind not in best or c.x0 > best[c.kind].x0:
            best[c.kind] = c
    return sorted(best.values(), key=lambda c: c.x0)


def _assign(word: dict, columns: list[_Column]) -> _Column | None:
    """The money column a number lines up with (numbers are usually right-aligned)."""
    best, best_d = None, None
    for c in columns:
        if word["x1"] < c.x0 - 60 or word["x0"] > c.x1 + 40:
            continue
        d = min(abs(word["x1"] - c.x1), abs((word["x0"] + word["x1"]) / 2 - c.mid))
        if best_d is None or d < best_d:
            best, best_d = c, d
    return best


# ---------------------------------------------------------------- parsing

def _merge_suffixes(words: list[dict]) -> list[dict]:
    """Join "12.00" + "CR"/"DR" into one word so the suffix stays with its number."""
    out: list[dict] = []
    for w in words:
        if out and w["text"].upper() in ("CR", "DR", "D", "C") and MONEY_RE.match(out[-1]["text"]) \
                and w["x0"] - out[-1]["x1"] < 8:
            prev = dict(out[-1])
            prev["text"] = prev["text"] + w["text"].upper()
            prev["x1"] = w["x1"]
            out[-1] = prev
        else:
            out.append(w)
    return out


def _is_money(text: str) -> bool:
    return bool(MONEY_RE.match(text)) and any(ch.isdigit() for ch in text)


def _signed(text: str | None, negative_col: bool) -> Decimal | None:
    if text is None:
        return None
    t = text.upper().rstrip("-")
    trailing_minus = text.endswith("-")
    if t.endswith("D") and not t.endswith("DR"):
        t = t[:-1] + "DR"
    elif t.endswith("C") and not t.endswith("CR"):
        t = t[:-1] + "CR"
    v = parse_amount(t)
    if v is None:
        return None
    if trailing_minus:
        v = -abs(v)
    return -abs(v) if negative_col else v


def _rows_from_table(pages, dates: _DateReader) -> tuple[list[_Row], list[Decimal]]:
    rows: list[_Row] = []
    forward_balances: list[Decimal] = []
    columns: list[_Column] | None = None

    for page in pages:
        in_table = False
        for i, ln in enumerate(page):
            found = _find_columns(ln, page[i + 1] if i + 1 < len(page) else None)
            if found:
                columns, in_table = found, True
                continue
            if columns is None:
                continue
            if _STOP_TEXT.search(ln.text):
                in_table = False
                continue
            # A page without its own header continues the previous table
            if not in_table:
                if not any(_is_money(w["text"]) and _assign(w, columns) for w in ln.words):
                    continue
                in_table = True

            words = _merge_suffixes(ln.words)
            texts = [w["text"] for w in words]
            first_money_x = min(c.x0 for c in columns) - 60
            dt, used = dates.read(texts[:3])
            row = _Row(ln.page, ln.top, dt, [])
            for j, w in enumerate(words):
                if j < used:
                    continue
                col = _assign(w, columns) if _is_money(w["text"]) and w["x1"] > first_money_x else None
                if col is None:
                    if w["x0"] < first_money_x + 60:
                        row.desc.append(w["text"])
                    continue
                setattr(row, "inn" if col.kind == "in" else col.kind, w["text"])
            if _BALANCE_ROW.search(" ".join(row.desc)):
                if row.balance:
                    try:
                        forward_balances.append(_signed(row.balance, False))
                    except ParseError:
                        pass
                continue
            if not row.has_money and not row.desc and row.balance is None and dt is None:
                continue
            rows.append(row)
    return rows, forward_balances


def _rows_without_header(pages, dates: _DateReader) -> list[_Row]:
    """Fallback: lines that start with a date and end with amount [balance]."""
    rows: list[_Row] = []
    for page in pages:
        for ln in page:
            words = _merge_suffixes(ln.words)
            texts = [w["text"] for w in words]
            dt, used = dates.read(texts[:3])
            nums = []
            for t in reversed(texts[used:]):
                if _is_money(t) and len(nums) < 2:
                    nums.insert(0, t)
                else:
                    break
            desc = texts[used:len(texts) - len(nums)]
            if nums and (dt or rows) and desc and not _BALANCE_ROW.search(" ".join(desc)):
                r = _Row(ln.page, ln.top, dt, desc, amount=nums[0], balance=nums[1] if len(nums) == 2 else None)
                rows.append(r)
            elif dt and not nums:
                rows.append(_Row(ln.page, ln.top, dt, texts[used:]))
            elif rows and not nums and not dt and len(texts) <= 12 and ln.page == rows[-1].page \
                    and ln.top - rows[-1].top < 30:
                rows[-1].extra.append(ln.text)
    return rows


def _join_descriptions(rows: list[_Row]) -> list[_Row]:
    """Attach lines without money to a transaction.

    Lines before a money row belong to it when they start a new date or when the
    money row has no text of its own (description printed above the amount);
    otherwise they continue the transaction above.
    """
    out: list[_Row] = []
    pending: list[_Row] = []
    for r in rows:
        if not r.has_money:
            pending.append(r)
            continue
        if pending:
            starts_new = any(p.date for p in pending) or not r.desc
            if starts_new or not out:
                split = 0
            else:
                split = _split_by_gap(out[-1], pending, r)
            if split:
                out[-1].extra.extend(" ".join(p.desc) for p in pending[:split] if p.desc)
            if split < len(pending):
                mine = pending[split:]
                r.desc = [w for p in mine for w in p.desc] + r.desc
                r.date = r.date or next((p.date for p in mine if p.date), None)
            pending = []
        out.append(r)
    if pending and out:
        out[-1].extra.extend(" ".join(p.desc) for p in pending if p.desc and not p.date)
    return out


def _split_by_gap(prev: _Row, pending: list[_Row], nxt: _Row) -> int:
    """How many of `pending` continue `prev`; the rest start `nxt`.

    Lines of one transaction sit closer together than separate transactions, so
    the split goes at the widest vertical gap (ties: keep lines with `prev`).
    """
    seq = [prev] + pending + [nxt]
    gaps = []
    for a, b in zip(seq, seq[1:]):
        gaps.append(b.top - a.top if a.page == b.page else float("inf"))
    widest = max(gaps)
    last = max(i for i, g in enumerate(gaps) if g == widest)
    return last  # gap i lies between seq[i] and seq[i+1] -> pending[:i] go to prev


def _fix_signs_from_balance(txs: list[NormalisedTransaction]) -> list[NormalisedTransaction]:
    """For an unsigned single amount column, use the change in balance for the sign."""
    from dataclasses import replace

    if len(txs) < 2 or any(t.balance is None for t in txs):
        return txs
    fwd = sum(abs(txs[i].balance - txs[i - 1].balance) == abs(txs[i].amount) for i in range(1, len(txs)))
    rev = sum(abs(txs[i - 1].balance - txs[i].balance) == abs(txs[i - 1].amount) for i in range(1, len(txs)))
    fixed = list(txs)
    if fwd >= rev:  # oldest first
        for i in range(1, len(txs)):
            diff = txs[i].balance - txs[i - 1].balance
            if abs(diff) == abs(txs[i].amount):
                fixed[i] = replace(txs[i], amount=diff)
    else:  # newest first
        for i in range(len(txs) - 1):
            diff = txs[i].balance - txs[i + 1].balance
            if abs(diff) == abs(txs[i].amount):
                fixed[i] = replace(txs[i], amount=diff)
    return fixed


def parse_generic(pages, full_text: str) -> ParseResult:
    result = ParseResult(bank=detect_bank(full_text))
    dates = _DateReader(full_text)

    rows, forward = _rows_from_table(pages, dates)
    single_column = True
    if any(r.has_money for r in rows):
        single_column = not any(r.out or r.inn for r in rows)
    else:
        rows = _rows_without_header(pages, dates)
        forward = []

    rows = _join_descriptions(rows)
    last_date: date | None = None
    for r in rows:
        r.date = r.date or last_date
        last_date = r.date
        if r.date is None:
            continue
        desc = re.sub(r"\s+", " ", " ".join(r.desc + r.extra)).strip()
        try:
            amount = Decimal("0")
            if r.out is not None:
                amount += _signed(r.out, True)
            if r.inn is not None:
                amount += abs(_signed(r.inn, False))
            if r.amount is not None:
                amount += _signed(r.amount, False)
            balance = _signed(r.balance, False) if r.balance else None
            if balance is not None and r.balance.upper().endswith(("DR", "D", "-")):
                balance = -abs(balance)
        except ParseError as exc:
            result.errors.append(RowError(line=r.page, message=f"page {r.page}: {exc}"))
            continue
        result.transactions.append(
            NormalisedTransaction(
                date=r.date,
                description=desc or "(no description)",
                amount=amount,
                balance=balance,
                raw={"page": r.page, "date": r.date.isoformat(), "description": desc,
                     "paid_out": r.out, "paid_in": r.inn, "amount": r.amount, "balance": r.balance},
            )
        )

    if not result.transactions:
        raise UnsupportedFormat(
            "No transactions could be read from this PDF. Please upload the CSV export from your bank instead"
        )
    if single_column and not any(t.amount < 0 for t in result.transactions):
        result.transactions = _fix_signs_from_balance(result.transactions)

    if dates.lo and dates.hi and (dates.hi - dates.lo).days < 400:
        result.period_start, result.period_end = dates.lo, dates.hi
    result.warnings.extend(reconcile_running(result.transactions, forward))
    result.fill_summary()
    if result.opening_balance is None and forward:
        result.opening_balance = forward[0]
        if len(forward) > 1:
            result.closing_balance = forward[-1]
    return result


def reconcile_running(txs: list[NormalisedTransaction], forward: list[Decimal] | None = None) -> list[str]:
    """Check amounts add up between every pair of printed balances.

    Works whether the statement is oldest or newest first, and when the balance is
    printed only on some rows (e.g. once per day).
    """
    if not txs:
        return []
    rows = list(txs)
    newest_first = rows[0].date > rows[-1].date
    if newest_first:
        rows.reverse()  # chronological
    # "Balance brought forward" is the opening balance when rows run oldest first
    anchor: Decimal | None = forward[0] if forward and not newest_first else None
    moved = Decimal("0")
    bad = 0
    for r in rows:
        moved += r.amount
        if r.balance is None:
            continue
        if anchor is None:
            anchor, moved = r.balance, Decimal("0")
            continue
        if anchor + moved != r.balance:
            bad += 1
        anchor, moved = r.balance, Decimal("0")
    if bad:
        return [f"{bad} place(s) where the amounts do not add up to the printed balance; "
                "some rows may have been misread, please check them"]
    return []
