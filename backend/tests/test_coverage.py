from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.coverage import StatementPeriod, check_coverage
from app.main import app
from tests.make_monzo_pdf import make_monzo_pdf

D = Decimal


def sp(name, start, end, open_=None, close=None):
    return StatementPeriod(name, name, start, end, open_, close)


def test_months_in_order_no_problems():
    # uploaded out of order: March, January, February
    periods = [
        sp("mar.pdf", date(2026, 3, 1), date(2026, 3, 31), D("200"), D("250")),
        sp("jan.pdf", date(2026, 1, 1), date(2026, 1, 31), D("0"), D("100")),
        sp("feb.pdf", date(2026, 2, 1), date(2026, 2, 28), D("100"), D("200")),
    ]
    r = check_coverage(periods)
    assert r.ok
    assert [s.label for s in r.statements] == ["January 2026", "February 2026", "March 2026"]


def test_missing_month_is_named():
    r = check_coverage([
        sp("jan.pdf", date(2026, 1, 1), date(2026, 1, 31)),
        sp("mar.pdf", date(2026, 3, 1), date(2026, 3, 31)),
    ])
    assert [p.kind for p in r.problems] == ["gap"]
    assert "February 2026" in r.problems[0].message


def test_balance_break_detected():
    r = check_coverage([
        sp("jan.pdf", date(2026, 1, 1), date(2026, 1, 31), D("0"), D("100")),
        sp("feb.pdf", date(2026, 2, 1), date(2026, 2, 28), D("90"), D("200")),
    ])
    assert [p.kind for p in r.problems] == ["balance_mismatch"]


def test_overlap_reported_but_shared_boundary_day_ok():
    assert check_coverage([
        sp("a", date(2026, 1, 9), date(2026, 2, 9)),
        sp("b", date(2026, 2, 9), date(2026, 3, 9)),
    ]).ok
    r = check_coverage([
        sp("a", date(2026, 1, 1), date(2026, 1, 31)),
        sp("b", date(2026, 1, 15), date(2026, 2, 28)),
    ])
    assert [p.kind for p in r.problems] == ["overlap"]


def test_tax_year_missing_ends():
    r = check_coverage([sp("x", date(2025, 5, 1), date(2026, 3, 31))], tax_year="2025-26")
    msgs = [p.message for p in r.problems]
    assert len(msgs) == 2
    assert "06 Apr 2025 to 30 Apr 2025" in msgs[0]
    assert "01 Apr 2026 to 05 Apr 2026" in msgs[1]


def test_full_tax_year_ok():
    assert check_coverage([sp("x", date(2025, 4, 6), date(2026, 4, 5))], tax_year="2025-26").ok


def test_coverage_endpoint_with_monthly_pdfs(tmp_path):
    client = TestClient(app)
    acc = client.post("/accounts", json={"name": "monthly"}).json()
    jan = make_monzo_pdf(
        tmp_path / "jan.pdf", period="01/01/2026 - 31/01/2026", pot=False,
        rows=[("20/01/2026", ["CLIENT A"], "100.00", "100.00")],
    )
    mar = make_monzo_pdf(
        tmp_path / "mar.pdf", period="01/03/2026 - 31/03/2026", pot=False,
        rows=[("10/03/2026", ["CLIENT B"], "50.00", "150.00")],
    )
    for f in (mar, jan):  # upload out of order
        r = client.post(f"/accounts/{acc['id']}/imports", files={"file": (f.name, f.read_bytes(), "application/pdf")})
        assert r.status_code == 201, r.text
    assert r.json()["period_label"] == "January 2026"

    imports = client.get(f"/accounts/{acc['id']}/imports").json()
    assert [i["filename"] for i in imports] == ["jan.pdf", "mar.pdf"]

    cov = client.get(f"/accounts/{acc['id']}/coverage").json()
    assert not cov["ok"]
    assert cov["problems"][0]["kind"] == "gap"
    assert "February 2026" in cov["problems"][0]["message"]
