"""Build small made-up PDFs laid out like common UK bank statements, for tests.

All names and numbers are fictional. Never put real statements in the repo.
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

H = A4[1]


def _page_header(c, title, lines):
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, H - 40, title)
    c.setFont("Helvetica", 9)
    for i, t in enumerate(lines):
        c.drawString(40, H - 60 - i * 12, t)


def make_split_columns_pdf(path: Path) -> Path:
    """Paid out / Paid in / Balance, '01 Apr 25' dates shown once per day,
    descriptions wrapping above the amount, two pages, balance once per day."""
    c = canvas.Canvas(str(path), pagesize=A4)
    _page_header(c, "Example Bank plc  Your Statement", ["Account name: Test Person", "1 April 2025 to 30 April 2025"])

    def header(top):
        c.setFont("Helvetica-Bold", 9)
        c.drawString(40, H - top, "Date")
        c.drawString(100, H - top, "Payment type and details")
        c.drawString(330, H - top, "Paid out")
        c.drawString(410, H - top, "Paid in")
        c.drawString(490, H - top, "Balance")
        c.setFont("Helvetica", 9)

    # (date or "", [description lines], out, in, balance or "")
    rows = [
        ("01 Apr 25", ["BALANCE BROUGHT FORWARD"], "", "", "500.00"),
        ("02 Apr 25", ["DD BRITISH GAS"], "45.10", "", ""),
        ("", ["VIS TESCO STORES 1234", "LONDON"], "12.40", "", "442.50"),
        ("05 Apr 25", ["CR ACME LTD", "INVOICE 1001"], "", "1,200.00", "1,642.50"),
        ("PAGEBREAK", [], "", "", ""),
        ("09 Apr 25", ["SO RENT"], "800.00", "", "842.50"),
        ("30 Apr 25", ["BALANCE CARRIED FORWARD"], "", "", "842.50"),
    ]
    header(110)
    y = 130
    for d, lines, out, inn, bal in rows:
        if d == "PAGEBREAK":
            c.drawString(40, 60, "Example Bank plc is registered in England No. 000000.")
            c.showPage()
            _page_header(c, "Your Statement continued", [])
            header(80)
            y = 100
            continue
        for i, t in enumerate(lines):
            c.drawString(100, H - (y + i * 11), t)
        last = y + (len(lines) - 1) * 11  # amounts sit on the last description line
        if d:
            c.drawString(40, H - y, d)
        if out:
            c.drawRightString(370, H - last, out)
        if inn:
            c.drawRightString(445, H - last, inn)
        if bal:
            c.drawRightString(525, H - last, bal)
        y = last + 16
    c.save()
    return path


def make_money_in_out_pdf(path: Path) -> Path:
    """Money in before Money out, dd/mm/yyyy, newest first, a description that wraps below."""
    c = canvas.Canvas(str(path), pagesize=A4)
    _page_header(c, "Sample Building Society current account", ["Statement period 01/05/2025 - 31/05/2025"])
    c.setFont("Helvetica-Bold", 9)
    for x, t in ((40, "Date"), (110, "Description"), (340, "Money in"), (420, "Money out"), (500, "Balance")):
        c.drawString(x, H - 110, t)
    c.setFont("Helvetica", 9)
    rows = [
        ("20/05/2025", ["CARD PAYMENT TO COFFEE CO", "ON 19-05-2025"], "", "3.20", "296.80"),
        ("15/05/2025", ["FASTER PAYMENT FROM J TESTER"], "250.00", "", "300.00"),
        ("03/05/2025", ["DIRECT DEBIT COUNCIL TAX"], "", "100.00", "50.00"),
    ]
    y = 130
    for d, lines, inn, out, bal in rows:
        c.drawString(40, H - y, d)
        for i, t in enumerate(lines):
            c.drawString(110, H - (y + i * 11), t)
        if inn:
            c.drawRightString(385, H - y, inn)
        if out:
            c.drawRightString(470, H - y, out)
        c.drawRightString(540, H - y, bal)
        y += 11 * len(lines) + 8
    c.save()
    return path


def make_single_amount_pdf(path: Path) -> Path:
    """One unsigned Amount column, '3 Jun' dates without a year, balance per row."""
    c = canvas.Canvas(str(path), pagesize=A4)
    _page_header(c, "Neo Bank statement", ["1 June 2025 - 30 June 2025"])
    c.setFont("Helvetica-Bold", 9)
    for x, t in ((40, "Date"), (110, "Description"), (400, "Amount"), (490, "Balance")):
        c.drawString(x, H - 110, t)
    c.setFont("Helvetica", 9)
    rows = [
        ("3 Jun", "Salary ACME LTD", "2,000.00", "2,100.00"),
        ("4 Jun", "Amazon", "25.99", "2,074.01"),
        ("6 Jun", "Train ticket", "14.01", "2,060.00"),
    ]
    y = 130
    for d, desc, amt, bal in rows:
        c.drawString(40, H - y, d)
        c.drawString(110, H - y, desc)
        c.drawRightString(440, H - y, amt)
        c.drawRightString(530, H - y, bal)
        y += 18
    c.save()
    return path
