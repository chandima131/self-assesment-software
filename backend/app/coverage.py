"""Check that a user's statements cover a period completely and in order.

Users often upload one PDF per month. Before any tax figures are worked out we
check that, put in date order (January, February, ...):
  * there are no missing days or months between statements,
  * statements don't overlap (duplicates are already skipped, but we say so),
  * each statement's opening balance equals the previous one's closing balance,
    which catches a missing or wrong statement even when the dates look fine,
  * the whole tax year (6 April to 5 April) is covered, if one is asked for.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal


@dataclass
class StatementPeriod:
    import_id: str
    filename: str
    start: date
    end: date
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None

    @property
    def label(self) -> str:
        return month_label(self.start, self.end)


@dataclass
class Problem:
    kind: str  # gap / overlap / balance_mismatch / missing_from_tax_year
    message: str
    start: date | None = None
    end: date | None = None


@dataclass
class CoverageReport:
    statements: list[StatementPeriod]
    problems: list[Problem] = field(default_factory=list)
    covered_from: date | None = None
    covered_to: date | None = None

    @property
    def ok(self) -> bool:
        return not self.problems


def tax_year_bounds(tax_year: str) -> tuple[date, date]:
    """'2025-26' -> (6 Apr 2025, 5 Apr 2026)."""
    start_year = int(tax_year.split("-")[0])
    return date(start_year, 4, 6), date(start_year + 1, 4, 5)


def month_label(start: date, end: date) -> str:
    s, e = start.strftime("%B %Y"), end.strftime("%B %Y")
    return s if s == e else f"{s} to {e}"


def _describe(start: date, end: date) -> str:
    return f"{start:%d %b %Y} to {end:%d %b %Y} ({month_label(start, end)})"


def check_coverage(
    periods: list[StatementPeriod], tax_year: str | None = None
) -> CoverageReport:
    ordered = sorted(periods, key=lambda p: (p.start, p.end))
    report = CoverageReport(statements=ordered)
    if not ordered:
        if tax_year:
            ty_start, ty_end = tax_year_bounds(tax_year)
            report.problems.append(
                Problem("missing_from_tax_year", f"No statements uploaded for {_describe(ty_start, ty_end)}", ty_start, ty_end)
            )
        return report

    report.covered_from = ordered[0].start
    covered_to = ordered[0].end
    prev = ordered[0]
    for cur in ordered[1:]:
        if cur.start > covered_to + timedelta(days=1):
            gap_start, gap_end = covered_to + timedelta(days=1), cur.start - timedelta(days=1)
            report.problems.append(
                Problem("gap", f"Missing statement for {_describe(gap_start, gap_end)}", gap_start, gap_end)
            )
        elif cur.start < covered_to and cur.end > cur.start:
            # Monzo-style periods that share a boundary day (ends 09/10, next starts 09/10) are fine
            report.problems.append(
                Problem(
                    "overlap",
                    f"'{cur.filename}' overlaps '{prev.filename}' from {cur.start:%d %b %Y} to "
                    f"{min(cur.end, covered_to):%d %b %Y}; repeated transactions were skipped",
                    cur.start,
                    min(cur.end, covered_to),
                )
            )
        if (
            prev.closing_balance is not None
            and cur.opening_balance is not None
            and cur.start >= prev.end
            and prev.closing_balance != cur.opening_balance
        ):
            report.problems.append(
                Problem(
                    "balance_mismatch",
                    f"'{prev.filename}' closes at £{prev.closing_balance} but '{cur.filename}' opens at "
                    f"£{cur.opening_balance}; a statement may be missing or for a different account",
                    prev.end,
                    cur.start,
                )
            )
        covered_to = max(covered_to, cur.end)
        prev = cur if cur.end >= prev.end else prev
    report.covered_to = covered_to

    if tax_year:
        ty_start, ty_end = tax_year_bounds(tax_year)
        if report.covered_from > ty_start:
            end = min(report.covered_from - timedelta(days=1), ty_end)
            report.problems.append(
                Problem("missing_from_tax_year", f"Tax year {tax_year} needs statements for {_describe(ty_start, end)}", ty_start, end)
            )
        if covered_to < ty_end:
            start = max(covered_to + timedelta(days=1), ty_start)
            report.problems.append(
                Problem("missing_from_tax_year", f"Tax year {tax_year} needs statements for {_describe(start, ty_end)}", start, ty_end)
            )
    return report
