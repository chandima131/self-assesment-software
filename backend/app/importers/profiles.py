"""Column layouts for UK bank CSV exports.

Each bank names its columns differently. A profile says which columns hold the
date, description and amount. If no profile matches, `generic_profile` guesses
from common header names so unknown banks still import.

NOTE: layouts are based on publicly described export formats and should be
checked against real exports from each bank before launch.
"""
from __future__ import annotations

from dataclasses import dataclass, field


def _norm(h: str) -> str:
    return " ".join((h or "").strip().strip('"').lower().split())


@dataclass(frozen=True)
class BankProfile:
    name: str
    date: str
    description: tuple[str, ...]  # joined with " " (e.g. counterparty + reference)
    amount: str | None = None  # signed single column
    paid_out: str | None = None  # split debit column (positive numbers)
    paid_in: str | None = None  # split credit column
    balance: str | None = None
    bank_type: str | None = None
    required: tuple[str, ...] = field(default=())  # headers that identify this bank

    def matches(self, headers: list[str]) -> bool:
        hs = {_norm(h) for h in headers}
        return all(_norm(r) in hs for r in self.required)


PROFILES: tuple[BankProfile, ...] = (
    BankProfile(
        name="monzo",
        date="Date",
        description=("Name", "Description"),
        amount="Amount",
        bank_type="Type",
        required=("Transaction ID", "Date", "Name", "Amount", "Emoji"),
    ),
    BankProfile(
        name="starling",
        date="Date",
        description=("Counter Party", "Reference"),
        amount="Amount (GBP)",
        balance="Balance (GBP)",
        bank_type="Type",
        required=("Counter Party", "Reference", "Amount (GBP)"),
    ),
    BankProfile(
        name="barclays",
        date="Date",
        description=("Memo",),
        amount="Amount",
        bank_type="Subcategory",
        required=("Number", "Date", "Account", "Amount", "Subcategory", "Memo"),
    ),
    BankProfile(
        name="lloyds",  # also Halifax / Bank of Scotland (same group export)
        date="Transaction Date",
        description=("Transaction Description",),
        paid_out="Debit Amount",
        paid_in="Credit Amount",
        balance="Balance",
        bank_type="Transaction Type",
        required=("Transaction Date", "Transaction Description", "Debit Amount", "Credit Amount"),
    ),
    BankProfile(
        name="nationwide",
        date="Date",
        description=("Description",),
        paid_out="Paid out",
        paid_in="Paid in",
        balance="Balance",
        bank_type="Transaction type",
        required=("Date", "Transaction type", "Description", "Paid out", "Paid in"),
    ),
    BankProfile(
        name="santander",
        date="Date",
        description=("Description",),
        paid_out="Money out",
        paid_in="Money in",
        balance="Balance",
        required=("Date", "Description", "Money in", "Money out"),
    ),
)

# Header names seen across banks, used when no profile matches.
_DATE_NAMES = ("date", "transaction date", "posting date", "posted date", "value date")
_DESC_NAMES = ("description", "transaction description", "details", "narrative", "memo", "name", "payee", "counter party", "reference")
_AMOUNT_NAMES = ("amount", "amount (gbp)", "value", "transaction amount")
_OUT_NAMES = ("paid out", "money out", "debit", "debit amount", "debits", "withdrawals", "out")
_IN_NAMES = ("paid in", "money in", "credit", "credit amount", "credits", "deposits", "in")
_BAL_NAMES = ("balance", "balance (gbp)", "running balance")
_TYPE_NAMES = ("type", "transaction type")


def _find(headers: list[str], names: tuple[str, ...]) -> str | None:
    by_norm = {_norm(h): h for h in headers}
    for n in names:
        if n in by_norm:
            return by_norm[n]
    return None


def detect_profile(headers: list[str]) -> BankProfile | None:
    for p in PROFILES:
        if p.matches(headers):
            return p
    return generic_profile(headers)


def generic_profile(headers: list[str]) -> BankProfile | None:
    date_col = _find(headers, _DATE_NAMES)
    desc_col = _find(headers, _DESC_NAMES)
    amount_col = _find(headers, _AMOUNT_NAMES)
    out_col = _find(headers, _OUT_NAMES)
    in_col = _find(headers, _IN_NAMES)
    if not date_col or not desc_col:
        return None
    if not amount_col and not (out_col and in_col):
        return None
    return BankProfile(
        name="generic",
        date=date_col,
        description=(desc_col,),
        amount=None if (out_col and in_col) else amount_col,
        paid_out=out_col if (out_col and in_col) else None,
        paid_in=in_col if (out_col and in_col) else None,
        balance=_find(headers, _BAL_NAMES),
        bank_type=_find(headers, _TYPE_NAMES),
    )


def looks_like_header(row: list[str]) -> bool:
    return detect_profile(row) is not None


# HSBC (and some others) export with no header row: date, description, amount[, balance]
HEADERLESS = BankProfile(
    name="headerless",
    date="0",
    description=("1",),
    amount="2",
    balance="3",
)
