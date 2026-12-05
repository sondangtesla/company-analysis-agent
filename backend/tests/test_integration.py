"""Integration tests against the Neon test branch (TEST_DATABASE_URL). Run with `pytest -m integration`."""
from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import config
import db
import migrate
from pipeline import fetch_statements, prices, runner
import watchlist

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)          # after the 3 Dec IDX close
LAST_SESSION = date(2026, 12, 3)


def seed_row(ticker, status="active_partner", purpose="Strategic Partnership", modules=None):
    return {"ticker": ticker, "company_name": f"{ticker} Tbk", "relationship_status": status,
            "evaluation_purpose": purpose, "deal_value": 10_000_000_000, "analysis_modules": modules}


# ---------------------------------------------------------------------------
# Database, migrations
# ---------------------------------------------------------------------------
def test_select_one(clean_db):
    with db.connection() as conn:
        assert conn.execute("select 1 as one").fetchone()["one"] == 1


def test_migrations_are_idempotent(migrated_db):
    assert migrate.migrate(migrated_db) == []
    with db.connection() as conn:
        tables = {r["t"] for r in conn.execute(
            """select table_schema || '.' || table_name as t from information_schema.tables
               where table_schema in ('ops','bronze','silver','gold','rag','review')""")}
        versions = {r["version"] for r in conn.execute("select version from ops.schema_migrations")}
    assert {"ops.watchlist", "gold.quant_scores", "rag.insights", "review.items", "gold.v_review_suggestions"} <= tables
    assert {"001_init", "002_weak_fundamentals", "003_optional_deal_value", "004_quant_metrics",
            "005_review_backend"} <= versions


# ---------------------------------------------------------------------------
# Watchlist
# ---------------------------------------------------------------------------
def test_watchlist_insert_update_invalid_mix(clean_db):
    rows = [seed_row("TLKM"), seed_row("NOPE"), {**seed_row("ASII"), "deal_value": "abc"}]
    first = watchlist.upsert_rows(rows, price_check=lambda s: s != "NOPE.JK")
    assert [r.intake_status for r in first] == ["added", "invalid_ticker", "error"]
    second = watchlist.upsert_rows([seed_row("TLKM", modules="L1,L3")], price_check=lambda s: True)
    assert second[0].intake_status == "updated"
    entry = watchlist.get_entry("TLKM.JK")
    assert entry["analysis_modules_override"] == ["L1", "L3"]


def test_watchlist_row_without_deal_value(clean_db):
    row = {**seed_row("AKRA", status="candidate"), "deal_value": None}
    assert watchlist.upsert_rows([row], price_check=lambda s: True)[0].intake_status == "added"
    assert watchlist.get_entry("AKRA.JK")["deal_value"] is None


def test_seed_loader(clean_db, monkeypatch):
    from seed import load_seed

    monkeypatch.setattr(watchlist, "has_recent_prices", lambda s: True)
    assert load_seed.load()["added"] == 10
    assert load_seed.load()["updated"] == 10


# ---------------------------------------------------------------------------
# Review suggestions view (D1.10, D1.18)
# ---------------------------------------------------------------------------
def _event(conn, ticker, severity, status="open"):
    conn.execute("""insert into gold.risk_change_events (ticker, event_type, severity, status)
                    values (%s, 'new_high_market_flag', %s, %s)""", (ticker, severity, status))


def _score(conn, ticker, band):
    conn.execute("""insert into gold.quant_scores (ticker, as_of_date, profile, total_score, band, data_coverage,
                        reliable, inputs, calc_version)
                    values (%s, current_date, 'partner', 40, %s, 1, true, '{}', 'score-v1')""", (ticker, band))


def test_review_suggestions(clean_db):
    tickers = ["CAND", "HIGH", "MED", "QTR", "WEAK", "WEAKR", "WEAKE", "OVR", "TERM", "NONE"]
    watchlist.upsert_rows([seed_row(t, status="candidate" if t == "CAND" else "active_partner",
                                    modules="L3" if t == "OVR" else None) for t in tickers],
                          price_check=lambda s: True)
    with db.transaction() as conn:
        conn.execute("update ops.watchlist set last_reviewed_at = now() - interval '60 days' where ticker <> 'CAND.JK'")
        conn.execute("update ops.watchlist set last_reviewed_at = now() - interval '5 days' where ticker = 'WEAKR.JK'")
        conn.execute("update ops.watchlist set next_quarterly_review_at = now() - interval '1 day' where ticker = 'QTR.JK'")
        conn.execute("update ops.watchlist set relationship_status = 'terminated' where ticker = 'TERM.JK'")
        _event(conn, "HIGH.JK", "HIGH")
        _event(conn, "MED.JK", "MEDIUM")
        _event(conn, "WEAKE.JK", "MEDIUM")
        _event(conn, "NONE.JK", "HIGH", status="closed")
        for t in ("WEAK.JK", "WEAKR.JK", "WEAKE.JK", "OVR.JK"):
            _score(conn, t, "weak")
        view = {r["ticker"]: r for r in conn.execute("select * from gold.v_review_suggestions")}

    def check(ticker, modules, reason):
        assert (view[ticker]["suggested_modules"], view[ticker]["trigger_reason"]) == (modules, reason), ticker

    check("CAND.JK", ["L1", "L2", "L3"], "new_candidate")
    check("HIGH.JK", ["L1", "L2", "L3"], "change_detected")
    check("MED.JK", ["L1", "L2"], "change_detected")
    check("QTR.JK", ["L1"], "quarterly")
    check("WEAK.JK", ["L1"], "weak_fundamentals")
    check("WEAKR.JK", None, None)                       # weak but reviewed within 30 days
    check("WEAKE.JK", ["L1", "L2"], "change_detected")  # the event rule wins over weak_fundamentals
    check("OVR.JK", ["L3"], "sheet_override")
    check("NONE.JK", None, None)                        # closed events do not count
    assert "TERM.JK" not in view


def test_trigger_reason_accepts_weak_fundamentals(clean_db):
    watchlist.upsert_rows([seed_row("TLKM")], price_check=lambda s: True)
    with db.transaction() as conn:
        batch = conn.execute("insert into review.batches (status, ticker_count) values ('queued', 1) returning batch_id"
                             ).fetchone()["batch_id"]
        conn.execute("""insert into review.items (batch_id, ticker, review_type, modules, trigger_reason, status)
                        values (%s, 'TLKM.JK', 'partner', array['L1'], 'weak_fundamentals', 'pending')""", (batch,))


# ---------------------------------------------------------------------------
# Pipeline with yfinance mocked
# ---------------------------------------------------------------------------
def _fake_download_factory(calls, drop_after=None):
    def fake(tickers, start, end):
        calls.append((tuple(tickers), start, end))
        sessions = prices.sessions_between(start, end)
        if drop_after:
            sessions = [s for s in sessions if s <= drop_after]
        idx = pd.to_datetime(sessions)
        data = {}
        for i, t in enumerate(tickers):
            base = 1000.0 + 100 * i
            closes = base * (1 + 0.0005 * np.arange(len(idx)))
            for field in ("Open", "High", "Low", "Close", "Adj Close"):
                data[(field, t)] = closes
            data[("Volume", t)] = np.full(len(idx), 1000)
        return pd.DataFrame(data, index=idx)
    return fake


@pytest.fixture()
def mocked_yf(monkeypatch):
    payload = json.loads((FIXTURES / "tlkm_statements.json").read_text(encoding="utf-8"))
    state = {"download_calls": [], "statement_calls": [], "fail": set()}

    def fake_fetch_raw(ticker):
        state["statement_calls"].append(ticker)
        if ticker in state["fail"]:
            raise RuntimeError("simulated yfinance failure")
        return {"status": "success", "error_message": None, **copy.deepcopy(payload)}

    monkeypatch.setattr(prices, "_download", _fake_download_factory(state["download_calls"]))
    monkeypatch.setattr(fetch_statements, "fetch_raw", fake_fetch_raw)
    return state


def _run(**kwargs):
    run_id = runner.create_run("manual", kwargs.get("tickers"), kwargs.get("force_refresh", False))
    status = runner.execute_run(run_id, now=kwargs.get("now", NOW))
    return run_id, status


def test_pipeline_run_then_noop_then_partial(clean_db, mocked_yf):
    watchlist.upsert_rows([seed_row("TLKM"), seed_row("ASII", purpose="Minority Investment")],
                          price_check=lambda s: True)

    run_id, status = _run()
    assert status == "succeeded"
    run = runner.get_run(run_id)
    assert run["tickers_ok"] == 2 and run["summary"]["prices"]["last_session"] == "2026-12-03"
    with db.connection() as conn:
        n_prices = conn.execute("select count(*) n from silver.price_history where ticker = '^JKSE'").fetchone()["n"]
        scores = conn.execute("select ticker, profile, total_score from gold.quant_scores order by ticker").fetchall()
        baselines = conn.execute("select count(*) n from gold.evaluation_baselines").fetchone()["n"]
        events = conn.execute("select count(*) n from gold.risk_change_events").fetchone()["n"]
    assert n_prices > 400
    assert [(s["ticker"], s["profile"]) for s in scores] == [("ASII.JK", "investment"), ("TLKM.JK", "partner")]
    assert baselines == 2 and events == 0                         # D1.9: first evaluation -> baseline only

    # Second run right away: statements fresh, no new session -> no yfinance calls
    calls_before = (len(mocked_yf["download_calls"]), len(mocked_yf["statement_calls"]))
    _, status = _run()
    assert status == "succeeded"
    assert (len(mocked_yf["download_calls"]), len(mocked_yf["statement_calls"])) == calls_before

    # A failing ticker -> partial, recorded per ticker
    mocked_yf["fail"].add("ASII.JK")
    run_id, status = _run(force_refresh=True)
    assert status == "partial"
    summary = runner.get_run(run_id)["summary"]["tickers"]
    assert summary["ASII.JK"]["status"] == "failed" and summary["TLKM.JK"]["status"] == "ok"


def test_price_gap_is_closed_by_next_run(clean_db, mocked_yf):
    watchlist.upsert_rows([seed_row("TLKM")], price_check=lambda s: True)
    _run()
    with db.transaction() as conn:
        conn.execute("delete from silver.price_history where trade_date > '2026-11-25'")
        conn.execute("delete from gold.market_signals where as_of_date > '2026-11-25'")
    _, status = _run()
    assert status == "succeeded"
    start = mocked_yf["download_calls"][-1][1]
    assert start == date(2026, 11, 26)
    with db.connection() as conn:
        last = conn.execute("select max(trade_date) d from silver.price_history where ticker = 'TLKM.JK'").fetchone()["d"]
        sig = conn.execute("select max(as_of_date) d from gold.market_signals where ticker = 'TLKM.JK'").fetchone()["d"]
    assert last == LAST_SESSION and sig == LAST_SESSION


def test_single_run_rule(clean_db):
    run_id = runner.create_run("manual", None, False)
    with pytest.raises(runner.RunAlreadyActive) as exc:
        runner.create_run("schedule", None, False)
    assert exc.value.run_id == run_id
    assert runner.fail_stale_runs() == 1
    runner.create_run("manual", None, False)       # possible again after the stale run is failed


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def test_company_endpoint_shape_and_404(clean_db, mocked_yf):
    from fastapi.testclient import TestClient

    import main

    watchlist.upsert_rows([seed_row("TLKM")], price_check=lambda s: True)
    _run()
    client = TestClient(main.app)          # no context manager: the lifespan (main DB pool) is not started
    body = client.get("/companies/TLKM").json()
    assert {"profile", "ratios", "market_signals", "price_history", "scores", "events", "data_quality_issues",
            "suggestion"} <= set(body)
    assert body["ratios"]["annual"] and body["price_history"][-1]["benchmark_close"] is not None
    assert client.get("/companies/ZZZZ").status_code == 404
    listing = client.get("/watchlist").json()
    assert listing[0]["ticker"] == "TLKM.JK" and listing[0]["total_score"] is not None
    assert client.get("/health").json()["database"] is True


def test_new_calc_version_recomputes_gold_from_silver(clean_db, mocked_yf):
    watchlist.upsert_rows([seed_row("TLKM")], price_check=lambda s: True)
    _run()
    with db.transaction() as conn:
        conn.execute("update gold.market_signals set calc_version = 'mkt-v1', beta_1y = null")
        conn.execute("update gold.financial_ratios set calc_version = 'fin-v1', altman_z = null")
    calls_before = len(mocked_yf["download_calls"])
    _, status = _run()
    assert status == "succeeded" and len(mocked_yf["download_calls"]) == calls_before
    with db.connection() as conn:
        mkt = conn.execute("""select count(*) filter (where calc_version <> %s) old,
                                     count(beta_1y) betas from gold.market_signals""",
                           (config.CALC_VERSION_MKT,)).fetchone()
        fin = conn.execute("select count(*) filter (where calc_version <> %s) old, count(altman_z) z "
                           "from gold.financial_ratios", (config.CALC_VERSION_FIN,)).fetchone()
    assert mkt["old"] == 0 and mkt["betas"] > 0
    assert fin["old"] == 0 and fin["z"] > 0
