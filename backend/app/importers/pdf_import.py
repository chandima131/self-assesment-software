"""Read transactions from PDF bank statements.

Monzo statements have a dedicated parser below; other banks' statements are
read by the column-based parser in pdf_generic.py.

Monzo support covers statements (main account plus any savings Pot statements
in the same PDF). Each transaction row has a date at the left and two numbers at
the right (amount, balance); description text can wrap onto lines above and
below that row, so free-floating description lines are attached to the nearest
dated row on the same page.

Every section is checked by reconciling balances, so a misread row shows up as
a warning instead of silently wrong figures.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from decimal import Decimal

from .csv_import import ParseResult, RowError, UnsupportedFormat
from .models import NormalisedTransaction
from .parsing import parse_amount, parse_date

PERIOD_RE = re.compile(r"(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})")
DATE_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
AMOUNT_RE = re.compile(r"^[-+]?£?\d{1,3}(,\d{3})*\.\d{2}$|^[-+]?£?\d+\.\d{2}$")
LINE_TOLERANCE = 3  # points; words within this vertical distance are one line

# Text that marks the end of the transaction tables in a Monzo statement
STOP_MARKERS = ("Important information about compensation", "Monzo Bank Limited (https://monzo.com)")


@dataclass
class _Line:
    page: int
    top: float
    words: list[dict]

    @property
    def text(self) -> str:
        return " ".join(w["text"] for w in self.words)


def _lines(page, page_no: int) -> list[_Line]:
    words = sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"]))
    lines: list[_Line] = []
    for w in words:
        if lines and abs(lines[-1].top - w["top"]) <= LINE_TOLERANCE:
            lines[-1].words.append(w)
        else:
            lines.append(_Line(page_no, w["top"], [w]))
    for ln in lines:
        ln.words.sort(key=lambda w: w["x0"])
    return lines


def _is_header(line: _Line) -> bool:
    t = line.text
    return t.startswith("Date") and "Description" in t and "Balance" in t


def _anchor(line: _Line) -> tuple[str, list[str], str, str] | None:
    """Return (date, description words, amount, balance) for a dated row."""
    ws = [w["text"] for w in line.words]
    if len(ws) >= 3 and DATE_RE.match(ws[0]) and AMOUNT_RE.match(ws[-1]) and AMOUNT_RE.match(ws[-2]):
        return ws[0], ws[1:-2], ws[-2], ws[-1]
    return None


def is_monzo(text: str) -> bool:
    return "MONZGB2L" in text or "Monzo Bank Limited" in text


def parse_pdf(data: bytes) -> ParseResult:
    try:
        import pdfplumber
    except ImportError as exc:  # pragma: no cover
        raise UnsupportedFormat("PDF support needs the pdfplumber package") from exc

    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        raise UnsupportedFormat("This file could not be opened as a PDF") from exc

    with pdf:
        pages = [_lines(p, i + 1) for i, p in enumerate(pdf.pages)]
        full_text = "\n".join(ln.text for page in pages for ln in page)
        if not full_text.strip():
            raise UnsupportedFormat("This PDF has no text layer (it may be a scan); scans are not supported yet")
        if is_monzo(full_text):
            return _parse_monzo(pages)
        from .pdf_generic import parse_generic

        return parse_generic(pages, full_text)


def _parse_monzo(pages: list[list[_Line]]) -> ParseResult:
    result = ParseResult(bank="monzo")
    section = None
    pot_count = 0
    in_table = False

    for page in pages:
        # Work out which lines on this page are part of a transaction table
        table_lines: list[_Line] = []
        for ln in page:
            t = ln.text
            if any(m in t for m in STOP_MARKERS):
                in_table = False  # footer: table ends, but a Pot statement may follow
                continue
            if "Personal Account statement" in t or "Joint Account statement" in t or "Business Account statement" in t:
                section, in_table = "account", False
                continue
            if section == "account" and not in_table and result.period_start is None and (m := PERIOD_RE.search(t)):
                result.period_start, result.period_end = parse_date(m.group(1)), parse_date(m.group(2))
                continue
            if section == "account" and not in_table and result.period_start and result.holder_name is None:
                # First left-aligned line under the period is the account holder's name
                left = [w["text"] for w in ln.words if w["x0"] < 250]
                if left and ln.words[0]["x0"] < 100:
                    result.holder_name = " ".join(left)
                continue
            if re.search(r"(^|\s)Pot statement($|\s)", t) and not ln.words[0]["text"].startswith("Transfer"):
                pot_count += 1
                section, in_table = f"pot:{pot_count}", False
                continue
            if _is_header(ln):
                in_table = True
                continue
            if in_table:
                table_lines.append(ln)
        if section is None:
            continue

        anchors = [(ln, a) for ln in table_lines if (a := _anchor(ln))]
        extra: dict[int, list[_Line]] = {id(ln): [] for ln, _ in anchors}
        for ln in table_lines:
            if id(ln) in extra or not anchors:
                continue
            nearest = min(anchors, key=lambda pair: abs(pair[0].top - ln.top))[0]
            extra[id(nearest)].append(ln)

        for ln, (d, desc_words, amt, bal) in anchors:
            parts = sorted([ln] + extra[id(ln)], key=lambda x: x.top)
            desc = " ".join(
                " ".join(desc_words) if p is ln else p.text for p in parts
            ).strip()
            desc = re.sub(r"\s+", " ", desc)
            try:
                result.transactions.append(
                    NormalisedTransaction(
                        date=parse_date(d),
                        description=desc,
                        amount=parse_amount(amt),
                        balance=parse_amount(bal),
                        section=section,
                        raw={"page": ln.page, "date": d, "description": desc, "amount": amt, "balance": bal},
                    )
                )
            except ValueError as exc:
                result.errors.append(RowError(line=ln.page, message=f"page {ln.page}: {exc}"))

    if not result.transactions:
        raise UnsupportedFormat("No transactions were found in this PDF")
    result.warnings.extend(reconcile(result.transactions))
    result.fill_summary()
    return result


def reconcile(txs: list[NormalisedTransaction]) -> list[str]:
    """Check each section's rows add up: opening balance + amounts = closing balance.

    Monzo lists newest first, so the first row's balance is the closing balance and
    the last row's (balance - amount) is the opening balance.
    """
    warnings = []
    sections: dict[str, list[NormalisedTransaction]] = {}
    for t in txs:
        sections.setdefault(t.section, []).append(t)
    for name, rows in sections.items():
        if any(r.balance is None for r in rows):
            continue
        closing = rows[0].balance
        opening = rows[-1].balance - rows[-1].amount
        total = sum((r.amount for r in rows), Decimal("0"))
        if opening + total != closing:
            warnings.append(
                f"{name}: rows do not reconcile (opening {opening} + movements {total} != closing {closing}); "
                "some rows may have been misread"
            )
    return warnings
