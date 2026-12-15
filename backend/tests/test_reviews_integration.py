"""Phase 2 integration tests against the Neon test branch: n8n replaced by test calls (acceptance 2-4)."""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import config
import db
import insights
import main
import reviews
import watchlist
from pipeline import prices
from schemas import CHECKLIST_ITEMS

pytestmark = pytest.mark.integration

SECRET = "integration-secret"
H = {"X-Webhook-Secret": SECRET}


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------
def fake_embed(texts):
    vectors = []
    for text in texts:
        digest = hashlib.sha256(text.encode()).digest()
        vector = [0.01] * config.EMBEDDING_DIMENSIONS
        for i in range(8):
            vector[digest[i] * 6 % config.EMBEDDING_DIMENSIONS] = 1.0
        vectors.append(vector)
    return vectors, 10 * len(texts)


@pytest.fixture()
def api(clean_db, monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", SECRET)
    monkeypatch.setattr(config, "N8N_REVIEW_WEBHOOK_URL", "")
    monkeypatch.setattr(config, "DIGEST_RECIPIENT", "analyst@example.com")
    monkeypatch.setattr(insights, "embed", fake_embed)
    return TestClient(main.app)          # no context manager: the lifespan (main DB pool) is not started


def add(ticker, status="active_partner", report=None, purpose="Strategic Partnership"):
    row = {"ticker": ticker, "company_name": f"PT {ticker} Tbk", "relationship_status": status,
           "evaluation_purpose": purpose, "deal_value": 10_000_000_000, "report_location": report}
    assert watchlist.upsert_rows([row], price_check=lambda s: True)[0].intake_status in ("added", "updated")


def seed_prices(tickers, start=date(2026, 11, 2), end=date(2026, 12, 4), beta=1.2):
    sessions = prices.sessions_between(start, end)
    with db.transaction() as conn:
        fetch = conn.execute(
            """insert into bronze.price_fetches (tickers, start_date, end_date, status)
               values (%s, %s, %s, 'success') returning fetch_id""", (tickers, start, end)).fetchone()["fetch_id"]
        for t in tickers + [config.MARKET_BENCHMARK]:
            step = 0.002 if t == config.MARKET_BENCHMARK else 0.01
            for i, d in enumerate(sessions):
                px = 1000 * (1 + step * i)
                conn.execute("""insert into silver.price_history (ticker, trade_date, close, adj_close, source_fetch_id)
                                values (%s, %s, %s, %s, %s)""", (t, d, px, px, fetch))
        for t in tickers:
            for d in sessions:
                conn.execute("""insert into gold.market_signals (ticker, as_of_date, close, flags, calc_version, beta_1y)
                                values (%s, %s, 1000, '[]', 'mkt-v2', %s)""", (t, d, beta))
            conn.execute("""insert into gold.quant_scores (ticker, as_of_date, profile, total_score, band, data_coverage,
                                reliable, inputs, calc_version)
                            values (%s, %s, 'partner', 35.0, 'weak', 1, true, '{}', 'score-v1')""", (t, end))


def seed_statements(ticker, year=2025, revenue=1.5e13, net_income=-1.2e12, total_assets=8.0e13):
    with db.transaction() as conn:
        fetch = conn.execute(
            """insert into bronze.statement_fetches (ticker, status, yfinance_version) values (%s, 'success', 'test')
               returning fetch_id""", (ticker,)).fetchone()["fetch_id"]
        for statement, label, key, value in (("income_statement", "Total Revenue", "total_revenue", revenue),
                                             ("income_statement", "Net Income", "net_income", net_income),
                                             ("balance_sheet", "Total Assets", "total_assets", total_assets)):
            conn.execute("""insert into silver.financial_line_items (ticker, statement, frequency, period_end,
                                line_item, line_item_key, value, source_fetch_id)
                            values (%s, %s, 'annual', %s, %s, %s, %s, %s)""",
                         (ticker, statement, date(year, 12, 31), label, key, value, fetch))


def open_event(ticker, severity="HIGH"):
    with db.transaction() as conn:
        return conn.execute("""insert into gold.risk_change_events (ticker, event_type, severity)
                               values (%s, 'new_high_financial_flag', %s) returning id""",
                            (ticker, severity)).fetchone()["id"]


def event(event_id):
    with db.connection() as conn:
        return conn.execute("select * from gold.risk_change_events where id = %s", (event_id,)).fetchone()


def web_payload(urls=("https://news.example.com/excl-1", "https://news.example.com/excl-2"),
                dates=("2026-11-16", "2026-11-18T17:00:00+07:00")):
    articles = [{"url": u, "title": f"Artikel {i}", "source": "Kontan", "published_at": d, "relevance": 0.9,
                 "query": "ticker news"} for i, (u, d) in enumerate(zip(urls, dates))]
    articles.append({"url": "https://news.example.com/undated", "title": "Tanpa tanggal", "relevance": 0.7})
    articles.append({"url": "https://news.example.com/other", "title": "Perusahaan lain", "relevance": 0.1})
    insights_ = [{"finding": f"Temuan {i}", "why_it_matters": "Penting untuk kerja sama", "source_url": a["url"]}
                 for i, a in enumerate(articles[:3])]
    return {"articles": articles, "insights": insights_, "main_themes": ["Utang"], "overall_tone": "Negatif",
            "llm_usage": [{"step": "web_research", "provider": "openai", "model": "gpt-4.1-mini",
                           "input_tokens": 1000, "output_tokens": 200}]}


def document_payload():
    return {"fiscal_year": 2025,
            "disclosed_risks": [{"finding": "Risiko utang valas", "why_it_matters": "Beban bunga", "page_number": 45}],
            "narrative_vs_numbers": [{"finding": "Klaim pertumbuhan tidak terlihat", "page_number": 12}],
            "new_insights": [{"finding": "Pemegang saham pengendali berubah", "why_it_matters": "Strategi",
                              "page_number": 7}],
            "figure_checks": [{"metric": "revenue", "report_value": 1.5e13, "page_number": 80},
                              {"metric": "net_income", "report_value": -1.0e12, "page_number": 81},
                              {"metric": "total_assets", "not_found": True}],
            "auditor_opinion": {"opinion": "unqualified", "auditor": "KAP X", "page_number": 70},
            "going_concern": {"doubt": "no"},
            "analyst_checklist": [{"item": item, "status": "not_found"} for item in CHECKLIST_ITEMS],
            "notebook_url": "https://notebooklm.google.com/notebook/abc",
            "report_file_name": "EXCL_AR_2025.pdf"}


def assessment_payload(item, recommendation, risk="HIGH", conditions=None):
    body = {"ticker": item["ticker"].split(".")[0], "review_type": item["review_type"], "modules": item["modules"],
            "trigger_reason": item["trigger_reason"], "risk_level": risk, "headline": f"Headline {item['ticker']}",
            "risk_summary_reason": "Ringkasan risiko.", "key_changes": ["Perubahan 1"],
            "quant_analysis": "Analisis kuantitatif." if "L1" in item["modules"] else None,
            "recommendation": recommendation, "recommended_conditions": conditions or []}
    if item["review_type"] == "partner":
        body["relationship_assessment"] = "Belum ada penilaian internal."
    if "L2" in item["modules"]:
        body["price_news_correlation"] = "Berita negatif diikuti penurunan harga."
    return body


def create(api, items):
    response = api.post("/reviews", json={"items": items})
    assert response.status_code == 201, response.text
    body = response.json()
    return body, {i["ticker"]: i for i in body["items"]}


# ---------------------------------------------------------------------------
# Relationship assessment (step 2.4b)
# ---------------------------------------------------------------------------
def test_relationship_assessments(api):
    for t in ("EXCL", "JSMR", "TLKM"):
        add(t)
    add("AKRA", status="candidate")
    rows = [
        {"ticker": "EXCL", "period": "2026Q4", "payment_timeliness": 2, "delivery_quality": 3, "incident_count": 3,
         "previous_conditions_met": "no", "assessor": "Tim", "sheet_row": 2},
        {"ticker": "JSMR", "period": "2026Q4", "payment_timeliness": 3, "delivery_quality": 2, "incident_count": 1,
         "previous_conditions_met": "partial", "assessor": "Tim", "sheet_row": 3},
        {"ticker": "TLKM", "period": "2026Q4", "payment_timeliness": 5, "delivery_quality": 4, "incident_count": 0,
         "previous_conditions_met": "yes", "assessor": "Tim", "sheet_row": 4},
        {"ticker": "AKRA", "period": "2026Q4", "payment_timeliness": 1, "delivery_quality": 1, "incident_count": 0,
         "previous_conditions_met": "n/a", "assessor": "Tim", "sheet_row": 5},
        {"ticker": "ZZZZ", "period": "2026Q4", "payment_timeliness": 1, "delivery_quality": 1, "incident_count": 0,
         "previous_conditions_met": "n/a", "assessor": "Tim", "sheet_row": 6},
        {"ticker": "TLKM", "period": "Q4", "assessor": "Tim", "sheet_row": 7},
    ]
    assert api.post("/relationship-assessments", json={"rows": rows}).status_code == 401
    body = api.post("/relationship-assessments", json={"rows": rows}, headers=H).json()
    assert [r["intake_status"] for r in body["results"]] == ["added", "added", "added", "error", "error", "error"]
    assert [r["event_severity"] for r in body["results"][:3]] == ["HIGH", "MEDIUM", None]
    assert "only active partners" in body["results"][3]["intake_message"]
    assert (body["added"], body["errors"], body["events_opened"]) == (3, 3, 2)

    with db.connection() as conn:
        events = conn.execute("select ticker, event_type, severity, current from gold.risk_change_events "
                              "order by ticker").fetchall()
        view = {r["ticker"]: r for r in conn.execute("select * from gold.v_review_suggestions")}
    assert [(e["ticker"], e["severity"]) for e in events] == [("EXCL.JK", "HIGH"), ("JSMR.JK", "MEDIUM")]
    assert events[0]["current"]["reasons"] == ["previous_conditions_not_met", "poor_payment_timeliness",
                                               "many_incidents"]
    assert (view["EXCL.JK"]["suggested_modules"], view["EXCL.JK"]["trigger_reason"]) == \
        (["L1", "L2", "L3"], "change_detected")
    assert view["JSMR.JK"]["suggested_modules"] == ["L1", "L2"]
    assert view["TLKM.JK"]["suggested_modules"] is None

    # append-only: a second row keeps the history; the newest wins
    api.post("/relationship-assessments", headers=H, json={"rows": [{**rows[2], "payment_timeliness": 4}]})
    company = api.get("/companies/TLKM").json()
    assert [a["payment_timeliness"] for a in company["relationship_assessments"]] == [4, 5]
    import relationship
    latest = relationship.latest_and_previous("TLKM.JK")
    assert latest["latest"]["payment_timeliness"] == 4 and latest["previous"]["payment_timeliness"] == 5
    assert relationship.latest_and_previous("AKRA.JK") is None


# ---------------------------------------------------------------------------
# Batch creation and hand-off (step 2.4)
# ---------------------------------------------------------------------------
def test_batch_creation_rules_and_dispatch(api, monkeypatch):
    add("EXCL")
    add("AKRA", status="candidate")
    add("TERM")
    with db.transaction() as conn:
        conn.execute("update ops.watchlist set relationship_status = 'terminated' where ticker = 'TERM.JK'")
    event_id = open_event("EXCL.JK")

    assert api.post("/reviews", json={"items": [{"ticker": "TERM", "modules": ["L1"]}]}).status_code == 422
    assert api.post("/reviews", json={"items": [{"ticker": "NOPE", "modules": ["L1"]}]}).status_code == 422
    assert api.post("/reviews", json={"items": [{"ticker": "EXCL", "modules": ["L1"]},
                                                {"ticker": "excl", "modules": ["L2"]}]}).status_code == 422
    assert api.post("/reviews", json={"items": [{"ticker": "EXCL", "modules": []}]}).status_code == 422

    body, items = create(api, [{"ticker": "EXCL", "modules": "L1,L2"}, {"ticker": "AKRA", "modules": ["L1"]}])
    assert body["dispatched"] is False and "N8N_REVIEW_WEBHOOK_URL" in body["warning"]
    assert (items["EXCL.JK"]["review_type"], items["EXCL.JK"]["trigger_reason"]) == ("partner", "change_detected")
    assert (items["AKRA.JK"]["review_type"], items["AKRA.JK"]["trigger_reason"]) == ("candidate", "new_candidate")
    assert items["AKRA.JK"]["suggested_modules"] == ["L1", "L2", "L3"]
    assert event(event_id)["status"] == "in_review"
    assert str(event(event_id)["review_id"]) == str(items["EXCL.JK"]["review_id"])

    conflict = api.post("/reviews", json={"items": [{"ticker": "EXCL", "modules": ["L1"]}]})
    assert conflict.status_code == 409 and conflict.json()["tickers"] == ["EXCL.JK"]

    batch = api.get(f"/reviews/{body['batch_id']}").json()
    assert batch["status"] == "queued" and "N8N_REVIEW_WEBHOOK_URL" in batch["error_message"]
    assert batch["digest"] is None and batch["items"][0]["report_url"].startswith("http://localhost:3000/reports/")

    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"executionId": "42"}

    def fake_post(url, json, headers, timeout):
        calls.append((url, json, headers))
        return FakeResponse()

    monkeypatch.setattr(config, "N8N_REVIEW_WEBHOOK_URL", "http://n8n:5678/webhook/review")
    monkeypatch.setattr(reviews.httpx, "post", fake_post)
    redo = api.post(f"/reviews/{body['batch_id']}/dispatch").json()
    assert redo["dispatched"] is True
    assert calls == [("http://n8n:5678/webhook/review", {"batch_id": body["batch_id"]}, H)]
    batch = api.get(f"/reviews/{body['batch_id']}").json()
    assert batch["error_message"] is None and batch["n8n_execution_id"] == "42"

    assert api.post(f"/reviews/{body['batch_id']}/status", headers=H,
                    json={"status": "running"}).json()["status"] == "running"
    assert api.post(f"/reviews/{body['batch_id']}/status", headers=H,
                    json={"status": "collecting_evidence"}).json()["changed"] is False
    assert api.post(f"/reviews/{body['batch_id']}/dispatch").status_code == 409


def test_failed_batch_reopens_events(api):
    add("EXCL")
    event_id = open_event("EXCL.JK")
    body, _ = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    result = api.post(f"/reviews/{body['batch_id']}/status", headers=H,
                      json={"status": "failed", "error_message": "WF-C crashed"})
    assert result.json()["status"] == "failed"
    assert event(event_id)["status"] == "open"
    assert api.get(f"/reviews/{body['batch_id']}").json()["items"][0]["status"] == "failed"
    assert api.post(f"/reviews/{body['batch_id']}/status", headers=H, json={"status": "running"}).status_code == 409
    create(api, [{"ticker": "EXCL", "modules": ["L1"]}])        # reviewable again


# ---------------------------------------------------------------------------
# Full review: modules, assessment, failure, digest, decisions (steps 2.5-2.10)
# ---------------------------------------------------------------------------
def test_full_review_flow(api):
    add("EXCL", report="https://drive.google.com/file/d/excl")
    add("AKRA", status="candidate")
    add("WIKA", status="candidate")
    seed_prices(["EXCL.JK", "AKRA.JK"])
    seed_statements("EXCL.JK")
    excl_event = open_event("EXCL.JK")
    wika_event = open_event("WIKA.JK")

    body, items = create(api, [{"ticker": "EXCL", "modules": ["L1", "L2", "L3"]},
                               {"ticker": "AKRA", "modules": ["L1", "L2"]},
                               {"ticker": "WIKA", "modules": ["L1"]}])
    batch_id = body["batch_id"]
    excl, akra, wika = items["EXCL.JK"], items["AKRA.JK"], items["WIKA.JK"]

    # module guard rails
    assert api.post(f"/reviews/items/{wika['review_id']}/web-research", headers=H,
                    json=web_payload()).status_code == 409                     # L2 not selected
    assert api.post(f"/reviews/items/{excl['review_id']}/assessment", headers=H,
                    json=assessment_payload(excl, "CONTINUE")).status_code == 409   # L2/L3 outputs missing
    assert api.post(f"/reviews/items/{excl['review_id']}/web-research", json=web_payload()).status_code == 401

    # L2 with the event study
    l2 = api.post(f"/reviews/items/{excl['review_id']}/web-research", headers=H, json=web_payload())
    assert l2.status_code == 200, l2.text
    l2 = l2.json()
    assert (l2["insights_stored"], l2["articles_stored"], l2["articles_excluded"]) == (3, 4, 1)
    study = {a["url"]: a for a in l2["event_study"]}
    first = study["https://news.example.com/excl-1"]                 # Monday 16 Nov
    assert (first["base_date"], first["event_date"]) == ("2026-11-13", "2026-11-16")
    assert first["return_t1"] == pytest.approx((1 + 0.01 * 11) / (1 + 0.01 * 9) - 1, abs=1e-6)
    bench_t1 = (1 + 0.002 * 11) / (1 + 0.002 * 9) - 1
    assert first["abnormal_return_t1"] == pytest.approx(first["return_t1"] - 1.2 * bench_t1, abs=1e-6)
    assert first["beta_used"] == pytest.approx(1.2)
    after_close = study["https://news.example.com/excl-2"]          # Wed 18 Nov 17:00 WIB -> t0 = Thu 19 Nov
    assert after_close["event_date"] == "2026-11-19"
    undated = study["https://news.example.com/undated"]
    assert undated["no_date"] is True and undated["return_t1"] is None

    # L3 with figure checks against yfinance
    l3 = api.post(f"/reviews/items/{excl['review_id']}/document-analysis", headers=H, json=document_payload())
    assert l3.status_code == 200, l3.text
    checks = {c["metric"]: c for c in l3.json()["figure_checks"]}
    assert checks["revenue"]["matches"] is True
    assert checks["net_income"]["matches"] is False and checks["net_income"]["difference_pct"] == \
        pytest.approx(-1.0e12 / -1.2e12 - 1, abs=1e-6)
    assert checks["total_assets"]["matches"] is None

    # assessment checks against the stored item
    wrong = assessment_payload(excl, "CONTINUE", risk="HIGH")
    wrong["modules"] = ["L1"]
    response = api.post(f"/reviews/items/{excl['review_id']}/assessment", headers=H, json=wrong)
    assert response.status_code == 422 and "modules are" in response.text
    bad_enum = api.post(f"/reviews/items/{excl['review_id']}/assessment", headers=H,
                        json=assessment_payload(excl, "PROCEED"))
    assert bad_enum.status_code == 422

    context = reviews.review_context(excl["review_id"])              # what the MCP tool returns
    assert context["gold_snapshot"]["score"]["total_score"] == 35.0
    done = api.post(f"/reviews/items/{excl['review_id']}/assessment", headers=H,
                    json=assessment_payload(excl, "CONTINUE_WITH_CONDITIONS", conditions=["Jaminan bank"]))
    assert done.status_code == 200, done.text
    assert done.json()["batch_status"] is None                       # other items still open

    api.post(f"/reviews/items/{akra['review_id']}/web-research", headers=H,
             json=web_payload(urls=("https://news.example.com/akra-1", "https://news.example.com/excl-1")))
    api.post(f"/reviews/items/{akra['review_id']}/assessment", headers=H,
             json=assessment_payload(akra, "PROCEED", risk="LOW"))
    failed = api.post(f"/reviews/items/{wika['review_id']}/failure", headers=H,
                      json={"error_message": "Synthesis output invalid", "step": "synthesis", "attempts": 3})
    assert failed.json()["batch_status"] == "awaiting_decision"
    assert event(wika_event)["status"] == "open"

    # stored report and dashboard item
    report = api.get(f"/reviews/items/{excl['review_id']}").json()
    assert report["report"]["gold"]["total_score"] == 35.0 and report["report"]["recommended_conditions"] == \
        ["Jaminan bank"]
    assert report["notebook_url"].startswith("https://notebooklm") and len(report["articles"]) == 3
    assert {i["module"] for i in report["insights"]} == {"L2", "L3"}
    assert report["llm_usage"]["total_input_tokens"] == 1000 + 30 + 30   # agent + two embedding calls
    assert report["relationship_assessment"] is None

    # duplicate URL across two tickers: one article, two mappings
    with db.connection() as conn:
        n_articles = conn.execute("select count(*) n from rag.news_articles where url like '%%excl-1'"
                                  ).fetchone()["n"]
        mapped = conn.execute("""select array_agg(t.ticker order by t.ticker) tickers from rag.news_article_tickers t
                                 join rag.news_articles a using (article_id) where a.url like '%%excl-1'"""
                              ).fetchone()["tickers"]
    assert n_articles == 1 and mapped == ["AKRA.JK", "EXCL.JK"]

    # digest
    batch = api.get(f"/reviews/{batch_id}").json()
    assert batch["status"] == "awaiting_decision" and batch["digest_recipient"] == "analyst@example.com"
    assert [r["ticker"] for r in batch["digest"]["needs_decision"]] == ["EXCL.JK", "AKRA.JK"]
    assert batch["digest"]["failed"][0]["ticker"] == "WIKA.JK"
    assert "Perlu keputusan" in batch["digest_html"] and "Tidak dapat diproses" in batch["digest_html"]

    # decisions: invalid ones, then partial, then complete
    url = f"/reviews/{batch_id}/decisions"
    bad = api.post(url, headers=H, json={"decisions": [{"ticker": "AKRA", "final_decision": "CONTINUE"},
                                                       {"ticker": "WIKA", "final_decision": "DO_NOT_PROCEED"}]})
    assert bad.status_code == 422 and "not valid for a candidate" in bad.text and "is failed" in bad.text
    partial = api.post(url, headers=H, json={"decided_by": "lead@example.com", "decisions": [
        {"review_id": excl["review_id"], "final_decision": "CONTINUE_WITH_CONDITIONS", "decision_notes": "OK"}]})
    assert partial.json()["status"] == "awaiting_decision" and partial.json()["pending"] == 1
    again = api.post(url, headers=H, json={"decisions": [{"ticker": "EXCL", "final_decision": "TERMINATE"}]})
    assert again.status_code == 422 and "already decided" in again.text
    final = api.post(url, headers=H, json={"decisions": [{"ticker": "AKRA", "final_decision": "PROCEED"}]}).json()
    assert final["status"] == "decided" and final["decided_by"] == "analyst@example.com"

    entry = {t: watchlist.get_entry(t) for t in ("EXCL.JK", "AKRA.JK", "WIKA.JK")}
    assert entry["AKRA.JK"]["relationship_status"] == "active_partner"
    assert entry["EXCL.JK"]["next_quarterly_review_at"] - entry["EXCL.JK"]["last_reviewed_at"] == timedelta(days=90)
    assert entry["WIKA.JK"]["last_reviewed_at"] is None
    assert event(excl_event)["status"] == "closed" and event(wika_event)["status"] == "open"
    with db.connection() as conn:
        decided = conn.execute("select decided_by from review.items where review_id = %s",
                               (excl["review_id"],)).fetchone()["decided_by"]
    assert decided == "lead@example.com"
    assert api.post(url, headers=H, json={"decisions": [{"ticker": "AKRA", "final_decision": "PROCEED"}]}
                    ).status_code == 409


def test_terminate_and_do_not_proceed(api):
    add("EXCL")
    add("WIKA", status="candidate")
    _, items = create(api, [{"ticker": "EXCL", "modules": ["L1"]}, {"ticker": "WIKA", "modules": ["L1"]}])
    for ticker, rec in (("EXCL.JK", "TERMINATE"), ("WIKA.JK", "DO_NOT_PROCEED")):
        item = items[ticker]
        assert api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H,
                        json=assessment_payload(item, rec)).status_code == 200
    batch_id = next(iter(items.values()))["review_id"]
    with db.connection() as conn:
        batch_id = conn.execute("select batch_id from review.items where review_id = %s", (batch_id,)
                                ).fetchone()["batch_id"]
    api.post(f"/reviews/{batch_id}/decisions", headers=H, json={"decisions": [
        {"ticker": "EXCL", "final_decision": "TERMINATE"}, {"ticker": "WIKA", "final_decision": "DO_NOT_PROCEED"}]})
    excl, wika = watchlist.get_entry("EXCL.JK"), watchlist.get_entry("WIKA.JK")
    assert excl["relationship_status"] == "terminated" and excl["terminated_at"] is not None
    assert excl["next_quarterly_review_at"] is None
    assert wika["relationship_status"] == "candidate" and wika["next_quarterly_review_at"] is None
    assert api.post("/reviews", json={"items": [{"ticker": "EXCL", "modules": ["L1"]}]}).status_code == 422


def test_l3_without_report_location_is_a_diligence_gap(api):
    add("AKRA", status="candidate")
    _, items = create(api, [{"ticker": "AKRA", "modules": ["L1", "L3"]}])
    item = items["AKRA.JK"]
    response = api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H,
                        json=assessment_payload(item, "PROCEED", risk="MEDIUM"))
    assert response.status_code == 200, response.text
    report = api.get(f"/reviews/items/{item['review_id']}").json()["report"]
    assert "No annual report location" in report["diligence_gaps"][0]
    assert reviews.module_results(item["review_id"])["report_location_missing"] is True


def test_failed_l3_keeps_the_item_running_as_a_diligence_gap(api):
    add("WIKA", status="candidate", report="https://drive.example.com/wika-ar-2025.pdf")
    _, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    item = items["WIKA.JK"]
    response = api.post(f"/reviews/items/{item['review_id']}/failure", headers=H,
                        json={"error_message": "Gemini error: too many requests", "step": "document_analysis",
                              "attempts": 3})
    assert response.status_code == 200, response.text
    assert response.json()["continue_without_l3"] is True
    results = reviews.module_results(item["review_id"])
    assert "too many requests" in results["document_analysis_error"]
    response = api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H,
                        json=assessment_payload(item, "PROCEED", risk="MEDIUM"))
    assert response.status_code == 200, response.text
    detail = api.get(f"/reviews/items/{item['review_id']}").json()
    assert detail["status"] == "completed"
    assert detail["report"]["diligence_gaps"][0].startswith("Annual report analysis failed:")


def test_other_step_failure_still_fails_the_item(api):
    add("WIKA", status="candidate", report="https://drive.example.com/wika-ar-2025.pdf")
    _, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    item = items["WIKA.JK"]
    api.post(f"/reviews/items/{item['review_id']}/failure", headers=H,
             json={"error_message": "boom", "step": "synthesis"})
    assert api.get(f"/reviews/items/{item['review_id']}").json()["status"] == "failed"


def test_same_pdf_reuses_the_stored_l3_result(api):
    add("WIKA", status="candidate", report="https://drive.example.com/wika-ar-2025.pdf")
    body, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    first = items["WIKA.JK"]["review_id"]
    url = f"/reviews/items/{first}/document-analysis"
    none = api.post(f"{url}/reuse", headers=H, json={"report_file_md5": "aaa"})
    assert none.status_code == 200 and none.json()["reused"] is False
    assert api.post(url, headers=H, json={**document_payload(), "report_file_md5": "aaa"}).status_code == 200
    item = items["WIKA.JK"]
    api.post(f"/reviews/items/{first}/assessment", headers=H, json=assessment_payload(item, "PROCEED", risk="LOW"))
    api.post(f"/reviews/{body['batch_id']}/decisions", headers=H,
             json={"decisions": [{"ticker": "WIKA", "final_decision": "PROCEED"}]})

    _, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    second = items["WIKA.JK"]["review_id"]
    other = api.post(f"/reviews/items/{second}/document-analysis/reuse", headers=H, json={"report_file_md5": "bbb"})
    assert other.json()["reused"] is False
    same = api.post(f"/reviews/items/{second}/document-analysis/reuse", headers=H,
                    json={"report_file_md5": "aaa", "report_file_name": "WIKA_AR_2025.pdf"})
    assert same.status_code == 200, same.text
    assert same.json()["reused"] is True and same.json()["reused_from"] == first
    detail = api.get(f"/reviews/items/{second}").json()
    assert detail["document_analysis"]["fiscal_year"] == 2025
    assert detail["document_analysis_reused_from"] == first
    assert detail["notebook_url"] == "https://notebooklm.google.com/notebook/abc"
    with db.connection() as conn:
        copies = conn.execute("select count(*) as n from rag.insights where review_id = %s", (second,)).fetchone()
    assert copies["n"] == 0


def test_cited_pages_are_stored_as_pages_of_the_original_report(api):
    add("WIKA", status="candidate", report="https://drive.example.com/wika-ar-2025.pdf")
    _, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    review_id = items["WIKA.JK"]["review_id"]
    url = f"/reviews/items/{review_id}/document-analysis"
    cut = {"page_map": list(range(101, 201)), "total_pages": 400, "sections_found": ["statements", "notes"],
           "sections_missing": ["mda"], "sections_cut": [], "trimmed": True, "method": "model_fallback"}

    short = api.post(url, headers=H, json={**document_payload(), "page_selection": {**cut, "page_map": [101, 102]}})
    assert short.status_code == 422 and "disclosed_risks[0]" in short.text
    stored = api.post(url, headers=H, json={**document_payload(), "page_selection": cut})
    assert stored.status_code == 200, stored.text
    assert stored.json()["figure_checks"][0]["page_number"] == 180
    analysis = api.get(f"/reviews/items/{review_id}").json()["document_analysis"]
    assert analysis["disclosed_risks"][0]["page_number"] == 145
    assert analysis["page_selection"]["sections_missing"] == ["mda"]
    assert analysis["page_selection"]["method"] == "model_fallback"
    assert [row["item"] for row in analysis["analyst_checklist"]] == list(CHECKLIST_ITEMS)
    with db.connection() as conn:
        rows = conn.execute("select page_number from rag.insights where review_id = %s", (review_id,)).fetchall()
    assert sorted(row["page_number"] for row in rows) == [107, 112, 145]


def test_reuse_skips_results_without_a_checklist(api):
    add("WIKA", status="candidate", report="https://drive.example.com/wika-ar-2025.pdf")
    body, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    item = items["WIKA.JK"]
    first = item["review_id"]
    url = f"/reviews/items/{first}/document-analysis"
    assert api.post(url, headers=H, json={**document_payload(), "report_file_md5": "aaa"}).status_code == 200
    api.post(f"/reviews/items/{first}/assessment", headers=H, json=assessment_payload(item, "PROCEED", risk="LOW"))
    api.post(f"/reviews/{body['batch_id']}/decisions", headers=H,
             json={"decisions": [{"ticker": "WIKA", "final_decision": "PROCEED"}]})
    with db.transaction() as conn:                         # as stored before the checklist existed
        conn.execute("update review.items set document_analysis = document_analysis - 'analyst_checklist' "
                     "where review_id = %s", (first,))

    _, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    second = items["WIKA.JK"]["review_id"]
    answer = api.post(f"/reviews/items/{second}/document-analysis/reuse", headers=H, json={"report_file_md5": "aaa"})
    assert answer.status_code == 200 and answer.json()["reused"] is False


# ---------------------------------------------------------------------------
# Insights: earlier reviews only (step 2.7, D2.16)
# ---------------------------------------------------------------------------
def _review_with_l2(api, ticker, urls):
    body, items = create(api, [{"ticker": ticker, "modules": ["L2"]}])
    item = items[f"{ticker}.JK"]
    assert api.post(f"/reviews/items/{item['review_id']}/web-research", headers=H,
                    json=web_payload(urls=urls)).status_code == 200
    api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H,
             json=assessment_payload(item, "CONTINUE", risk="LOW"))
    api.post(f"/reviews/{body['batch_id']}/decisions", headers=H,
             json={"decisions": [{"ticker": ticker, "final_decision": "CONTINUE"}]})
    return item["review_id"]


def test_search_past_insights_earlier_reviews_only(api):
    add("EXCL")
    add("TLKM")
    first = _review_with_l2(api, "EXCL", ("https://a.example.com/1", "https://a.example.com/2"))
    _review_with_l2(api, "TLKM", ("https://t.example.com/1", "https://t.example.com/2"))
    second = _review_with_l2(api, "EXCL", ("https://a.example.com/3", "https://a.example.com/4"))

    query = insights.insight_text("Temuan 0", "Penting untuk kerja sama")     # same text as a stored insight
    earlier = insights.search_past("EXCL.JK", query, str(second))
    assert earlier and {str(r["review_id"]) for r in earlier} == {str(first)}
    assert len(earlier) == 3 and earlier[0]["finding"] == "Temuan 0"
    assert earlier[0]["similarity"] == pytest.approx(1.0)
    assert insights.search_past("EXCL.JK", query, str(first)) == []
    everything = insights.search_past("EXCL.JK", query)
    assert {str(r["review_id"]) for r in everything} == {str(first), str(second)}
    assert len(insights.search_past("EXCL.JK", "x", top_k=2)) == 2


# ---------------------------------------------------------------------------
# MCP server over HTTP with the shared secret (step 2.9, acceptance 3)
# ---------------------------------------------------------------------------
def test_mcp_tools_over_http(api):
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    import mcp_server

    add("EXCL")
    seed_prices(["EXCL.JK"])
    _, items = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    review_id = str(items["EXCL.JK"]["review_id"])

    async def session(headers):
        transport = httpx2.ASGITransport(app=main.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://api", headers=headers) as http:
            async with Client(streamable_http_client("http://api/mcp", http_client=http)) as client:
                tools = {t.name for t in (await client.list_tools()).tools}
                context = await client.call_tool("get_review_context", {"review_id": review_id})
                modules = await client.call_tool("get_module_results", {"review_id": review_id})
                assessment = await client.call_tool("get_relationship_assessment", {"ticker": "EXCL"})
                past = await client.call_tool("search_past_insights", {"ticker": "EXCL", "query": "utang",
                                                                       "review_id": review_id})
                return tools, context, modules, assessment, past

    async def unauthorised():
        transport = httpx2.ASGITransport(app=main.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://api") as http:
            return (await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})).status_code

    async def run():
        async with mcp_server.server.session_manager.run():
            return await session(H), await unauthorised()

    (tools, context, modules, assessment, past), status = asyncio.run(run())
    assert status == 401
    assert tools == {"get_review_context", "get_module_results", "search_past_insights",
                     "get_relationship_assessment"}
    assert context.structured_content["gold_snapshot"]["score"]["total_score"] == 35.0
    assert modules.structured_content["web_research"] is None
    assert assessment.structured_content["assessment"] is None
    assert past.structured_content["results"] == []
    with db.connection() as conn:
        stored = conn.execute("select gold_snapshot from review.items where review_id = %s", (review_id,)
                              ).fetchone()["gold_snapshot"]
    assert stored["score"]["total_score"] == 35.0


# ---------------------------------------------------------------------------
# Phase 3 backend adjustments (D3.8-D3.11, D3.13)
# ---------------------------------------------------------------------------
def test_price_news_correlation_on_assessment(api):
    add("EXCL")
    seed_prices(["EXCL.JK"])
    _, items = create(api, [{"ticker": "EXCL", "modules": ["L2"]}])
    item = items["EXCL.JK"]
    assert api.post(f"/reviews/items/{item['review_id']}/web-research", headers=H,
                    json={**web_payload(), "price_news_correlation": "x"}).status_code == 422   # moved (D3.9)
    assert api.post(f"/reviews/items/{item['review_id']}/web-research", headers=H, json=web_payload()).status_code == 200
    missing = {**assessment_payload(item, "CONTINUE", risk="LOW"), "price_news_correlation": None}
    response = api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H, json=missing)
    assert response.status_code == 422 and "price_news_correlation" in response.text
    done = api.post(f"/reviews/items/{item['review_id']}/assessment", headers=H,
                    json=assessment_payload(item, "CONTINUE", risk="LOW"))
    assert done.status_code == 200, done.text
    report = api.get(f"/reviews/items/{item['review_id']}").json()["report"]
    assert report["price_news_correlation"].startswith("Berita negatif")


def test_fenced_agent_output_is_accepted(api):
    add("EXCL")
    _, items = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    item = items["EXCL.JK"]
    raw = "```json\n" + json.dumps(assessment_payload(item, "CONTINUE", risk="LOW")) + "\n```"
    response = api.post(f"/reviews/items/{item['review_id']}/assessment", content=raw,
                        headers={**H, "Content-Type": "application/json"})
    assert response.status_code == 200, response.text
    broken = api.post("/reviews/items/00000000-0000-0000-0000-000000000000/assessment", content="Berikut JSON: {",
                      headers={**H, "Content-Type": "application/json"})
    assert broken.status_code == 422                                   # prose is not stripped


def test_email_sent_at(api):
    add("EXCL")
    body, items = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    batch_id = body["batch_id"]
    assert api.post(f"/reviews/{batch_id}/email-sent").status_code == 401
    assert api.post(f"/reviews/{batch_id}/email-sent", headers=H).status_code == 409      # still processing
    api.post(f"/reviews/items/{items['EXCL.JK']['review_id']}/assessment", headers=H,
             json=assessment_payload(items["EXCL.JK"], "CONTINUE", risk="LOW"))
    sent = api.post(f"/reviews/{batch_id}/email-sent", headers=H)
    assert sent.status_code == 200 and sent.json()["email_sent_at"]
    assert api.get(f"/reviews/{batch_id}").json()["email_sent_at"] == sent.json()["email_sent_at"]
    assert api.post("/reviews/00000000-0000-0000-0000-000000000000/email-sent", headers=H).status_code == 404


def test_failed_n8n_execution_fails_its_batch(api):
    add("EXCL")
    event_id = open_event("EXCL.JK")
    body, _ = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    batch_id = body["batch_id"]
    assert api.post("/reviews/executions/4242/failed", headers=H).status_code == 404
    api.post(f"/reviews/{batch_id}/status", headers=H,
             json={"status": "collecting_evidence", "n8n_execution_id": "4242"})
    failed = api.post("/reviews/executions/4242/failed", headers=H, json={"error_message": "C1 crashed"})
    assert failed.json() == {"batch_id": batch_id, "status": "failed", "changed": True}
    batch = api.get(f"/reviews/{batch_id}").json()
    assert batch["error_message"] == "C1 crashed" and batch["items"][0]["status"] == "failed"
    assert event(event_id)["status"] == "open"
    again = api.post("/reviews/executions/4242/failed", headers=H)
    assert again.status_code == 200 and again.json()["changed"] is False


def test_processing_timeout(api):
    add("EXCL")
    event_id = open_event("EXCL.JK")
    body, _ = create(api, [{"ticker": "EXCL", "modules": ["L1"]}])
    batch_id = body["batch_id"]
    with db.transaction() as conn:                         # queued long ago, but never started: no timeout
        conn.execute("update review.batches set created_at = now() - interval '2 hours' where batch_id = %s",
                     (batch_id,))
    assert api.get(f"/reviews/{batch_id}").json()["status"] == "queued"
    api.post(f"/reviews/{batch_id}/status", headers=H, json={"status": "collecting_evidence"})
    api.post(f"/reviews/{batch_id}/status", headers=H, json={"status": "running"})
    with db.transaction() as conn:
        started = conn.execute("select processing_started_at from review.batches where batch_id = %s",
                               (batch_id,)).fetchone()["processing_started_at"]
        assert started is not None
        conn.execute("update review.batches set processing_started_at = now() - make_interval(mins => %s) "
                     "where batch_id = %s", (config.REVIEW_TIMEOUT_MINUTES + 1, batch_id))
    batch = api.get(f"/reviews/{batch_id}").json()
    assert batch["status"] == "failed" and "timed out" in batch["error_message"]
    assert event(event_id)["status"] == "open"
    create(api, [{"ticker": "EXCL", "modules": ["L1"]}])        # reviewable again


# ---------------------------------------------------------------------------
# Analyst approval for a report the page selection cannot handle (l3_approval_design.md)
# ---------------------------------------------------------------------------
def approval_request(md5="aaa"):
    return {"file_md5": md5, "file_name": "WIKA_SR_2025.pdf", "page_count": 340, "size_bytes": 7_200_000,
            "reason": "no_statements"}


def waiting_review(api):
    """A completed review (batch awaiting a decision) whose document waits for approval."""
    add("WIKA", status="candidate", report="https://drive.example.com/wika")
    body, items = create(api, [{"ticker": "WIKA", "modules": ["L1", "L3"]}])
    item = items["WIKA.JK"]
    url = f"/reviews/items/{item['review_id']}"
    answer = api.post(f"{url}/document-approval-request", headers=H, json=approval_request())
    assert answer.status_code == 200 and answer.json()["approved"] is False, answer.text
    done = api.post(f"{url}/assessment", headers=H, json=assessment_payload(item, "PROCEED", risk="LOW"))
    assert done.status_code == 200, done.text
    return body["batch_id"], item, url


def approval(api, url):
    return api.get(url).json()["document_approval"]


def gaps(api, url):
    return " | ".join(api.get(url).json()["report"]["diligence_gaps"])


@pytest.fixture()
def followup(monkeypatch):
    """Stands in for the n8n follow-up webhook; returns the calls it received."""
    calls = []

    class Accepted:
        def raise_for_status(self):
            return None

    def post(url, json, headers, timeout):
        calls.append((url, json, headers))
        return Accepted()

    monkeypatch.setattr(config, "N8N_FOLLOWUP_WEBHOOK_URL", "http://n8n:5678/webhook/document-followup")
    monkeypatch.setattr(reviews.httpx, "post", post)
    return calls


def test_decision_email_waits_for_the_document(api, followup, monkeypatch):
    monkeypatch.setattr(config, "ANALYST_RECIPIENT", "analis@example.test")
    monkeypatch.setattr(config, "DIGEST_RECIPIENT", "bos@example.test")
    batch_id, item, url = waiting_review(api)
    assert api.post(f"{url}/document-approval-request", json=approval_request()).status_code == 401
    assert "waiting for analyst approval" in gaps(api, url)
    row = approval(api, url)
    assert (row["status"], row["page_count"], row["reason"]) == ("pending", 340, "no_statements")
    assert (row["estimated_tokens"], row["quota_left"]) == (340 * 560, 3)
    assert row["can_approve"] is True and row["can_decline"] is True

    batch = api.get(f"/reviews/{batch_id}").json()            # what WF-C sends now: the analyst alert
    assert (batch["email_kind"], batch["digest_recipient"]) == ("document_alert", "analis@example.test")
    assert batch["digest"]["subject"].startswith("Perlu persetujuan analis")
    assert "Email keputusan ditahan" in batch["digest_html"] and item["review_id"] in batch["digest_html"]
    assert batch["items"][0]["document_approval_status"] == "pending"
    sent = api.post(f"/reviews/{batch_id}/email-sent", headers=H)
    assert sent.status_code == 200 and sent.json()["email_sent_at"] is None, sent.text

    refused = api.post(f"/reviews/{batch_id}/decide", json={"decisions": [
        {"review_id": item["review_id"], "final_decision": "PROCEED"}]})
    assert refused.status_code == 422 and "waits for its document" in refused.text
    assert approval(api, url)["status"] == "pending"

    assert api.post(f"{url}/document-approval", json={"approve": False}).status_code == 200
    batch = api.get(f"/reviews/{batch_id}").json()            # now the decision email is due
    assert (batch["email_kind"], batch["digest_recipient"]) == ("decision_digest", "bos@example.test")
    assert "Dokumen tidak dipakai" in batch["digest_html"] and batch["email_sent_at"] is None
    assert api.post(f"/reviews/{batch_id}/email-sent", headers=H).json()["email_sent_at"]
    decided = api.post(f"/reviews/{batch_id}/decide", json={"decisions": [
        {"review_id": item["review_id"], "final_decision": "PROCEED"}]})
    assert decided.status_code == 200, decided.text


def test_declining_still_stands_when_the_email_step_cannot_start(api, monkeypatch):
    monkeypatch.setattr(config, "N8N_FOLLOWUP_WEBHOOK_URL", "")
    _, _, url = waiting_review(api)
    answer = api.post(f"{url}/document-approval", json={"approve": False}).json()
    assert answer["status"] == "declined" and "N8N_FOLLOWUP_WEBHOOK_URL" in answer["warning"]
    assert approval(api, url)["status"] == "declined"


def test_declined_document_is_final_for_the_review(api, followup):
    _, _, url = waiting_review(api)
    answer = api.post(f"{url}/document-approval", json={"approve": False})
    assert answer.status_code == 200 and answer.json()["status"] == "declined", answer.text
    assert "declined" in gaps(api, url) and "waiting" not in gaps(api, url)
    assert api.post(f"{url}/document-approval", json={"approve": True}).status_code == 409
    assert [body for _, body, _ in followup] == [{"review_id": url.rsplit("/", 1)[1], "action": "decline"}]


def test_approval_runs_the_follow_up_and_updates_the_conclusion(api, followup):
    batch_id, item, url = waiting_review(api)
    answer = api.post(f"{url}/document-approval", json={"approve": True})
    assert answer.status_code == 200 and answer.json()["status"] == "running", answer.text
    assert followup == [("http://n8n:5678/webhook/document-followup",
                         {"review_id": item["review_id"], "action": "approve", "approved_file_md5": "aaa"}, H)]
    assert approval(api, url)["quota_left"] == 2
    assert "being analysed" in gaps(api, url) and "waiting" not in gaps(api, url)

    decide = {"decisions": [{"review_id": item["review_id"], "final_decision": "PROCEED"}]}
    blocked = api.post(f"/reviews/{batch_id}/decide", json=decide)
    assert blocked.status_code == 422 and "waits for its document" in blocked.text

    # what C2 and C3 call during the follow-up, on a completed item
    assert api.post(f"{url}/document-approval-request", headers=H, json=approval_request()).json()["approved"] is True
    reuse = api.post(f"{url}/document-analysis/reuse", headers=H, json={"report_file_md5": "aaa"})
    assert reuse.status_code == 200 and reuse.json()["reused"] is False
    new = assessment_payload(item, "DO_NOT_PROCEED", risk="HIGH")
    assert api.post(f"{url}/assessment", headers=H, json=new).status_code == 409        # no document stored yet
    stored = api.post(f"{url}/document-analysis", headers=H, json={**document_payload(), "report_file_md5": "aaa"})
    assert stored.status_code == 200, stored.text
    assert api.get(url).json()["status"] == "completed"
    done = api.post(f"{url}/assessment", headers=H, json=new)
    assert done.status_code == 200, done.text

    detail = api.get(url).json()
    assert (detail["status"], detail["ai_risk_level"]) == ("completed", "HIGH")
    row = detail["document_approval"]
    assert (row["status"], row["previous_risk_level"], row["previous_recommendation"]) == ("done", "LOW", "PROCEED")
    assert detail["report"]["diligence_gaps"] == []
    assert api.post(f"{url}/document-analysis", headers=H, json=document_payload()).status_code == 409
    assert api.post(f"/reviews/{batch_id}/decide", json=decide).status_code == 200


def test_failed_follow_up_keeps_the_first_conclusion_and_can_be_retried(api, followup):
    _, item, url = waiting_review(api)
    api.post(f"{url}/document-approval", json={"approve": True})
    assert api.post(f"{url}/document-analysis", headers=H, json=document_payload()).status_code == 200
    failed = api.post(f"{url}/failure", headers=H, json={"error_message": "C3 broke", "step": "synthesis"})
    assert failed.status_code == 200 and failed.json()["status"] == "completed", failed.text

    detail = api.get(url).json()
    assert (detail["status"], detail["ai_risk_level"], detail["error_message"]) == ("completed", "LOW", None)
    assert detail["document_approval"]["status"] == "failed" and "failed" in gaps(api, url)
    assert detail["document_approval"]["can_approve"] is True

    assert api.post(f"{url}/document-approval", json={"approve": True}).json()["status"] == "running"
    assert approval(api, url)["quota_left"] == 2                      # the same file counts once
    assert api.post(f"{url}/document-analysis", headers=H, json=document_payload()).status_code == 200
    with db.connection() as conn:
        stored = conn.execute("select count(*) as n from rag.insights where review_id = %s",
                              (item["review_id"],)).fetchone()["n"]
    assert stored == 3                                                # the second run does not add them again


def test_unreachable_n8n_does_not_use_the_allowance(api, monkeypatch):
    monkeypatch.setattr(config, "N8N_FOLLOWUP_WEBHOOK_URL", "")
    _, _, url = waiting_review(api)
    answer = api.post(f"{url}/document-approval", json={"approve": True})
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "failed" and "N8N_FOLLOWUP_WEBHOOK_URL" in answer.json()["warning"]
    row = approval(api, url)
    assert (row["status"], row["quota_left"], row["approved_at"]) == ("failed", 3, None)


def test_the_monthly_allowance_runs_out(api, followup):
    _, item, url = waiting_review(api)
    with db.transaction() as conn:
        for md5 in ("b", "c", "d"):
            conn.execute("""insert into review.document_approvals (review_id, file_md5, file_name, page_count,
                                size_bytes, reason, status, requested_at, approved_at)
                            values (%s, %s, 'x.pdf', 300, 1, 'no_notes', 'closed', now() - interval '1 day', now())""",
                         (item["review_id"], md5))
    row = approval(api, url)
    assert (row["quota_left"], row["can_approve"], row["can_decline"]) == (0, False, True)
    refused = api.post(f"{url}/document-approval", json={"approve": True})
    assert refused.status_code == 409 and "used up" in refused.text
    assert followup == []


def test_a_newer_file_needs_a_new_approval(api, followup):
    _, _, url = waiting_review(api)
    api.post(f"{url}/document-approval", json={"approve": True})
    other = api.post(f"{url}/document-approval-request", headers=H, json=approval_request("bbb"))
    assert other.status_code == 200 and other.json()["approved"] is False, other.text
    row = approval(api, url)
    assert (row["status"], row["quota_left"]) == ("pending", 2)       # the first approval still counts
    assert api.post(f"{url}/document-analysis", headers=H, json=document_payload()).status_code == 409


def test_a_stuck_follow_up_expires_and_can_be_declined(api, followup):
    batch_id, item, url = waiting_review(api)
    api.post(f"{url}/document-approval", json={"approve": True})
    with db.transaction() as conn:
        conn.execute("update review.document_approvals set approved_at = now() - interval '16 minutes'")
    assert approval(api, url)["status"] == "failed" and "failed" in gaps(api, url)
    assert api.post(f"{url}/assessment", headers=H,
                    json=assessment_payload(item, "PROCEED", risk="LOW")).status_code == 409
    choice = {"decisions": [{"review_id": item["review_id"], "final_decision": "PROCEED"}]}
    assert api.post(f"/reviews/{batch_id}/decide", json=choice).status_code == 422     # still open: failed
    assert api.post(f"{url}/document-approval", json={"approve": False}).status_code == 200
    decided = api.post(f"/reviews/{batch_id}/decide", json=choice)
    assert decided.status_code == 200, decided.text


def test_a_review_without_a_request_has_no_approval(api):
    add("AKRA", status="candidate")
    _, items = create(api, [{"ticker": "AKRA", "modules": ["L1"]}])
    detail = api.get(f"/reviews/items/{items['AKRA.JK']['review_id']}").json()
    assert detail["document_approval"] is None
    answer = api.post(f"/reviews/items/{items['AKRA.JK']['review_id']}/document-approval", json={"approve": True})
    assert answer.status_code == 404
