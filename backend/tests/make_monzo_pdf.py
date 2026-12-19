"""Build a small, made-up PDF laid out like a Monzo statement, for tests.

All names and numbers are fictional. Never put real statements in the repo.
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

H = A4[1]

ACCOUNT_ROWS = [
    # (date, description lines, amount, balance) newest first
    ("08/10/2026", ["Transfer to Pot"], "-0.82", "1,148.34"),
    ("08/10/2026", ["JANE TESTER (Faster Payments) Reference:", "INVOICE 1001"], "1,000.00", "1,149.16"),
    ("07/10/2026", ["TESCO STORES 1234 LONDON GBR"], "-61.01", "149.16"),
    ("05/10/2026", ["ACME SOFTWARE LTD", "This relates to a previous transaction"], "-20.00", "210.17"),
    ("01/10/2026", ["Flex"], "-19.83", "230.17"),
]
POT_ROWS = [
    ("08/10/2026", ["Deposit (round up)"], "0.82", "51.32"),
    ("01/10/2026", ["Interest for September 2026"], "0.50", "50.50"),
    ("15/09/2026", ["Deposit"], "50.00", "50.00"),
]


def _table(c, top, rows):
    c.setFont("Helvetica", 9)
    c.drawString(70, H - top, "Date")
    c.drawString(153, H - top, "Description")
    c.drawString(373, H - top, "(GBP) Amount")
    c.drawString(456, H - top, "(GBP) Balance")
    y = top + 30
    for d, lines, amt, bal in rows:
        if y > 790:  # continue on a new page without a header, as Monzo does
            c.showPage()
            c.setFont("Helvetica", 9)
            y = 50
        # Wrapped descriptions sit above and below the dated row, as on Monzo PDFs
        n = len(lines)
        for i, text in enumerate(lines):
            c.drawString(153, H - (y + (i - (n - 1) / 2) * 7), text)
        c.drawString(70, H - y, d)
        c.drawRightString(441, H - y, amt)
        c.drawRightString(524, H - y, bal)
        y += 30


def _footer(c):
    c.setFont("Helvetica", 7)
    c.drawString(40, 40, "Monzo Bank Limited (https://monzo.com) is a company registered in England No. 0000000.")


def make_monzo_pdf(path: Path, rows=None, period="15/09/2026 - 09/10/2026", pot=True, holder="Test Person") -> Path:
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(250, H - 40, "Personal Account statement")
    c.setFont("Helvetica", 9)
    c.drawString(300, H - 52, period)
    c.drawString(40, H - 70, holder)
    c.drawString(40, H - 120, "BIC: MONZGB2L")
    _table(c, 180, rows or ACCOUNT_ROWS)
    _footer(c)
    if not pot:
        c.save()
        return path
    c.showPage()
    c.setFont("Helvetica-Bold", 12)
    c.drawString(250, H - 40, "Pot statement")
    _table(c, 150, POT_ROWS)
    _footer(c)
    c.save()
    return path
