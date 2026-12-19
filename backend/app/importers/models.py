"""The standard transaction format every bank CSV is converted into."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class NormalisedTransaction:
    """One bank transaction in our standard shape.

    amount is signed: positive = money in, negative = money out.
    """

    date: date
    description: str
    amount: Decimal
    balance: Decimal | None = None
    bank_type: str | None = None  # the bank's own transaction type, e.g. "DD", "FPI"
    section: str = "account"  # "account" for the main account, "pot:<n>" for savings pots
    raw: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def direction(self) -> str:
        return "in" if self.amount > 0 else "out"


_WS = re.compile(r"\s+")


def normalise_description(text: str) -> str:
    return _WS.sub(" ", (text or "").strip()).upper()


def fingerprint(account_id: str, tx: NormalisedTransaction, occurrence: int) -> str:
    """Stable id used to drop duplicates when the same statement is imported twice.

    `occurrence` counts identical (date, amount, description) rows inside one file,
    so two genuine identical coffees on the same day are both kept.
    """
    key = "|".join(
        [
            account_id,
            tx.date.isoformat(),
            f"{tx.amount:.2f}",
            normalise_description(tx.description),
            str(occurrence),
        ]
    )
    return hashlib.sha256(key.encode()).hexdigest()
