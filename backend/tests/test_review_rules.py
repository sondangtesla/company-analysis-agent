"""Relationship-concern rule (D2.21), LLM cost (D2.9), shared secret (D2.13), digest HTML (D2.7) and MCP tools."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
import digest
import mcp_server
import relationship
import reviews
from security import SecretRequiredASGI

FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# relationship_concern (D2.21)
# ---------------------------------------------------------------------------
def row(payment=5, delivery=5, incidents=0, conditions="yes"):
    return {"payment_timeliness": payment, "delivery_quality": delivery, "incident_count": incidents,
            "previous_conditions_met": conditions}


@pytest.mark.parametrize("assessment,expected", [
    (row(), None),
    (row(payment=3, delivery=3, incidents=2, conditions="partial"), None),
    (row(conditions="n/a"), None),
    (row(payment=2), "MEDIUM"),
    (row(delivery=2), "MEDIUM"),
    (row(incidents=3), "MEDIUM"),
    (row(payment=1, delivery=1, incidents=9), "MEDIUM"),
    (row(conditions="no"), "HIGH"),
    (row(payment=1, conditions="no"), "HIGH"),
])
def test_concern_rule(assessment, expected):
    assert relationship.concern(assessment)[0] == expected


def test_concern_reasons():
    assert relationship.concern(row(payment=2, incidents=4, conditions="no"))[1] == \
        ["previous_conditions_not_met", "poor_payment_timeliness", "many_incidents"]


# ---------------------------------------------------------------------------
# LLM cost
# ---------------------------------------------------------------------------
def test_usage_cost(monkeypatch):
    monkeypatch.setattr(config, "LLM_PRICE_INPUT_PER_1M", 0.4)
    monkeypatch.setattr(config, "LLM_PRICE_OUTPUT_PER_1M", 1.6)
    monkeypatch.setattr(config, "GEMINI_PRICE_INPUT_PER_1M", None)
    monkeypatch.setattr(config, "EMBEDDING_PRICE_PER_1M", 0.02)
    openai_call = reviews.usage_entry("synthesis", "openai", "gpt-4.1-mini", 1_000_000, 500_000)
    assert openai_call["cost_usd"] == pytest.approx(1.2)
    gemini_call = reviews.usage_entry("document_analysis", "gemini", None, 1000, 10)
    assert gemini_call["cost_usd"] is None
    merged = reviews.merge_usage({"calls": [openai_call]}, [gemini_call,
                                                           reviews.usage_entry("embedding", "embedding", None, 1e6, 0)])
    assert merged["total_cost_usd"] == pytest.approx(1.22)
    assert merged["cost_complete"] is False and merged["total_input_tokens"] == 2_001_000
    assert reviews.merge_usage(None, []) is None


# ---------------------------------------------------------------------------
# Shared secret
# ---------------------------------------------------------------------------
def test_protected_endpoint_requires_the_secret(monkeypatch):
    import main

    client = TestClient(main.app)
    body = {"rows": [{"ticker": "EXCL"}]}
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "")
    assert client.post("/relationship-assessments", json=body).status_code == 503
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "s3cret")
    assert client.post("/relationship-assessments", json=body).status_code == 401
    assert client.post("/relationship-assessments", json=body,
                       headers={"X-Webhook-Secret": "wrong"}).status_code == 401
    for path in ("/watchlist", "/pipeline/run", "/reviews/00000000-0000-0000-0000-000000000000/status",
                 "/reviews/00000000-0000-0000-0000-000000000000/decisions",
                 "/reviews/items/00000000-0000-0000-0000-000000000000/assessment"):
        assert client.post(path, json={}).status_code == 401, path


def test_mcp_endpoint_wrapper(monkeypatch):
    calls = []

    async def inner(scope, receive, send):
        calls.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    from starlette.applications import Starlette
    from starlette.routing import Route

    client = TestClient(Starlette(routes=[Route("/mcp", endpoint=SecretRequiredASGI(inner))]))
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "s3cret")
    assert client.post("/mcp").status_code == 401
    assert client.post("/mcp", headers={"x-webhook-secret": "s3cret"}).text == "ok"
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "")
    assert client.post("/mcp", headers={"x-webhook-secret": ""}).status_code == 503
    assert calls == ["/mcp"]


def test_mcp_tool_list():
    from mcp import Client

    async def names():
        async with Client(mcp_server.server) as client:
            return {t.name for t in (await client.list_tools()).tools}

    assert asyncio.run(names()) == {"get_review_context", "get_module_results", "search_past_insights",
                                    "get_relationship_assessment"}


# ---------------------------------------------------------------------------
# Digest HTML
# ---------------------------------------------------------------------------
def digest_payload():
    def item(ticker, review_type, risk, recommendation, score, band, **extra):
        return {"review_id": f"00000000-0000-0000-0000-00000000000{len(ticker)}", "ticker": f"{ticker}.JK",
                "company_name": f"PT {ticker} Tbk", "review_type": review_type, "modules": ["L1"],
                "risk_level": risk, "recommendation": recommendation, "recommended_conditions": [],
                "total_score": score, "band": band, "headline": f"Headline {ticker}", "key_changes": [],
                "final_decision": None, "report_url": f"http://localhost:3000/reports/{ticker}", **extra}

    rows = [item("EXCL", "partner", "HIGH", "CONTINUE_WITH_CONDITIONS", 35.0, "weak",
                 recommended_conditions=["Jaminan pembayaran"], key_changes=["DER > 2 <naik>"]),
            item("WIKA", "candidate", "HIGH", "DO_NOT_PROCEED", 29.6, "weak"),
            item("AKRA", "candidate", "LOW", "PROCEED", 72.9, "healthy")]
    return {"batch_id": "11111111-1111-1111-1111-111111111111", "created_at": "2026-12-08T10:15:00+07:00",
            "status": "awaiting_decision", "recipient": "analyst@example.com", "subject": "s",
            "needs_decision": rows,
            "fyi": [item("TLKM", "partner", "LOW", "CONTINUE", 66.4, "needs_attention", headline=None)],
            "failed": [{"review_id": "x", "ticker": "GOTO.JK", "company_name": "PT GoTo", "report_url": "u",
                        "error_message": "Gemini timeout"}],
            "automation_note": digest.AUTOMATION_NOTE}


def test_fyi_rule():
    assert digest.is_fyi({"review_type": "partner", "recommendation": "CONTINUE", "risk_level": "LOW"})
    assert not digest.is_fyi({"review_type": "partner", "recommendation": "CONTINUE", "risk_level": "MEDIUM"})
    assert not digest.is_fyi({"review_type": "candidate", "recommendation": "PROCEED", "risk_level": "LOW"})


def test_analyst_alert_is_a_solid_red_box():
    payload = {**digest_payload(), "email_kind": "document_alert", "documents": [
        {"ticker": "WIKA.JK", "status": "pending", "file_name": "SR <2025>.pdf", "page_count": 340,
         "report_url": "http://localhost:3000/reports/abc"},
        {"ticker": "GOTO.JK", "status": "failed", "file_name": "x.pdf", "page_count": 200,
         "report_url": "http://localhost:3000/reports/def"}]}
    html = digest.render_email(payload)
    assert 'bgcolor="#b42318"' in html and "background:#b42318" in html and "color:#ffffff" in html
    assert "Perlu persetujuan analis" in html and "Email keputusan ditahan" in html
    assert "SR &lt;2025&gt;.pdf" in html and "340 halaman" in html and "analisis setelah disetujui gagal" in html
    assert 'href="http://localhost:3000/reports/abc"' in html and "Tinjau dokumen WIKA" in html
    assert "Rekomendasi AI" not in html                      # the alert is not the decision email


def test_decision_email_states_a_declined_document():
    payload = digest_payload()
    payload["needs_decision"][0].update(document_declined=True, modules=["L1", "L2", "L3"])
    html = digest.render_email(payload)
    assert html.count("Dokumen tidak dipakai: rekomendasi ini hanya dari L1 dan L2.") == 1
    assert "Perlu persetujuan analis" not in html


def test_digest_html_snapshot():
    html = digest.render_html(digest_payload())
    assert "DER &gt; 2 &lt;naik&gt;" in html and "<naik>" not in html
    expected = (FIXTURES / "digest_snapshot.html").read_text(encoding="utf-8")
    assert html == expected
