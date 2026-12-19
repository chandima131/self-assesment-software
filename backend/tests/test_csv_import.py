from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.importers.csv_import import UnsupportedFormat, parse_csv

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return parse_csv((FIX / name).read_bytes())


def test_monzo():
    r = load("monzo.csv")
    assert r.bank == "monzo"
    assert len(r.transactions) == 4
    t = r.transactions[0]
    assert t.date == date(2025, 4, 1)
    assert t.amount == Decimal("-2.80")
    assert t.description == "TfL TFL TRAVEL CH"
    assert r.transactions[1].direction == "in"


def test_starling():
    r = load("starling.csv")
    assert r.bank == "starling"
    assert [t.amount for t in r.transactions] == [Decimal("-850.00"), Decimal("2000.00")]
    assert r.transactions[0].description == "HMRC SELF ASSESSMENT"
    assert r.transactions[0].balance == Decimal("1150.00")


def test_lloyds_split_columns():
    r = load("lloyds.csv")
    assert r.bank == "lloyds"
    assert [t.amount for t in r.transactions] == [Decimal("-35.00"), Decimal("250.00")]
    assert r.transactions[0].bank_type == "DD"


def test_nationwide_with_preamble_and_pound_signs():
    r = load("nationwide.csv")
    assert r.bank == "nationwide"
    assert [t.amount for t in r.transactions] == [Decimal("-1045.20"), Decimal("3100.00")]
    assert r.transactions[0].date == date(2025, 4, 10)


def test_headerless():
    r = load("hsbc_headerless.csv")
    assert r.bank == "headerless"
    assert [t.amount for t in r.transactions] == [Decimal("-19.99"), Decimal("1200.00")]


def test_generic_unknown_bank():
    csv_text = "Posting Date,Details,Money Out,Money In\n01/05/2025,ADOBE,20.99,\n02/05/2025,CLIENT,,500\n"
    r = parse_csv(csv_text)
    assert r.bank in ("generic", "santander")
    assert [t.amount for t in r.transactions] == [Decimal("-20.99"), Decimal("500")]


def test_bad_rows_reported_not_fatal():
    csv_text = "Date,Description,Amount\n01/05/2025,OK,-1.00\nbad,ROW,-2.00\n"
    r = parse_csv(csv_text)
    assert len(r.transactions) == 1
    assert r.errors and r.errors[0].line == 3


def test_unreadable_file():
    with pytest.raises(UnsupportedFormat):
        parse_csv("foo,bar\n1,2\n")
