"""Stage 2 and 3: decide direction and HMRC category for each transaction.

Layers, in order. A later layer never overwrites an earlier, stronger one:
  1. user      the user picked the category themselves (never changed automatically)
  2. learned   the user corrected a similar transaction and asked to apply it to similar ones
  3. rule      keyword rules and own-account detection
  4. ai        Claude's suggestion for what rules could not place
  5. review    nothing matched; a person must decide
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import Account, Transaction, UserRule
from . import ai, rules
from .taxonomy import BY_CODE, get, review_code

AI_MIN_CONFIDENCE = 0.6
AI_UNSURE = "AI unsure"


def direction_of(tx: Transaction) -> str:
    return "in" if tx.amount > 0 else "out"


def _set(tx: Transaction, code: str, source: str, reason: str, confidence: float | None = None,
         subcategory: str | None = None) -> None:
    cat = get(code)
    tx.category = code
    tx.subcategory = subcategory
    tx.category_source = source
    tx.category_reason = reason
    tx.category_confidence = confidence
    tx.direction = "transfer" if code in ("transfer_in", "transfer_out") else ("income" if cat.direction == "in" else "expense")


def _own_account_rule(tx: Transaction, owner_variants: list[str]) -> str | None:
    if not owner_variants:
        return None
    text = tx.description.upper()
    for v in owner_variants:
        if text.startswith(v) or f" {v} " in f" {text} ":
            return "transfer_in" if direction_of(tx) == "in" else "transfer_out"
    return None


def categorise_account(session: Session, account: Account, use_ai: bool = True, recheck_all: bool = False,
                       retry_unsure: bool = True) -> dict:
    """Categorise every transaction that a user has not set by hand.

    retry_unsure=False: rows the AI already looked at and left in review keep that
    verdict and are not sent to the AI again."""
    txs = session.scalars(select(Transaction).where(Transaction.account_id == account.id)).all()
    learned = {r.merchant_key: r for r in session.scalars(select(UserRule).where(UserRule.account_id == account.id))}
    owners = rules.owner_name_variants(account.owner_name) if account.owner_name else []

    counts = {"user": 0, "learned": 0, "rule": 0, "ai": 0, "review": 0}
    pending_ai: list[Transaction] = []
    for tx in txs:
        if tx.category_source == "user":
            counts["user"] += 1
            continue
        if tx.category_source == "ai" and not recheck_all:
            counts["ai"] += 1
            continue
        d = direction_of(tx)
        key = rules.merchant_key(tx.description)
        if key in learned and BY_CODE[learned[key].category].direction == d:
            _set(tx, learned[key].category, "learned", f"Same payee as a transaction you categorised ({key.title()})",
                 subcategory=learned[key].subcategory)
            counts["learned"] += 1
            continue
        own = _own_account_rule(tx, owners)
        if own:
            _set(tx, own, "rule", "Payment between the account holder's own accounts", subcategory="Own accounts")
            counts["rule"] += 1
            continue
        rule = rules.match(tx.description, d)
        if rule:
            _set(tx, rule.category, "rule", rule.reason, subcategory=rule.subcategory)
            counts["rule"] += 1
            continue
        if (not retry_unsure and not recheck_all and tx.category_source == "review"
                and (tx.category_reason or "").startswith(AI_UNSURE)):
            counts["review"] += 1  # keep the AI's earlier note and subcategory
            continue
        _set(tx, review_code(d), "review", "No rule matched this description")
        pending_ai.append(tx)

    if use_ai and pending_ai:
        by_id = {t.id: t for t in pending_ai}
        existing_subs = [t.subcategory for t in txs if t.subcategory]
        suggestions = ai.suggest(
            [
                {"id": t.id, "date": t.date.isoformat(), "description": t.description, "amount": str(t.amount), "direction": direction_of(t)}
                for t in pending_ai
            ],
            existing_subs,
        )
        for s in suggestions:
            tx = by_id.get(s.id)
            if tx is None:
                continue
            if s.confidence >= AI_MIN_CONFIDENCE and get(s.category).group != "review":
                _set(tx, s.category, "ai", s.reason, s.confidence, subcategory=s.subcategory or None)
                counts["ai"] += 1
                del by_id[s.id]
            else:
                # Keep it in review but show what the AI thought and group it sensibly
                tx.category_reason = f"{AI_UNSURE} ({get(s.category).label}): {s.reason}"
                tx.category_confidence = s.confidence
                tx.subcategory = s.subcategory or None
        counts["review"] += len(by_id)
    else:
        counts["review"] += len(pending_ai)

    session.commit()
    return counts


def set_user_category(session: Session, tx: Transaction, code: str, apply_to_similar: bool) -> int:
    """The user picks a category. Optionally remember it for the same payee.

    Returns how many other transactions were updated.
    """
    cat = get(code)
    if cat.direction != direction_of(tx):
        raise ValueError(f"'{cat.label}' is for money {cat.direction}, but this transaction is money {direction_of(tx)}")
    keep_sub = tx.subcategory if tx.category == code or get(tx.category or code).group == "review" else None
    _set(tx, code, "user", "Set by you", subcategory=keep_sub)
    updated = 0
    if apply_to_similar:
        key = rules.merchant_key(tx.description)
        if key:
            rule = session.scalar(select(UserRule).where(UserRule.account_id == tx.account_id, UserRule.merchant_key == key))
            if rule:
                rule.category = code
                rule.subcategory = keep_sub
            else:
                session.add(UserRule(account_id=tx.account_id, merchant_key=key, category=code, subcategory=keep_sub))
            others = session.scalars(
                select(Transaction).where(Transaction.account_id == tx.account_id, Transaction.id != tx.id)
            ).all()
            for o in others:
                if o.category_source != "user" and rules.merchant_key(o.description) == key and direction_of(o) == cat.direction:
                    _set(o, code, "learned", f"Same payee as a transaction you categorised ({key.title()})", subcategory=keep_sub)
                    updated += 1
    session.commit()
    return updated
