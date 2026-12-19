"""AI layer: Claude Haiku 5.5 categorises what the keyword rules could not place.

Runs when an Anthropic API key is set (ANTHROPIC_API_KEY in backend/.env or the
environment) and SA_ENABLE_AI is not "0". Without a key, those transactions stay
in "needs review".

Only the description, amount, date and direction are sent; never account numbers.
"""
from __future__ import annotations

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .taxonomy import CATEGORIES

log = logging.getLogger(__name__)

MODEL = os.getenv("SA_AI_MODEL", "claude-haiku-5-5")
BATCH_SIZE = 60
PARALLEL_BATCHES = 4

SYSTEM = """You categorise UK bank transactions for a sole trader's Self Assessment tax return.

For each transaction:
1. category: exactly one code from the allowed list for its direction (money "in" or "out").
   Business costs use the HMRC SA103 expense headings. If a payment could reasonably be
   personal or business and the description does not make it clear, use the "needs review"
   code for its direction. Payments to or from individual people with no business reference
   should usually be "needs review".
2. subcategory: a short plain-English group name (1 to 4 words, Title Case) for the kind of
   transaction, so similar transactions sit together, e.g. "Fuel", "Groceries", "Eating Out",
   "Tools And Materials", "Phone And Internet", "Customer Payments", "Family And Friends".
   Reuse a name from the existing subcategory list whenever one fits; do not invent near-duplicates.
   Give the same subcategory to transactions from the same payee.
3. confidence: 0 to 1.
4. reason: under 15 words, written for a bookkeeper."""


@dataclass
class Suggestion:
    id: str
    category: str
    subcategory: str
    confidence: float
    reason: str


def has_credentials() -> bool:
    if os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_PROFILE"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()  # `ant auth login` profile


def ai_status() -> str | None:
    """None if AI can run, otherwise a short reason it can't."""
    from ..config import reload_env

    reload_env()
    if os.getenv("SA_ENABLE_AI", "1") == "0":
        return "turned off (SA_ENABLE_AI=0)"
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return "anthropic package not installed: restart with start-backend.bat"
    if not has_credentials():
        return "no API key in backend\\.env"
    return None


def ai_available() -> bool:
    return ai_status() is None


def _schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "category": {"type": "string", "enum": [c.code for c in CATEGORIES]},
                        "subcategory": {"type": "string"},
                        "confidence": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["id", "category", "subcategory", "confidence", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }


def _category_list() -> str:
    lines = []
    for d, title in (("in", "Money in"), ("out", "Money out")):
        lines.append(f"{title}:")
        for c in CATEGORIES:
            if c.direction == d:
                note = f" ({c.note})" if c.note else ""
                lines.append(f"  {c.code}: {c.label}{note}")
    return "\n".join(lines)


def _clean_sub(text: str) -> str:
    words = " ".join(str(text).split()).strip(" .")[:60]
    return words.title() if words else ""


def _run_batch(client, batch: list[dict], existing_subs: list[str]) -> list[Suggestion]:
    import anthropic

    prompt = (
        f"Allowed categories:\n{_category_list()}\n\n"
        f"Existing subcategory names: {', '.join(existing_subs) or '(none yet)'}\n\n"
        "Transactions (JSON lines):\n" + "\n".join(json.dumps(i) for i in batch)
    )
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _schema()}},
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.AuthenticationError:
        log.warning("AI categorisation skipped: the Anthropic API key was rejected")
        return []
    except anthropic.RateLimitError:
        log.warning("AI categorisation rate limited; these rows stay in review")
        return []
    except anthropic.APIStatusError as exc:
        log.warning("AI categorisation failed (%s); these rows stay in review", exc.status_code)
        return []
    except anthropic.APIConnectionError:
        log.warning("AI categorisation could not reach the Anthropic API")
        return []

    if response.stop_reason == "refusal":
        log.warning("AI declined a batch; these rows stay in review")
        return []
    if response.stop_reason == "max_tokens":
        log.warning("AI answer was cut off; these rows stay in review")
        return []
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        return []
    try:
        results = json.loads(text)["results"]
    except (ValueError, KeyError):
        return []

    valid = {c.code: c.direction for c in CATEGORIES}
    wanted = {i["id"]: i["direction"] for i in batch}
    out = []
    for r in results:
        # Ignore unknown ids and categories for the wrong direction (e.g. "turnover" on money out)
        if r.get("id") in wanted and valid.get(r.get("category")) == wanted[r["id"]]:
            try:
                conf = max(0.0, min(1.0, float(r["confidence"])))
            except (TypeError, ValueError):
                conf = 0.0
            out.append(Suggestion(r["id"], r["category"], _clean_sub(r.get("subcategory", "")), conf, str(r["reason"])[:300]))
    return out


def suggest(items: list[dict], existing_subs: list[str] | None = None) -> list[Suggestion]:
    """items: [{id, date, description, amount, direction}] -> suggestions.

    Returns what it could; rows without a suggestion stay in review.
    """
    if not items or not ai_available():
        return []
    import anthropic

    try:
        client = anthropic.Anthropic()
    except Exception as exc:  # missing credentials etc.
        log.warning("AI categorisation unavailable: %s", exc)
        return []
    subs = sorted(set(existing_subs or []))
    batches = [items[i : i + BATCH_SIZE] for i in range(0, len(items), BATCH_SIZE)]
    with ThreadPoolExecutor(max_workers=PARALLEL_BATCHES) as pool:
        results = pool.map(lambda b: _run_batch(client, b, subs), batches)
    return [s for batch in results for s in batch]
