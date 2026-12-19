"""Database tables.

Transaction already has the columns stages 2-3 will fill (direction, category,
category_source, category_reason) so the review stage can see why each
transaction got its category.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(200))
    bank: Mapped[str | None] = mapped_column(String(50))
    owner_name: Mapped[str | None] = mapped_column(String(200))  # used to spot transfers to own accounts
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    imports: Mapped[list["ImportBatch"]] = relationship(back_populates="account")


class ImportBatch(Base):
    __tablename__ = "imports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"))
    filename: Mapped[str] = mapped_column(String(255))
    detected_bank: Mapped[str] = mapped_column(String(50))
    rows_read: Mapped[int]
    rows_added: Mapped[int]
    rows_duplicate: Mapped[int]
    errors: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    opening_balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    closing_balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    account: Mapped[Account] = relationship(back_populates="imports")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("account_id", "fingerprint"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("imports.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(String(500))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    bank_type: Mapped[str | None] = mapped_column(String(100))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    section: Mapped[str] = mapped_column(String(30), default="account")  # account / pot:<n>
    # Filled by stages 2 and 3
    direction: Mapped[str | None] = mapped_column(String(20))  # income / expense / transfer
    category: Mapped[str | None] = mapped_column(String(80))  # code from categorise.taxonomy
    category_source: Mapped[str | None] = mapped_column(String(20))  # user / learned / rule / ai / review
    category_reason: Mapped[str | None] = mapped_column(String(500))
    category_confidence: Mapped[float | None]
    subcategory: Mapped[str | None] = mapped_column(String(80))  # groups the same kind, e.g. "Fuel"


class UserRule(Base):
    """A correction the user asked us to remember for the same payee."""

    __tablename__ = "user_rules"
    __table_args__ = (UniqueConstraint("account_id", "merchant_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    merchant_key: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80))
    subcategory: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
