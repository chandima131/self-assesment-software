"""Create 12 monthly Monzo-style PDF statements for a made-up sole trader.

For demos only: every name and figure is fictional. Run from the backend folder:
    python -m scripts.make_demo_statements ../demo-statements
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from tests.make_monzo_pdf import make_monzo_pdf

HOLDER = "Alex Demo Taylor"
random.seed(7)

MONTHLY = [
    # (day, description lines, amount)
    (1, ["VODAFONE LTD"], "-32.00"),
    (2, ["ADOBE *CREATIVE CLOUD"], "-19.97"),
    (3, ["OCTOPUS ENERGY"], "-84.50"),
    (5, ["SIMPLY BUSINESS INSURANCE"], "-21.40"),
    (15, ["ALEX TAYLOR (Faster Payments) Reference:", "SAVINGS"], "-150.00"),
    (28, ["Monthly account fee"], "-7.00"),
]
RANDOM_OUT = [
    (["SCREWFIX DIRECT YEOVIL GBR"], (25, 180)),
    (["TOOLSTATION BRISTOL GBR"], (12, 90)),
    (["SHELL BRISTOL GBR"], (45, 80)),
    (["BP CONNECT BATH GBR"], (40, 75)),
    (["TESCO STORES 2231 BRISTOL GBR"], (18, 95)),
    (["GREGGS BRISTOL GBR"], (3, 9)),
    (["NETFLIX.COM"], (10.99, 10.99)),
    (["RINGGO PARKING"], (2.5, 9)),
    (["WICKES BRISTOL GBR"], (15, 140)),
    (["CORNER CAFE BRISTOL GBR"], (6, 22)),
    (["J SMITH PLASTERING (Faster Payments) Reference:", "JOB 22 LABOUR"], (120, 300)),
    (["AMAZON.CO.UK*AB12CD"], (9, 60)),
]
RANDOM_IN = [
    (["MRS P GREEN (Faster Payments) Reference:", "INVOICE 10{n}"], (180, 950)),
    (["SUMUP PAYOUT"], (150, 700)),
    (["STRIPE PAYMENTS UK LTD"], (200, 1200)),
    (["HOMEFIX AGENCY LTD (Bank Transfer) Reference:", "INV-{n}"], (400, 1500)),
    (["D MORGAN (Faster Payments) Reference:", "thanks"], (40, 120)),
]


def month_rows(year: int, month: int, n0: int) -> list[tuple[date, list[str], Decimal]]:
    rows = []
    for day, lines, amt in MONTHLY:
        rows.append((date(year, month, day), lines, Decimal(amt)))
    for _ in range(random.randint(9, 14)):
        lines, (lo, hi) = random.choice(RANDOM_OUT)
        rows.append((date(year, month, random.randint(1, 28)), lines, -Decimal(f"{random.uniform(lo, hi):.2f}")))
    for i in range(random.randint(4, 7)):
        lines, (lo, hi) = random.choice(RANDOM_IN)
        lines = [l.format(n=n0 + i) for l in lines]
        rows.append((date(year, month, random.randint(1, 28)), lines, Decimal(f"{random.uniform(lo, hi):.2f}")))
    if month == 1:
        rows.append((date(year, 1, 30), ["HMRC SELF ASSESSMENT"], Decimal("-1850.00")))
    if month == 7:
        rows.append((date(year, 7, 30), ["HMRC SELF ASSESSMENT"], Decimal("-925.00")))
    rows.append((date(year, month, 28), ["Interest for this month"], Decimal("0.42")))
    return rows


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    balance = Decimal("1250.00")
    months = [(2025, m) for m in range(4, 13)] + [(2026, m) for m in range(1, 5)]
    for idx, (y, m) in enumerate(months):
        start = date(y, m, 6) if (y, m) == (2025, 4) else date(y, m, 1)
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        end = min(nxt - timedelta(days=1), date(2026, 4, 5))
        rows = [r for r in month_rows(y, m, 100 + idx * 10) if start <= r[0] <= end]
        rows.sort(key=lambda r: r[0])
        rendered = []
        for d, lines, amt in rows:
            balance += amt
            rendered.append((d.strftime("%d/%m/%Y"), lines, f"{amt:,.2f}", f"{balance:,.2f}"))
        rendered.reverse()  # Monzo lists newest first
        name = f"{y}-{m:02d} {date(y, m, 1):%B %Y}.pdf"
        make_monzo_pdf(out / name, rows=rendered, period=f"{start:%d/%m/%Y} - {end:%d/%m/%Y}", pot=False, holder=HOLDER)
        print("wrote", name)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo-statements")
