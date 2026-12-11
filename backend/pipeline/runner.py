"""Pipeline orchestration (SPEC §4.2-§4.8, D1.12, D1.13).

One run: prices for every ticker + benchmark in one batch, then per ticker (isolated, one transaction each):
statements -> silver -> gold ratios -> market signals -> score -> change detection.
"""
from __future__ import annotations

import logging
import traceback
import uuid
from datetime import date, datetime
from typing import Any, Optional

import pandas as pd

import config
import db
from db import Jsonb
from pipeline import change_detection, fetch_statements, gold_market, gold_ratios, gold_scores, prices
from pipeline import silver_statements

logger = logging.getLogger(__name__)

_RUN_LOCK_KEY = 815_001  # pg advisory lock id for "start a pipeline run"


class RunAlreadyActive(Exception):
    def __init__(self, run_id: uuid.UUID):
        super().__init__(f"Pipeline run {run_id} is still active")
        self.run_id = run_id


# ---------------------------------------------------------------------------
# Run bookkeeping
# ---------------------------------------------------------------------------
def create_run(trigger: str, tickers: Optional[list[str]], force_refresh: bool) -> uuid.UUID:
    """Insert a queued run, or raise RunAlreadyActive (D1.12: one run at a time)."""
    with db.transaction() as conn:
        conn.execute("select pg_advisory_xact_lock(%s)", (_RUN_LOCK_KEY,))
        active = conn.execute(
            "select run_id from ops.pipeline_runs where status in ('queued','running') order by started_at limit 1"
        ).fetchone()
        if active:
            raise RunAlreadyActive(active["run_id"])
        return conn.execute(
            """insert into ops.pipeline_runs (trigger, requested_tickers, force_refresh, status)
               values (%s, %s, %s, 'queued') returning run_id""",
            (trigger, tickers, force_refresh),
        ).fetchone()["run_id"]


def fail_stale_runs() -> int:
    """D1.13: runs left queued/running after a restart can never finish; mark them failed."""
    with db.transaction() as conn:
        cur = conn.execute(
            """update ops.pipeline_runs set status = 'failed', finished_at = now(),
                      error_message = 'server restarted while the run was active'
               where status in ('queued','running')"""
        )
        return cur.rowcount


def get_run(run_id: uuid.UUID) -> Optional[dict[str, Any]]:
    with db.connection() as conn:
        return conn.execute("select * from ops.pipeline_runs where run_id = %s", (run_id,)).fetchone()


# ---------------------------------------------------------------------------
# Per-ticker steps
# ---------------------------------------------------------------------------
def _statements_step(conn, run_id, ticker: str, force_refresh: bool) -> dict[str, Any]:
    result = fetch_statements.fetch_and_store(conn, run_id, ticker, force_refresh=force_refresh)
    if result["skipped"]:
        return {"statements": "fresh", "silver_changed": False}
    if result["status"] == "failed":
        silver_statements.record_issues(conn, ticker, "statements", result["fetch_id"], [
            {"check_name": "fetch_failed", "severity": "error", "detail": result["error_message"] or "fetch failed"}
        ])
        return {"statements": "failed", "silver_changed": False, "error": result["error_message"]}
    if result["payload_hash"] == result["previous_hash"]:
        return {"statements": "unchanged", "silver_changed": False}
    stored = silver_statements.store(conn, ticker, result["fetch_id"])
    return {"statements": result["status"], "silver_changed": True, **stored, "fetch_id": result["fetch_id"]}


def _ratios_step(conn, ticker: str, silver_changed: bool) -> list[dict[str, Any]]:
    """Recompute gold ratios when silver changed (or none exist yet); return all ratio rows."""
    existing = conn.execute(
        "select count(*) as n from gold.financial_ratios where ticker = %s and calc_version = %s",
        (ticker, config.CALC_VERSION_FIN),
    ).fetchone()["n"]
    if silver_changed or existing == 0:
        periods = silver_statements.load_periods(conn, ticker)
        if periods:
            rows, issues = gold_ratios.compute_all(periods)
            fetch_id = conn.execute(
                """select max(source_fetch_id) as f from silver.financial_line_items where ticker = %s""", (ticker,)
            ).fetchone()["f"]
            if silver_changed:
                silver_statements.record_issues(conn, ticker, "statements", fetch_id, issues)
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into gold.financial_ratios (ticker, frequency, period_end, current_ratio, debt_to_equity,
                           operating_margin, free_cash_flow, fcf_margin, roe, revenue_growth, altman_z, altman_zone,
                           inputs, flags, risk_signal, calc_version, source_fetch_id)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (ticker, frequency, period_end) do update set
                         current_ratio = excluded.current_ratio, debt_to_equity = excluded.debt_to_equity,
                         operating_margin = excluded.operating_margin, free_cash_flow = excluded.free_cash_flow,
                         fcf_margin = excluded.fcf_margin, roe = excluded.roe,
                         revenue_growth = excluded.revenue_growth, altman_z = excluded.altman_z,
                         altman_zone = excluded.altman_zone, inputs = excluded.inputs, flags = excluded.flags,
                         risk_signal = excluded.risk_signal, calc_version = excluded.calc_version,
                         source_fetch_id = excluded.source_fetch_id, computed_at = now()""",
                    [(ticker, r["frequency"], r["period_end"], r["current_ratio"], r["debt_to_equity"],
                      r["operating_margin"], r["free_cash_flow"], r["fcf_margin"], r["roe"], r["revenue_growth"],
                      r["altman_z"], r["altman_zone"], Jsonb(r["inputs"]), Jsonb(r["flags"]), r["risk_signal"], config.CALC_VERSION_FIN, fetch_id)
                     for r in rows],
                )
    return conn.execute(
        "select * from gold.financial_ratios where ticker = %s order by frequency, period_end", (ticker,)
    ).fetchall()


def _shares_outstanding(ratio_rows: list[dict[str, Any]]) -> Optional[float]:
    """D1.6: shares outstanding from the latest balance sheet (any frequency)."""
    for row in sorted(ratio_rows, key=lambda r: r["period_end"], reverse=True):
        shares = (row["inputs"] or {}).get("shares_outstanding")
        if shares:
            return float(shares)
    return None


def _market_step(conn, ticker: str, benchmark: pd.Series, ratio_rows: list[dict[str, Any]]) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]]]:
    """Store signals for new dates; return (new records, all records)."""
    history = prices.load_history(conn, ticker)
    if history.empty:
        return [], []
    signals = gold_market.compute_signals(history, benchmark, _shares_outstanding(ratio_rows))
    records = gold_market.to_records(signals)
    stored = conn.execute(
        """select max(as_of_date) as d, bool_or(calc_version <> %s) as outdated
           from gold.market_signals where ticker = %s""",
        (config.CALC_VERSION_MKT, ticker),
    ).fetchone()
    last = stored["d"]
    new = [r for r in records if last is None or r["as_of_date"] > last]
    # A new calc_version recomputes every stored date from silver (no API call)
    to_write = records if stored["outdated"] else new
    with conn.cursor() as cur:
        cur.executemany(
            f"""insert into gold.market_signals (ticker, as_of_date, {", ".join(gold_market.SIGNAL_COLUMNS)},
                   flags, calc_version)
               values (%s, %s, {", ".join(["%s"] * len(gold_market.SIGNAL_COLUMNS))}, %s, %s)
               on conflict (ticker, as_of_date) do update set
                 {", ".join(f"{c} = excluded.{c}" for c in gold_market.SIGNAL_COLUMNS)},
                 flags = excluded.flags, calc_version = excluded.calc_version, computed_at = now()""",
            [(ticker, r["as_of_date"], *[r[c] for c in gold_market.SIGNAL_COLUMNS], Jsonb(r["flags"]),
              config.CALC_VERSION_MKT) for r in to_write],
        )
    return new, records


def _ratio_as_dict(row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    out = dict(row)
    for key in ("current_ratio", "debt_to_equity", "operating_margin", "free_cash_flow", "fcf_margin", "roe",
                "revenue_growth", "altman_z"):
        out[key] = float(out[key]) if out[key] is not None else None
    return out


def score_targets(stored_version: Optional[str], current_version: str, new_market: list[dict[str, Any]],
                  all_market: list[dict[str, Any]], last_session: date) -> list[dict[str, Any]]:
    """Market rows to score: every new date; only the latest on the first scoring or after a rule change."""
    if stored_version is None:
        return all_market[-1:] if all_market else [{"as_of_date": last_session}]
    if stored_version != current_version:
        return new_market or all_market[-1:]
    return new_market


def _score_step(conn, ticker: str, purpose: str, latest_annual: Optional[dict[str, Any]],
                new_market: list[dict[str, Any]], all_market: list[dict[str, Any]], last_session: date) -> int:
    """Store the scores of the dates chosen by `score_targets`; return how many were written."""
    stored = conn.execute(
        "select calc_version from gold.quant_scores where ticker = %s order by as_of_date desc limit 1", (ticker,)
    ).fetchone()
    targets = score_targets(stored["calc_version"] if stored else None, config.CALC_VERSION_SCORE,
                            new_market, all_market, last_session)
    if not targets:
        return 0
    mismatch = silver_statements.currency_mismatch(conn, ticker)
    financial = _ratio_as_dict(latest_annual)
    rows = []
    for market in targets:
        score = gold_scores.compute_score(financial, market if "close" in market else None, purpose, mismatch)
        rows.append((ticker, market["as_of_date"], score["profile"], score["price_score"], score["risk_score"],
                     score["profitability_score"], score["leverage_score"], score["cash_flow_score"],
                     score["total_score"], score["band"], score["data_coverage"], score["reliable"],
                     Jsonb(score["inputs"]), config.CALC_VERSION_SCORE))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into gold.quant_scores (ticker, as_of_date, profile, price_score, risk_score,
                   profitability_score, leverage_score, cash_flow_score, total_score, band, data_coverage, reliable,
                   inputs, calc_version)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (ticker, as_of_date) do update set
                 profile = excluded.profile, price_score = excluded.price_score, risk_score = excluded.risk_score,
                 profitability_score = excluded.profitability_score, leverage_score = excluded.leverage_score,
                 cash_flow_score = excluded.cash_flow_score, total_score = excluded.total_score, band = excluded.band,
                 data_coverage = excluded.data_coverage, reliable = excluded.reliable, inputs = excluded.inputs,
                 calc_version = excluded.calc_version, computed_at = now()""",
            rows,
        )
    return len(rows)


def _change_step(conn, run_id, ticker: str, ratio_rows: list[dict[str, Any]],
                 all_market: list[dict[str, Any]]) -> list[dict[str, Any]]:
    annual = [r for r in ratio_rows if r["frequency"] == "annual"]
    quarterly = [r for r in ratio_rows if r["frequency"] == "quarterly"]
    latest_annual = max(annual, key=lambda r: r["period_end"]) if annual else None
    current = change_detection.build_state(
        latest_annual["risk_signal"] if latest_annual else None,
        latest_annual["flags"] if latest_annual else [],
        all_market[-1]["flags"] if all_market else [],
        latest_annual["period_end"] if latest_annual else None,
        max(r["period_end"] for r in quarterly) if quarterly else None,
    )
    baseline = conn.execute("select * from gold.evaluation_baselines where ticker = %s", (ticker,)).fetchone()
    events = change_detection.detect(baseline, current)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into gold.risk_change_events (ticker, run_id, event_type, severity, previous, current)
               values (%s, %s, %s, %s, %s, %s)""",
            [(ticker, run_id, e["event_type"], e["severity"], Jsonb(e["previous"]), Jsonb(e["current"]))
             for e in events],
        )
    conn.execute(
        """insert into gold.evaluation_baselines (ticker, financial_risk_signal, financial_flags, market_flags,
               latest_annual_period, latest_quarterly_period, run_id, evaluated_at)
           values (%s, %s, %s, %s, %s, %s, %s, now())
           on conflict (ticker) do update set
             financial_risk_signal = excluded.financial_risk_signal, financial_flags = excluded.financial_flags,
             market_flags = excluded.market_flags, latest_annual_period = excluded.latest_annual_period,
             latest_quarterly_period = excluded.latest_quarterly_period, run_id = excluded.run_id,
             evaluated_at = now()""",
        (ticker, current["financial_risk_signal"], Jsonb(current["financial_flags"]), Jsonb(current["market_flags"]),
         current["latest_annual_period"], current["latest_quarterly_period"], run_id),
    )
    return events


def process_ticker(run_id, ticker: str, purpose: str, force_refresh: bool, benchmark: pd.Series,
                   last_session: date) -> dict[str, Any]:
    with db.transaction() as conn:
        result = _statements_step(conn, run_id, ticker, force_refresh)
        ratio_rows = _ratios_step(conn, ticker, result["silver_changed"])
        new_market, all_market = _market_step(conn, ticker, benchmark, ratio_rows)
        annual = [r for r in ratio_rows if r["frequency"] == "annual"]
        latest_annual = max(annual, key=lambda r: r["period_end"]) if annual else None
        result["market_signals_new"] = len(new_market)
        result["scores_new"] = _score_step(conn, ticker, purpose, latest_annual, new_market, all_market, last_session)
        events = _change_step(conn, run_id, ticker, ratio_rows, all_market)
        result["events"] = [e["event_type"] for e in events]
    return result


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
def _finish(run_id, status: str, total: int, ok: int, failed: int, summary: dict[str, Any],
            error: Optional[str] = None) -> None:
    with db.transaction() as conn:
        conn.execute(
            """update ops.pipeline_runs set status = %s, finished_at = now(), tickers_total = %s, tickers_ok = %s,
                      tickers_failed = %s, summary = %s, error_message = %s where run_id = %s""",
            (status, total, ok, failed, Jsonb(summary), error, run_id),
        )


def execute_run(run_id, now: Optional[datetime] = None) -> str:
    """Run the pipeline for a queued run. Never raises; the final status is stored and returned."""
    summary: dict[str, Any] = {"tickers": {}}
    total = ok = failed = 0
    try:
        with db.transaction() as conn:
            run = conn.execute(
                "update ops.pipeline_runs set status = 'running' where run_id = %s returning *", (run_id,)
            ).fetchone()
            watchlist = conn.execute(
                """select ticker, evaluation_purpose from ops.watchlist
                   where relationship_status <> 'terminated' order by ticker"""
            ).fetchall()
        purposes = {w["ticker"]: w["evaluation_purpose"] for w in watchlist}
        requested = run["requested_tickers"]
        tickers = [t for t in requested if t in purposes] if requested else list(purposes)
        for t in (requested or []):
            if t not in purposes:
                summary["tickers"][t] = {"status": "failed", "error": "ticker is not on the active watchlist"}
                failed += 1
        total = len(tickers) + failed

        with db.transaction() as conn:
            price_summary = prices.update_prices(conn, run_id, tickers, now=now)
            summary["prices"] = price_summary
            benchmark_history = prices.load_history(conn, config.MARKET_BENCHMARK)
        benchmark = benchmark_history["adj_close"].where(
            benchmark_history["adj_close"].notna(), benchmark_history["close"]) if not benchmark_history.empty \
            else pd.Series(dtype=float)
        last_session = date.fromisoformat(price_summary["last_session"])

        for ticker in tickers:
            price_result = price_summary["tickers"].get(ticker, {})
            try:
                result = process_ticker(run_id, ticker, purposes[ticker], run["force_refresh"], benchmark,
                                        last_session)
                result["prices"] = price_result
                if "error" in price_result:
                    result["status"] = "failed"
                    result["error"] = f"price fetch failed: {price_result['error']}"
                    failed += 1
                else:
                    result["status"] = "ok"
                    ok += 1
            except Exception as exc:
                logger.exception("Pipeline failed for %s", ticker)
                result = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "prices": price_result}
                failed += 1
            summary["tickers"][ticker] = result

        status = "succeeded" if failed == 0 else ("failed" if ok == 0 else "partial")
        _finish(run_id, status, total, ok, failed, summary)
        return status
    except Exception as exc:
        logger.exception("Pipeline run %s failed", run_id)
        summary["traceback"] = traceback.format_exc(limit=5)
        _finish(run_id, "failed", total, ok, failed, summary, f"{type(exc).__name__}: {exc}")
        return "failed"

