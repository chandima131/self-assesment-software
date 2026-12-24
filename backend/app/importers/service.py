"""Save parsed transactions, skipping ones already imported."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import Account, ImportBatch, Transaction
from .csv_import import ParseResult, parse_csv
from .pdf_import import parse_pdf
from .models import fingerprint, normalise_description


def parse_statement(filename: str, data: bytes) -> ParseResult:
    if data[:5] == b"%PDF-" or filename.lower().endswith(".pdf"):
        result = parse_pdf(data)
        # Savings Pots: deposits/withdrawals just mirror "Transfer to/from Pot" rows
        # on the main account, so only keep Pot interest (taxable savings income).
        result.transactions = [
            t for t in result.transactions
            if t.section == "account" or t.description.lower().startswith("interest")
        ]
        return result
    return parse_csv(data)


def import_statement(
    session: Session, account: Account, filename: str, data: bytes, use_ai: bool = True
) -> ImportBatch:
    result = parse_statement(filename, data)

    seen: Counter = Counter()
    candidates = []
    for tx in result.transactions:
        key = (tx.date, tx.amount, normalise_description(tx.description))
        seen[key] += 1
        candidates.append((fingerprint(account.id, tx, seen[key]), tx))

    fps = [fp for fp, _ in candidates]
    existing = set(
        session.scalars(
            select(Transaction.fingerprint).where(
                Transaction.account_id == account.id, Transaction.fingerprint.in_(fps)
            )
        )
    )

    batch = ImportBatch(
        account_id=account.id,
        filename=filename,
        detected_bank=result.bank,
        rows_read=len(candidates),
        rows_added=0,
        rows_duplicate=0,
        errors=[asdict(e) for e in result.errors],
        warnings=result.warnings,
        period_start=result.period_start,
        period_end=result.period_end,
        opening_balance=result.opening_balance,
        closing_balance=result.closing_balance,
    )
    session.add(batch)
    session.flush()

    for fp, tx in candidates:
        if fp in existing:
            batch.rows_duplicate += 1
            continue
        session.add(
            Transaction(
                account_id=account.id,
                import_id=batch.id,
                fingerprint=fp,
                date=tx.date,
                description=tx.description,
                amount=tx.amount,
                balance=tx.balance,
                bank_type=tx.bank_type,
                raw=tx.raw,
                section=tx.section,
            )
        )
        batch.rows_added += 1

    if account.bank is None and result.bank not in ("generic", "headerless"):
        account.bank = result.bank
    if account.owner_name is None and result.holder_name:
        account.owner_name = result.holder_name
    session.commit()
    # Stage 2/3: keyword rules, then AI for anything left (if an API key is set)
    from ..categorise.service import categorise_account
    from ..config import AI_ON_IMPORT

    # Rows the AI was already unsure about aren't sent again on every upload
    categorise_account(session, account, use_ai=use_ai and AI_ON_IMPORT, retry_unsure=False)
    return batch
