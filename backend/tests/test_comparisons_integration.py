"""Comparison endpoints against the Neon test branch; n8n replaced by test calls."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

import config
import db
import main
import watchlist
from db import Jsonb

pytestmark = pytest.mark.integration

SECRET = "integration-secret"
H = {"X-Webhook-Secret": SECRET}
NEED = "Mitra distribusi untuk kontrak dua tahun"


@pytest.fixture()
def api(clean_db, monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", SECRET)
    monkeypatch.setattr(config, "N8N_COMPARISON_WEBHOOK_URL", "")
    return TestClient(main.app)          # no context manager: the lifespan (main DB pool) is not started


@pytest.fixture()
def webhook(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs["json"], kwargs["headers"]))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(config, "N8N_COMPARISON_WEBHOOK_URL", "http://n8n/webhook/comparison")
    monkeypatch.setattr(httpx, "post", post)
    return calls


def reviewed(ticker, cash_flow=50.0, days_ago=0, status="completed", risk="MEDIUM"):
    row = {"ticker": ticker, "company_name": f"PT {ticker} Tbk", "relationship_status": "active_partner",
           "evaluation_purpose": "Strategic Partnership", "deal_value": 10_000_000_000, "report_location": None}
    watchlist.upsert_rows([row], price_check=lambda s: True)
    report = {"diligence_gaps": [], "recommended_conditions": [],
              "gold": {"total_score": 60.0, "band": "needs_attention", "score_reliable": True, "flags": [],
                       "aspect_scores": {"cash_flow": cash_flow}}}
    with db.transaction() as conn:
        batch = conn.execute("""insert into review.batches (status, ticker_count) values ('awaiting_decision', 1)
                                returning batch_id""").fetchone()["batch_id"]
        return str(conn.execute(
            """insert into review.items (batch_id, ticker, review_type, modules, trigger_reason, status, report,
                   ai_risk_level, completed_at)
               values (%s, %s, 'partner', array['L1'], 'analyst_manual', %s, %s, %s,
                       now() - make_interval(days => %s)) returning review_id""",
            (batch, f"{ticker}.JK", status, Jsonb(report), risk, days_ago)).fetchone()["review_id"])


def create(api, tickers=("WIKA", "AKRA"), need=NEED):
    return api.post("/comparisons", json={"tickers": list(tickers), "business_need": need})


def good_narrative():
    def company(ticker):
        claim = {"text": "Arus kas tercatat", "fact_ids": [f"{ticker}.cash_flow"]}
        return {"ticker": ticker, "strengths": [claim], "weaknesses": [claim], "tradeoff": claim, "need_fit": [claim]}

    return {"companies": [company("WIKA.JK"), company("AKRA.JK")],
            "key_differences": [{"text": "Arus kas berbeda", "fact_ids": ["AKRA.JK.cash_flow", "WIKA.JK.cash_flow"]}],
            "llm_usage": [{"step": "comparison", "provider": "openai", "model": "m", "input_tokens": 100,
                           "output_tokens": 20}]}


def test_candidates_use_the_latest_completed_review(api):
    reviewed("AKRA", days_ago=5)
    latest = reviewed("AKRA")
    reviewed("WIKA", status="running")
    rows = api.get("/comparisons/candidates").json()
    assert [(r["ticker"], r["review_id"]) for r in rows] == [("AKRA.JK", latest)]
    assert rows[0]["company_name"] and rows[0]["modules"] == ["L1"]


def test_create_stores_the_facts_and_calls_n8n(api, webhook):
    reviewed("AKRA", cash_flow=77)
    reviewed("WIKA", cash_flow=6)
    created = create(api, tickers=["wika", "AKRA.JK"])
    assert created.status_code == 201 and created.json()["dispatched"] is True
    comparison_id = created.json()["comparison_id"]
    assert webhook == [("http://n8n/webhook/comparison", {"comparison_id": comparison_id}, H)]
    detail = api.get(f"/comparisons/{comparison_id}").json()
    assert detail["status"] == "queued" and detail["tickers"] == ["AKRA.JK", "WIKA.JK"]
    assert detail["business_need"] == NEED and detail["narrative"] is None
    assert detail["facts"]["marks"]["cash_flow"] == {"stronger": ["AKRA.JK"], "weaker": ["WIKA.JK"]}
    reviewed("AKRA", cash_flow=1)   # a later review does not change a stored comparison
    assert api.get(f"/comparisons/{comparison_id}").json()["facts"] == detail["facts"]


def test_create_rejects_what_cannot_be_compared(api):
    reviewed("AKRA")
    assert create(api, tickers=["AKRA"]).status_code == 422
    assert create(api, tickers=["AKRA", "akra.jk"]).status_code == 422
    assert create(api, tickers=["AKRA", "WIKA", "GOTO", "TLKM", "ASII"]).status_code == 422
    assert create(api, need="pendek").status_code == 422
    missing = create(api, tickers=["AKRA", "WIKA"])
    assert missing.status_code == 422 and "WIKA.JK" in json.dumps(missing.json())


def test_an_unreachable_n8n_leaves_facts_and_a_failed_narrative(api):
    reviewed("AKRA")
    reviewed("WIKA")
    created = create(api).json()
    assert created["dispatched"] is False and "N8N_COMPARISON_WEBHOOK_URL" in created["warning"]
    detail = api.get(f"/comparisons/{created['comparison_id']}").json()
    assert detail["status"] == "failed" and detail["facts"]["facts"]


def test_narrative_is_validated_then_stored_once(api, webhook):
    reviewed("AKRA")
    reviewed("WIKA", risk="HIGH")
    url = f"/comparisons/{create(api).json()['comparison_id']}"
    body = good_narrative()
    assert api.post(url + "/narrative", json=body).status_code == 401
    rejected = api.post(url + "/narrative", json=body, headers=H)
    assert rejected.status_code == 422 and "WIKA.JK.risk_level" in json.dumps(rejected.json())

    body["companies"][0]["weaknesses"].append({"text": "Risiko tinggi", "fact_ids": ["WIKA.JK.risk_level"]})
    fenced = "```json\n" + json.dumps(body) + "\n```"
    stored = api.post(url + "/narrative", content=fenced, headers={**H, "Content-Type": "application/json"})
    assert stored.status_code == 200 and stored.json()["status"] == "completed"
    detail = api.get(url).json()
    assert [c["ticker"] for c in detail["narrative"]["companies"]] == ["AKRA.JK", "WIKA.JK"]
    assert detail["llm_usage"]["total_input_tokens"] == 100
    assert api.post(url + "/narrative", json=body, headers=H).status_code == 409


def test_failure_marks_the_narrative_only(api, webhook):
    reviewed("AKRA")
    reviewed("WIKA")
    url = f"/comparisons/{create(api).json()['comparison_id']}"
    assert api.post(url + "/failure", json={"error_message": "boom", "attempts": 3}, headers=H).status_code == 200
    detail = api.get(url).json()
    assert detail["status"] == "failed" and detail["error_message"] == "boom" and detail["facts"]["facts"]
    assert api.get("/comparisons/00000000-0000-0000-0000-000000000000").status_code == 404
