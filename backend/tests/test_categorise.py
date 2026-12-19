from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.categorise import ai, rules
from app.categorise.taxonomy import CATEGORIES
from app.main import app

client = TestClient(app)


@pytest.mark.parametrize("desc,direction,expected", [
    ("TFL TRAVEL CH", "out", "travel"),
    ("UBER *TRIP", "out", "travel"),
    ("UBER BV PAYOUT", "in", "turnover"),
    ("UBER EATS LONDON", "out", "personal"),
    ("STRIPE PAYMENTS UK", "in", "turnover"),
    ("VODAFONE LTD", "out", "office"),
    ("HMRC SELF ASSESSMENT", "out", "tax_payment"),
    ("Transfer to Pot", "out", "transfer_out"),
    ("Interest for September 2026", "in", "savings_interest"),
    ("TESCO STORES 1234 LONDON GBR", "out", "personal"),
    ("Flex", "out", "loan_repayment"),
    ("SCREWFIX DIRECT", "out", "cost_of_goods"),
    ("JANE BLOGGS (Faster Payments) Amount: PHP 100. Fee: GBP 1.08", "out", None),  # a fee mention is not a bank charge
    ("LINKEDIN PREMIUM", "out", "advertising"),
])
def test_rules(desc, direction, expected):
    r = rules.match(desc, direction)
    assert (r.category if r else None) == expected


def test_merchant_key():
    assert rules.merchant_key("TESCO STORES 3433 WREXHAM GBR") == "TESCO STORES WREXHAM"
    assert rules.merchant_key("JANE TESTER (Faster Payments) Reference: INV 1") == "JANE TESTER"


def test_taxonomy_codes_unique():
    codes = [c.code for c in CATEGORIES]
    assert len(codes) == len(set(codes))


def _account_with(rows, owner=None):
    acc = client.post("/accounts", json={"name": "cat", "owner_name": owner}).json()
    csv = "Date,Description,Amount\n" + "".join(f"{d},{desc},{amt}\n" for d, desc, amt in rows)
    r = client.post(f"/accounts/{acc['id']}/imports", files={"file": ("s.csv", csv.encode(), "text/csv")})
    assert r.status_code == 201, r.text
    return acc["id"]


def test_import_runs_rules_and_summary_splits_in_and_out():
    aid = _account_with([
        ("01/05/2025", "STRIPE PAYOUT", "1000.00"),
        ("02/05/2025", "VODAFONE", "-30.00"),
        ("03/05/2025", "TESCO STORES", "-20.00"),
        ("04/05/2025", "SOMEONE UNKNOWN", "-15.00"),
        ("05/05/2025", "JANE TESTER (Faster Payments)", "-200.00"),
    ], owner="Jane Tester")
    s = client.get(f"/accounts/{aid}/summary").json()
    assert Decimal(s["business_income"]) == 1000
    assert Decimal(s["allowable_expenses"]) == 30
    assert Decimal(s["draft_profit"]) == 970
    assert s["needs_review_count"] == 1
    assert {r["code"] for r in s["money_in"]} == {"turnover"}
    assert {r["code"] for r in s["money_out"]} == {"office", "personal", "expense_review", "transfer_out"}
    tx = client.get(f"/accounts/{aid}/transactions").json()
    assert all(t["category_reason"] for t in tx)
    assert next(t for t in tx if "JANE" in t["description"])["direction"] == "transfer"


def test_user_override_applies_to_similar_and_survives_recategorise():
    aid = _account_with([
        ("01/05/2025", "ACME WIDGETS LTD", "-10.00"),
        ("02/06/2025", "ACME WIDGETS LTD", "-12.00"),
        ("03/07/2025", "ACME WIDGETS LTD", "-14.00"),
    ])
    tx = client.get(f"/accounts/{aid}/transactions").json()
    assert {t["category"] for t in tx} == {"expense_review"}
    r = client.patch(f"/transactions/{tx[0]['id']}", json={"category": "cost_of_goods", "apply_to_similar": True})
    assert r.status_code == 200 and r.json()["similar_updated"] == 2
    client.post(f"/accounts/{aid}/categorise?use_ai=false")
    tx = client.get(f"/accounts/{aid}/transactions").json()
    assert {t["category"] for t in tx} == {"cost_of_goods"}
    assert sorted(t["category_source"] for t in tx) == ["learned", "learned", "user"]


def test_override_rejects_wrong_direction():
    aid = _account_with([("01/05/2025", "ACME", "-10.00")])
    t = client.get(f"/accounts/{aid}/transactions").json()[0]
    r = client.patch(f"/transactions/{t['id']}", json={"category": "turnover"})
    assert r.status_code == 422


def test_ai_suggestions_used_when_confident(monkeypatch):
    seen = {}

    def fake_suggest(items, existing_subs=None):
        seen["subs"] = existing_subs
        fake = {
            "INKY PRINT CO": ("office", "Printing", 0.9, "Printer ink supplier"),
            "R SMITH": ("turnover", "Customer Payments", 0.3, "Maybe a customer"),
        }
        return [ai.Suggestion(i["id"], *fake[i["description"]]) for i in items if i["description"] in fake]

    monkeypatch.setattr(ai, "suggest", fake_suggest)
    aid = _account_with([("01/05/2025", "INKY PRINT CO", "-25.00"), ("02/05/2025", "R SMITH", "300.00")])
    r = client.post(f"/accounts/{aid}/categorise").json()  # AI also ran on import; R SMITH is retried
    assert r["review"] == 1
    tx = {t["description"]: t for t in client.get(f"/accounts/{aid}/transactions").json()}
    assert tx["INKY PRINT CO"]["category"] == "office" and tx["INKY PRINT CO"]["category_source"] == "ai"
    assert tx["INKY PRINT CO"]["subcategory"] == "Printing"
    assert tx["R SMITH"]["category"] == "income_review"
    assert tx["R SMITH"]["category_reason"].startswith("AI unsure")
    assert tx["R SMITH"]["subcategory"] == "Customer Payments"


def _fake_anthropic(monkeypatch, text, calls):
    monkeypatch.setenv("SA_ENABLE_AI", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    class FakeThinking:
        type = "thinking"

    class FakeBlock:
        type = "text"

    FakeBlock.text = text

    class FakeResp:
        stop_reason = "end_turn"
        content = [FakeThinking(), FakeBlock()]  # Haiku 5.5 can start with a thinking block

    class FakeMessages:
        def create(self, **kw):
            calls.append(kw)
            return FakeResp()

    class FakeClient:
        def __init__(self):
            self.messages = FakeMessages()

    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)


def test_ai_uses_haiku_and_parses_subcategories(monkeypatch):
    calls = []
    _fake_anthropic(monkeypatch, '{"results": [{"id": "a", "category": "travel", "subcategory": "fuel  ", "confidence": 0.9, "reason": "Petrol station"}]}', calls)
    out = ai.suggest([{"id": "a", "date": "2025-05-01", "description": "RONTEC", "amount": "-40", "direction": "out"}], ["Fuel"])
    assert calls[0]["model"] == "claude-haiku-5-5"
    assert "temperature" not in calls[0]
    assert calls[0]["output_config"]["effort"] == "low"
    assert "Fuel" in calls[0]["messages"][0]["content"]
    assert [(s.category, s.subcategory) for s in out] == [("travel", "Fuel")]


def test_ai_rejects_wrong_direction_suggestion(monkeypatch):
    calls = []
    _fake_anthropic(monkeypatch, '{"results": [{"id": "a", "category": "turnover", "subcategory": "x", "confidence": 0.9, "reason": "x"}]}', calls)
    out = ai.suggest([{"id": "a", "date": "2025-05-01", "description": "X", "amount": "-1", "direction": "out"}])
    assert out == []


def test_ai_off_without_key(monkeypatch):
    monkeypatch.setenv("SA_ENABLE_AI", "1")
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(ai.Path, "home", staticmethod(lambda: ai.Path("/nonexistent")))
    assert not ai.ai_available()


def test_rules_give_subcategories():
    aid = _account_with([("01/05/2025", "SHELL BRISTOL", "-40.00"), ("02/05/2025", "TFL TRAVEL", "-3.00")])
    subs = {t["description"]: t["subcategory"] for t in client.get(f"/accounts/{aid}/transactions").json()}
    assert subs == {"SHELL BRISTOL": "Fuel", "TFL TRAVEL": "Public transport and taxis"}


def test_health_reports_ai():
    h = client.get("/health").json()
    assert h["ok"] and h["ai_model"] == "claude-haiku-5-5" and "ai_available" in h


def test_categories_endpoint():
    cats = client.get("/categories").json()
    assert any(c["code"] == "travel" and c["hmrc"] for c in cats)
