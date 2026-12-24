from __future__ import annotations

import re

from datetime import date
from decimal import Decimal

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import MAX_UPLOAD_BYTES
from .coverage import StatementPeriod, check_coverage, month_label
from .db import Base, engine, get_session
from .importers.csv_import import UnsupportedFormat
from .importers.service import import_statement
from .categorise import taxonomy
from .categorise.ai import ai_available
from .categorise.service import categorise_account, set_user_category
from .orm import Account, ImportBatch, Transaction

app = FastAPI(title="UK Self Assessment Tracker")
app.add_middleware(
    CORSMiddleware,
    # Any local port, so the web app still works if Next.js picks 3001 etc.
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)
def _prepare_database() -> None:
    """Create tables. During the demo phase, if an old local SQLite file has an
    out-of-date layout, move it aside and start fresh (Alembic replaces this later)."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    stale = any(
        t in insp.get_table_names()
        and not {c.name for c in Base.metadata.tables[t].columns} <= {c["name"] for c in insp.get_columns(t)}
        for t in Base.metadata.tables
    )
    if stale and engine.url.get_backend_name() == "sqlite" and engine.url.database:
        import datetime
        import os

        engine.dispose()
        path = engine.url.database
        os.replace(path, f"{path}.old-{datetime.datetime.now():%Y%m%d-%H%M%S}")
    Base.metadata.create_all(engine)


_prepare_database()


@app.get("/health")
def health():
    from .categorise.ai import MODEL, ai_status

    reason = ai_status()
    return {"ok": True, "ai_available": reason is None, "ai_reason": reason, "ai_model": MODEL}


class AccountIn(BaseModel):
    name: str
    owner_name: str | None = None


class AccountPatch(BaseModel):
    name: str | None = None
    owner_name: str | None = None


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    bank: str | None
    owner_name: str | None


class ImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    detected_bank: str
    rows_read: int
    rows_added: int
    rows_duplicate: int
    errors: list
    warnings: list
    period_start: date | None
    period_end: date | None
    period_label: str | None = None
    opening_balance: Decimal | None
    closing_balance: Decimal | None


class StatementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    import_id: str
    filename: str
    start: date
    end: date
    label: str
    opening_balance: Decimal | None
    closing_balance: Decimal | None


class ProblemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    message: str
    start: date | None
    end: date | None


class CoverageOut(BaseModel):
    ok: bool
    covered_from: date | None
    covered_to: date | None
    statements: list[StatementOut]
    problems: list[ProblemOut]


def _import_out(batch: ImportBatch) -> ImportOut:
    out = ImportOut.model_validate(batch)
    if batch.period_start and batch.period_end:
        out.period_label = month_label(batch.period_start, batch.period_end)
    return out


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    date: date
    description: str
    amount: Decimal
    balance: Decimal | None
    bank_type: str | None
    section: str
    direction: str | None
    category: str | None
    category_source: str | None
    category_reason: str | None
    category_confidence: float | None
    subcategory: str | None


def _account(session: Session, account_id: str) -> Account:
    account = session.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


@app.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(body: AccountIn, session: Session = Depends(get_session)):
    account = Account(name=body.name, owner_name=body.owner_name)
    session.add(account)
    session.commit()
    return account


@app.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: str, body: AccountPatch, session: Session = Depends(get_session)):
    account = _account(session, account_id)
    if body.name is not None:
        account.name = body.name
    if body.owner_name is not None:
        account.owner_name = body.owner_name or None
    session.commit()
    categorise_account(session, account, use_ai=False)  # owner name changes transfer detection
    return account


@app.get("/accounts", response_model=list[AccountOut])
def list_accounts(session: Session = Depends(get_session)):
    return session.scalars(select(Account).order_by(Account.created_at)).all()


@app.post("/accounts/{account_id}/imports", response_model=ImportOut, status_code=201)
def upload_statement(
    account_id: str, file: UploadFile, ai: bool = True, session: Session = Depends(get_session)
):
    """Pass ai=false to skip AI here, e.g. when uploading several files and then
    calling /categorise once at the end. Plain def: runs in a worker thread, so
    parsing and database work don't block other requests."""
    account = _account(session, account_id)
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large")
    if not (file.filename or "").lower().endswith((".csv", ".txt", ".pdf")):
        raise HTTPException(415, "Upload a CSV or PDF statement")
    try:
        return _import_out(import_statement(session, account, file.filename or "statement", data, use_ai=ai))
    except UnsupportedFormat as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/accounts/{account_id}/imports", response_model=list[ImportOut])
def list_imports(account_id: str, session: Session = Depends(get_session)):
    _account(session, account_id)
    batches = session.scalars(
        select(ImportBatch).where(ImportBatch.account_id == account_id)
    ).all()
    # Show statements in date order (January, February, ...) not upload order
    batches = sorted(batches, key=lambda b: (b.period_start or date.max, b.created_at))
    return [_import_out(b) for b in batches]


@app.get("/accounts/{account_id}/coverage", response_model=CoverageOut)
def statement_coverage(
    account_id: str, tax_year: str | None = None, session: Session = Depends(get_session)
):
    """Are the uploaded statements complete and in order? Pass tax_year like 2025-26."""
    _account(session, account_id)
    if tax_year and not re.fullmatch(r"\d{4}-\d{2}", tax_year):
        raise HTTPException(422, "tax_year must look like 2025-26")
    batches = session.scalars(
        select(ImportBatch).where(ImportBatch.account_id == account_id, ImportBatch.period_start.is_not(None))
    ).all()
    report = check_coverage(
        [
            StatementPeriod(b.id, b.filename, b.period_start, b.period_end, b.opening_balance, b.closing_balance)
            for b in batches
        ],
        tax_year,
    )
    return CoverageOut(
        ok=report.ok,
        covered_from=report.covered_from,
        covered_to=report.covered_to,
        statements=[
            StatementOut(
                import_id=p.import_id, filename=p.filename, start=p.start, end=p.end, label=p.label,
                opening_balance=p.opening_balance, closing_balance=p.closing_balance,
            )
            for p in report.statements
        ],
        problems=[ProblemOut.model_validate(pr) for pr in report.problems],
    )


@app.get("/accounts/{account_id}/transactions", response_model=list[TransactionOut])
def list_transactions(
    account_id: str,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    session: Session = Depends(get_session),
):
    _account(session, account_id)
    q = _tx_query(account_id, date_from, date_to)
    if category:
        q = q.where(Transaction.category == category)
    return session.scalars(q.order_by(Transaction.date, Transaction.id)).all()


def _tx_query(account_id: str, date_from: date | None, date_to: date | None):
    q = select(Transaction).where(Transaction.account_id == account_id)
    if date_from:
        q = q.where(Transaction.date >= date_from)
    if date_to:
        q = q.where(Transaction.date <= date_to)
    return q


# ---------------------------------------------------------------- categories


class CategoryOut(BaseModel):
    code: str
    label: str
    direction: str
    group: str
    hmrc: str | None
    note: str | None


@app.get("/categories", response_model=list[CategoryOut])
def list_categories():
    return [CategoryOut(**c.__dict__) for c in taxonomy.CATEGORIES]


class CategoriseOut(BaseModel):
    user: int
    learned: int
    rule: int
    ai: int
    review: int
    ai_available: bool


@app.post("/accounts/{account_id}/categorise", response_model=CategoriseOut)
def categorise(
    account_id: str, use_ai: bool = True, retry_unsure: bool = True, session: Session = Depends(get_session)
):
    """Re-run rules, then ask AI about anything still unplaced (if AI is set up).

    retry_unsure=false skips rows the AI has already looked at and was unsure about."""
    account = _account(session, account_id)
    counts = categorise_account(session, account, use_ai=use_ai, retry_unsure=retry_unsure)
    return CategoriseOut(**counts, ai_available=ai_available())


class CategoryPatch(BaseModel):
    category: str
    apply_to_similar: bool = True


class CategoryPatchOut(BaseModel):
    transaction: TransactionOut
    similar_updated: int


@app.patch("/transactions/{tx_id}", response_model=CategoryPatchOut)
def change_category(tx_id: str, body: CategoryPatch, session: Session = Depends(get_session)):
    tx = session.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Transaction not found")
    if body.category not in taxonomy.BY_CODE:
        raise HTTPException(422, "Unknown category")
    try:
        n = set_user_category(session, tx, body.category, body.apply_to_similar)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return CategoryPatchOut(transaction=TransactionOut.model_validate(tx), similar_updated=n)


class CategoryTotal(BaseModel):
    code: str
    label: str
    group: str
    hmrc: str | None
    note: str | None
    total: Decimal
    count: int


class SummaryOut(BaseModel):
    date_from: date | None
    date_to: date | None
    business_income: Decimal
    allowable_expenses: Decimal
    draft_profit: Decimal
    savings_interest: Decimal
    needs_review_count: int
    needs_review_in: Decimal
    needs_review_out: Decimal
    money_in: list[CategoryTotal]
    money_out: list[CategoryTotal]


@app.get("/accounts/{account_id}/summary", response_model=SummaryOut)
def summary(
    account_id: str,
    date_from: date | None = None,
    date_to: date | None = None,
    session: Session = Depends(get_session),
):
    """Totals per category, money in and money out shown separately.

    draft_profit is a preview only (business income minus allowable expenses);
    the real tax calculation is stage 4.
    """
    _account(session, account_id)
    txs = session.scalars(_tx_query(account_id, date_from, date_to)).all()
    totals: dict[str, list] = {}
    for t in txs:
        code = t.category or taxonomy.review_code("in" if t.amount > 0 else "out")
        acc = totals.setdefault(code, [Decimal("0"), 0])
        acc[0] += abs(t.amount)
        acc[1] += 1

    def rows(direction: str) -> list[CategoryTotal]:
        order = {"income": 0, "expense": 0, "review": 1, "excluded": 2}
        out = []
        for c in taxonomy.for_direction(direction):
            if c.code in totals:
                tot, n = totals[c.code]
                out.append(CategoryTotal(code=c.code, label=c.label, group=c.group, hmrc=c.hmrc, note=c.note, total=tot, count=n))
        return sorted(out, key=lambda r: (order[r.group], -r.total))

    def sum_group(direction: str, group: str, exclude=()) -> Decimal:
        return sum(
            (totals[c.code][0] for c in taxonomy.for_direction(direction) if c.group == group and c.code in totals and c.code not in exclude),
            Decimal("0"),
        )

    business_income = sum_group("in", "income", exclude=("savings_interest",))
    allowable = sum_group("out", "expense")
    review_codes = [c.code for c in taxonomy.CATEGORIES if c.group == "review"]
    return SummaryOut(
        date_from=date_from,
        date_to=date_to,
        business_income=business_income,
        allowable_expenses=allowable,
        draft_profit=business_income - allowable,
        savings_interest=totals.get("savings_interest", [Decimal("0")])[0],
        needs_review_count=sum(totals[c][1] for c in review_codes if c in totals),
        needs_review_in=sum_group("in", "review"),
        needs_review_out=sum_group("out", "review"),
        money_in=rows("in"),
        money_out=rows("out"),
    )
