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
