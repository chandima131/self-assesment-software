from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

FIX = Path(__file__).parent / "fixtures"
client = TestClient(app)


def _upload(account_id, name):
    with open(FIX / name, "rb") as f:
        return client.post(f"/accounts/{account_id}/imports", files={"file": (name, f, "text/csv")})


def test_import_then_reimport_skips_duplicates():
    acc = client.post("/accounts", json={"name": "Business current"}).json()
    r = _upload(acc["id"], "monzo.csv")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["detected_bank"] == "monzo"
    # two identical Pret rows on the same day are both kept
    assert body["rows_added"] == 4 and body["rows_duplicate"] == 0

    again = _upload(acc["id"], "monzo.csv").json()
    assert again["rows_added"] == 0 and again["rows_duplicate"] == 4

    txs = client.get(f"/accounts/{acc['id']}/transactions").json()
    assert len(txs) == 4
    assert txs[0]["amount"] == "-2.80"
    assert client.get("/accounts").json()[0]["bank"] == "monzo"


def test_rejects_unreadable_csv():
    acc = client.post("/accounts", json={"name": "x"}).json()
    r = client.post(
        f"/accounts/{acc['id']}/imports",
        files={"file": ("x.csv", b"foo,bar\n1,2\n", "text/csv")},
    )
    assert r.status_code == 422


def test_rejects_other_file_types():
    acc = client.post("/accounts", json={"name": "x"}).json()
    r = client.post(f"/accounts/{acc['id']}/imports", files={"file": ("s.xlsx", b"PK", "application/octet-stream")})
    assert r.status_code == 415


def test_rejects_broken_pdf():
    acc = client.post("/accounts", json={"name": "x"}).json()
    r = client.post(f"/accounts/{acc['id']}/imports", files={"file": ("s.pdf", b"%PDF-broken", "application/pdf")})
    assert r.status_code == 422


def test_monzo_pdf_upload(tmp_path):
    from tests.make_monzo_pdf import make_monzo_pdf

    pdf = make_monzo_pdf(tmp_path / "m.pdf")
    acc = client.post("/accounts", json={"name": "Monzo"}).json()
    r = client.post(f"/accounts/{acc['id']}/imports", files={"file": ("m.pdf", pdf.read_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["detected_bank"] == "monzo" and body["warnings"] == []
    # 5 account rows + 1 pot interest row; pot deposits are skipped
    assert body["rows_added"] == 6
    txs = client.get(f"/accounts/{acc['id']}/transactions").json()
    assert sum(t["section"] != "account" for t in txs) == 1


def test_unknown_account():
    assert client.get("/accounts/nope/transactions").status_code == 404
