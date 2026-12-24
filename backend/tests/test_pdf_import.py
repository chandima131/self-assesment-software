from decimal import Decimal

from app.importers.pdf_import import parse_pdf
from tests.make_monzo_pdf import make_monzo_pdf


def test_monzo_pdf(tmp_path):
    r = parse_pdf(make_monzo_pdf(tmp_path / "m.pdf").read_bytes())
    assert r.bank == "monzo"
    assert r.warnings == []  # balances reconcile
    acc = [t for t in r.transactions if t.section == "account"]
    pot = [t for t in r.transactions if t.section != "account"]
    assert len(acc) == 5 and len(pot) == 3
    assert acc[1].amount == Decimal("1000.00")
    assert acc[1].description == "JANE TESTER (Faster Payments) Reference: INVOICE 1001"
    assert acc[3].description == "ACME SOFTWARE LTD This relates to a previous transaction"
    assert acc[0].balance == Decimal("1148.34")


def test_reconcile_flags_misread_rows(tmp_path):
    from app.importers.pdf_import import reconcile
    from dataclasses import replace

    r = parse_pdf(make_monzo_pdf(tmp_path / "m.pdf").read_bytes())
    txs = list(r.transactions)
    txs[2] = replace(txs[2], amount=Decimal("-61.10"))
    assert reconcile(txs)


def test_split_columns_pdf(tmp_path):
    from tests.make_bank_pdfs import make_split_columns_pdf

    r = parse_pdf(make_split_columns_pdf(tmp_path / "b.pdf").read_bytes())
    assert r.warnings == []
    got = [(t.date.isoformat(), t.description, t.amount) for t in r.transactions]
    assert got == [
        ("2025-04-02", "DD BRITISH GAS", Decimal("-45.10")),
        ("2025-04-02", "VIS TESCO STORES 1234 LONDON", Decimal("-12.40")),
        ("2025-04-05", "CR ACME LTD INVOICE 1001", Decimal("1200.00")),
        ("2025-04-09", "SO RENT", Decimal("-800.00")),
    ]
    assert r.opening_balance == Decimal("500.00")
    assert r.period_start.isoformat() == "2025-04-01" and r.period_end.isoformat() == "2025-04-30"


def test_money_in_out_pdf_newest_first(tmp_path):
    from tests.make_bank_pdfs import make_money_in_out_pdf

    r = parse_pdf(make_money_in_out_pdf(tmp_path / "s.pdf").read_bytes())
    assert r.warnings == []
    assert [t.amount for t in r.transactions] == [Decimal("-3.20"), Decimal("250.00"), Decimal("-100.00")]
    assert r.transactions[0].description == "CARD PAYMENT TO COFFEE CO ON 19-05-2025"
    assert r.opening_balance == Decimal("150.00") and r.closing_balance == Decimal("296.80")


def test_single_amount_column_signs_from_balance(tmp_path):
    from tests.make_bank_pdfs import make_single_amount_pdf

    r = parse_pdf(make_single_amount_pdf(tmp_path / "n.pdf").read_bytes())
    assert [t.amount for t in r.transactions] == [Decimal("2000.00"), Decimal("-25.99"), Decimal("-14.01")]
    assert r.transactions[0].date.isoformat() == "2025-06-03"
    assert r.warnings == []
