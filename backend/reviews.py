"""Workflow 2 backend: batches, hand-off to n8n, module outputs, final assessment, decisions (SPEC §5).

Lifecycle (D2.1, D2.6):
  POST /reviews          -> batch `queued`, items `pending`, open events -> `in_review`, n8n webhook called
  n8n status reports     -> `collecting_evidence` / `running`; the first one sets `processing_started_at`,
                            and a batch still processing after REVIEW_TIMEOUT_MINUTES is marked `failed` (D3.8)
  module outputs         -> item `running`
  n8n execution error    -> `failed` through WF-D (D3.11)
  assessment / failure   -> item `completed` / `failed`; when every item is finished the batch becomes
                            `awaiting_decision` (`failed` when every item failed)
  document approval      -> a completed item takes document-analysis, assessment and failure again while the
                            follow-up of an approved file is running (l3_approval_design.md)
  decisions              -> item final decision, watchlist status and dates, events `closed`;
                            the batch becomes `decided` when every completed item has a decision
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import httpx

import config
import db
import digest
import document_approvals as approvals
import insights
import news
import relationship
import security
from db import Jsonb, jsonable
from pipeline.gold_ratios import ALIASES
from schemas import (RECOMMENDATIONS, AssessmentOut, BatchStatusIn, DecisionsIn, DocumentAnalysisOut,
                     DocumentApprovalIn, DocumentApprovalRequestIn, DocumentReuseIn,
                     ExecutionFailedIn, FailureIn, LlmUsageIn, ReviewItemIn, WebResearchOut, normalize_url)
from watchlist import normalize_symbol

logger = logging.getLogger(__name__)

UNFINISHED_BATCH = ("queued", "collecting_evidence", "running", "awaiting_decision")
RUNNING_BATCH = ("queued", "collecting_evidence", "running")
PROCESSING_BATCH = ("collecting_evidence", "running")
STATUS_ORDER = {"queued": 0, "collecting_evidence": 1, "running": 2}
TRIGGER_REASONS = ("new_candidate", "change_detected", "weak_fundamentals", "quarterly", "analyst_manual")


# ---------------------------------------------------------------------------
# Errors mapped to HTTP responses in main.py
# ---------------------------------------------------------------------------
class ReviewError(Exception):
    status_code = 400

    def __init__(self, detail: Any, **extra: Any):
        super().__init__(str(detail))
        self.detail = detail
        self.extra = extra


class NotFound(ReviewError):
    status_code = 404


class Conflict(ReviewError):
    status_code = 409


class Invalid(ReviewError):
    status_code = 422


class Upstream(ReviewError):
    status_code = 502


def report_url(review_id) -> str:
    return f"{config.DASHBOARD_BASE_URL}/reports/{review_id}"


# ---------------------------------------------------------------------------
# LLM usage and cost (D2.9)
# ---------------------------------------------------------------------------
def _prices(provider: str) -> tuple[Optional[float], Optional[float]]:
    if provider == "openai":
        return config.LLM_PRICE_INPUT_PER_1M, config.LLM_PRICE_OUTPUT_PER_1M
    if provider == "gemini":
        return config.GEMINI_PRICE_INPUT_PER_1M, config.GEMINI_PRICE_OUTPUT_PER_1M
    return config.EMBEDDING_PRICE_PER_1M, 0.0          # embedding


def usage_entry(step: str, provider: str, model: Optional[str], input_tokens: int, output_tokens: int) -> dict:
    price_in, price_out = _prices(provider)
    cost = None
    if price_in is not None and (output_tokens == 0 or price_out is not None):
        cost = round(input_tokens / 1e6 * price_in + output_tokens / 1e6 * (price_out or 0.0), 6)
    return {"step": step, "provider": provider, "model": model, "input_tokens": input_tokens,
            "output_tokens": output_tokens, "cost_usd": cost}


def merge_usage(current: Optional[dict], entries: list[dict]) -> Optional[dict]:
    calls = list((current or {}).get("calls", [])) + entries
    if not calls:
        return current
    known = [c["cost_usd"] for c in calls if c["cost_usd"] is not None]
    return {"calls": calls,
            "total_input_tokens": sum(c["input_tokens"] for c in calls),
            "total_output_tokens": sum(c["output_tokens"] for c in calls),
            "total_cost_usd": round(sum(known), 6) if known else None,
            "cost_complete": len(known) == len(calls)}


def _entries(usage: Optional[list[LlmUsageIn]]) -> list[dict]:
    return [usage_entry(u.step, u.provider, u.model, u.input_tokens, u.output_tokens) for u in usage or []]


# ---------------------------------------------------------------------------
# Gold snapshot (stored once per review by get_review_context)
# ---------------------------------------------------------------------------
def build_gold_snapshot(conn, ticker: str) -> dict[str, Any]:
    score = conn.execute(
        """select as_of_date, profile, price_score, risk_score, profitability_score, leverage_score,
                  cash_flow_score, total_score, band, data_coverage, reliable, calc_version
           from gold.quant_scores where ticker = %s order by as_of_date desc limit 1""", (ticker,)).fetchone()
    annual = conn.execute(
        """select period_end, current_ratio, debt_to_equity, operating_margin, free_cash_flow, fcf_margin, roe,
                  revenue_growth, altman_z, altman_zone, flags, risk_signal, calc_version
           from gold.financial_ratios where ticker = %s and frequency = 'annual'
           order by period_end desc limit 3""", (ticker,)).fetchall()
    quarterly = conn.execute(
        """select period_end, current_ratio, debt_to_equity, operating_margin, free_cash_flow, fcf_margin, roe,
                  revenue_growth, altman_z, altman_zone, flags, risk_signal
           from gold.financial_ratios where ticker = %s and frequency = 'quarterly'
           order by period_end desc limit 1""", (ticker,)).fetchone()
    market = conn.execute(
        """select as_of_date, close, return_1m, return_3m, return_1y, max_drawdown_90d, volatility_30d,
                  volatility_30d_median_1y, benchmark_return_1m, benchmark_return_3m, benchmark_return_1y,
                  beta_1y, relative_volatility, relative_drawdown_90d, market_cap, flags, calc_version
           from gold.market_signals where ticker = %s order by as_of_date desc limit 1""", (ticker,)).fetchone()
    events = conn.execute(
        """select id, detected_at, event_type, severity, status, previous, current
           from gold.risk_change_events where ticker = %s and status in ('open', 'in_review')
           order by detected_at""", (ticker,)).fetchall()
    latest = annual[0] if annual else None
    flags = list((latest or {}).get("flags") or []) + list((market or {}).get("flags") or [])
    return jsonable({
        "ticker": ticker,
        "snapshot_at": datetime.now(timezone.utc),
        "benchmark": config.MARKET_BENCHMARK,
        "currency": config.MARKET_CURRENCY,
        "score": score,
        "ratios": {"annual": annual, "latest_quarter": quarterly},
        "market_signals": market,
        "flags": flags,
        "risk_signal": (latest or {}).get("risk_signal"),
        "events": events,
    })


def gold_numbers(snapshot: Optional[dict]) -> Optional[dict]:
    """The gold block injected into the stored report (never produced by the LLM)."""
    if not snapshot:
        return None
    score = snapshot.get("score") or {}
    annual = (snapshot.get("ratios") or {}).get("annual") or []
    return {
        "snapshot_at": snapshot.get("snapshot_at"),
        "total_score": score.get("total_score"), "band": score.get("band"),
        "score_reliable": score.get("reliable"), "data_coverage": score.get("data_coverage"),
        "aspect_scores": {k: score.get(f"{k}_score") for k in ("price", "risk", "profitability", "leverage",
                                                                "cash_flow")},
        "score_as_of": score.get("as_of_date"),
        "latest_annual_ratios": annual[0] if annual else None,
        "market_signals": snapshot.get("market_signals"),
        "flags": snapshot.get("flags"), "risk_signal": snapshot.get("risk_signal"),
        "events": snapshot.get("events"),
    }


# ---------------------------------------------------------------------------
# Batch creation and hand-off (D2.1-D2.3, D2.6, D2.10)
# ---------------------------------------------------------------------------
def _trigger_reason(entry: dict, suggestion: Optional[dict], has_open_events: bool) -> str:
    reason = (suggestion or {}).get("trigger_reason")
    if reason in TRIGGER_REASONS:
        return reason
    if entry["relationship_status"] == "candidate" and entry["last_reviewed_at"] is None:
        return "new_candidate"
    if has_open_events:
        return "change_detected"
    return "analyst_manual"


def create_batch(items: list[ReviewItemIn]) -> dict[str, Any]:
    symbols = [normalize_symbol(i.ticker) for i in items]
    duplicates = sorted({s for s in symbols if symbols.count(s) > 1})
    if duplicates:
        raise Invalid(f"Duplicate tickers in the request: {', '.join(duplicates)}")

    with db.transaction() as conn:
        conn.execute("select pg_advisory_xact_lock(hashtext('review.create_batch'))")
        _expire_overdue(conn)
        entries = {r["ticker"]: r for r in conn.execute(
            "select ticker, relationship_status, last_reviewed_at from ops.watchlist where ticker = any(%s)",
            (symbols,))}
        unknown = [s for s in symbols if s not in entries]
        if unknown:
            raise Invalid(f"Not on the watchlist: {', '.join(unknown)}", tickers=unknown)
        terminated = [s for s in symbols if entries[s]["relationship_status"] == "terminated"]
        if terminated:
            raise Invalid(f"Terminated tickers cannot be reviewed: {', '.join(terminated)}", tickers=terminated)
        busy = [r["ticker"] for r in conn.execute(
            """select distinct i.ticker from review.items i join review.batches b using (batch_id)
               where i.ticker = any(%s) and b.status = any(%s) and i.final_decision is null
                 and i.status not in ('failed', 'cancelled') order by 1""", (symbols, list(UNFINISHED_BATCH)))]
        if busy:
            raise Conflict(f"Already in an unfinished batch: {', '.join(busy)}", tickers=busy)

        suggestions = {r["ticker"]: r for r in conn.execute(
            "select ticker, suggested_modules, trigger_reason from gold.v_review_suggestions where ticker = any(%s)",
            (symbols,))}
        open_events = {r["ticker"] for r in conn.execute(
            "select distinct ticker from gold.risk_change_events where ticker = any(%s) and status = 'open'",
            (symbols,))}
        batch_id = conn.execute("insert into review.batches (status, ticker_count) values ('queued', %s) "
                                "returning batch_id", (len(symbols),)).fetchone()["batch_id"]
        created = []
        for item, symbol in zip(items, symbols):
            entry, suggestion = entries[symbol], suggestions.get(symbol)
            review_type = "candidate" if entry["relationship_status"] == "candidate" else "partner"
            reason = _trigger_reason(entry, suggestion, symbol in open_events)
            row = conn.execute(
                """insert into review.items (batch_id, ticker, review_type, modules, suggested_modules,
                       trigger_reason, status)
                   values (%s, %s, %s, %s, %s, %s, 'pending')
                   returning review_id, ticker, review_type, modules, suggested_modules, trigger_reason, status""",
                (batch_id, symbol, review_type, list(item.modules), (suggestion or {}).get("suggested_modules"),
                 reason),
            ).fetchone()
            conn.execute("""update gold.risk_change_events set status = 'in_review', review_id = %s
                            where ticker = %s and status = 'open'""", (row["review_id"], symbol))
            created.append(row)

    dispatch_result = dispatch(batch_id)
    return {"batch_id": batch_id, "status": "queued", "items": created, **dispatch_result}


def dispatch(batch_id) -> dict[str, Any]:
    """Call the n8n review webhook; failures leave the batch `queued` with `error_message` (D2.2)."""
    error = None
    execution_id = None
    if not config.N8N_REVIEW_WEBHOOK_URL:
        error = "N8N_REVIEW_WEBHOOK_URL is not configured"
    else:
        try:
            response = httpx.post(config.N8N_REVIEW_WEBHOOK_URL, json={"batch_id": str(batch_id)},
                                  headers=security.outbound_headers(), timeout=config.N8N_WEBHOOK_TIMEOUT)
            response.raise_for_status()
            try:
                body = response.json()
            except ValueError:
                body = None
            if isinstance(body, dict):
                execution_id = str(body.get("executionId") or body.get("execution_id") or "") or None
        except httpx.HTTPError as exc:
            error = f"n8n webhook call failed: {type(exc).__name__}: {exc}"
    with db.transaction() as conn:
        conn.execute("update review.batches set error_message = %s, n8n_execution_id = coalesce(%s, n8n_execution_id) "
                     "where batch_id = %s", (error, execution_id, batch_id))
    if error:
        logger.warning("Batch %s not dispatched: %s", batch_id, error)
        return {"dispatched": False, "warning": f"{error}. Retry with POST /reviews/{batch_id}/dispatch."}
    return {"dispatched": True, "warning": None}


def redispatch(batch_id: UUID) -> dict[str, Any]:
    with db.connection() as conn:
        batch = conn.execute("select status from review.batches where batch_id = %s", (batch_id,)).fetchone()
    if batch is None:
        raise NotFound(f"Batch {batch_id} not found")
    if batch["status"] != "queued":
        raise Conflict(f"Batch {batch_id} is {batch['status']}; only queued batches can be dispatched")
    return {"batch_id": batch_id, "status": "queued", **dispatch(batch_id)}


# ---------------------------------------------------------------------------
# Reading batches and items
# ---------------------------------------------------------------------------
ITEM_LIST_SQL = """
select i.review_id, i.ticker, w.company_name, w.evaluation_purpose, w.deal_value, w.report_location,
       i.review_type, i.modules, i.suggested_modules, i.trigger_reason, i.status, i.ai_risk_level,
       i.ai_recommendation, i.final_decision, i.decision_notes, i.decided_by, i.decided_at, i.error_message,
       i.notebook_url, i.created_at, i.completed_at,
       (select a.status from review.document_approvals a where a.review_id = i.review_id
        order by a.requested_at desc limit 1) as document_approval_status
from review.items i join ops.watchlist w using (ticker)
where i.batch_id = %s order by i.ticker
"""


def list_batches(limit: int = 50) -> list[dict[str, Any]]:
    expire_overdue_batches()
    with db.connection() as conn:
        return conn.execute(
            """select b.*, count(i.*) filter (where i.status = 'completed') as completed,
                      count(i.*) filter (where i.status = 'failed') as failed,
                      count(i.*) filter (where i.final_decision is not null) as decided,
                      array_agg(i.ticker order by i.ticker) as tickers
               from review.batches b left join review.items i using (batch_id)
               group by b.batch_id order by b.created_at desc limit %s""", (limit,)).fetchall()


def get_batch(batch_id: UUID) -> dict[str, Any]:
    expire_overdue_batches()
    with db.connection() as conn:
        batch = conn.execute("select * from review.batches where batch_id = %s", (batch_id,)).fetchone()
        if batch is None:
            raise NotFound(f"Batch {batch_id} not found")
        items = conn.execute(ITEM_LIST_SQL, (batch_id,)).fetchall()
        for item in items:
            item["report_url"] = report_url(item["review_id"])
        result = {**batch, "items": items, "digest_recipient": config.DIGEST_RECIPIENT or None,
                  "digest": None, "digest_html": None, "email_kind": None}
        if batch["status"] in ("awaiting_decision", "decided"):
            payload = digest.build_payload(conn, batch_id)
            result["digest"] = payload                      # the email that is due: decision digest or analyst alert
            result["digest_html"] = digest.render_email(payload)
            result["digest_recipient"] = payload["recipient"]
            result["email_kind"] = payload["email_kind"]
    return result


def _item(conn, review_id, for_update: bool = False) -> dict[str, Any]:
    row = conn.execute(
        f"""select i.*, b.status as batch_status, w.company_name, w.evaluation_purpose, w.deal_value,
                   w.report_location, w.relationship_status
            from review.items i join review.batches b using (batch_id) join ops.watchlist w using (ticker)
            where i.review_id = %s {'for update of i' if for_update else ''}""", (review_id,)).fetchone()
    if row is None:
        raise NotFound(f"Review item {review_id} not found")
    return row


def get_item(review_id: UUID) -> dict[str, Any]:
    """Full report for the dashboard report page."""
    with db.transaction() as conn:
        approvals.expire_stuck(conn)
        item = _item(conn, review_id)
        approval = approvals.view(conn, item)
        articles = news.review_articles(conn, review_id)
        stored_insights = conn.execute(
            """select insight_id, module, finding, why_it_matters, source_url, article_id, page_number, published_at,
                      created_at from rag.insights where review_id = %s order by module, insight_id""",
            (review_id,)).fetchall()
        events = conn.execute(
            """select id, detected_at, event_type, severity, status from gold.risk_change_events
               where review_id = %s order by detected_at""", (review_id,)).fetchall()
    assessment = relationship.latest_and_previous(item["ticker"]) if item["review_type"] == "partner" else None
    item.pop("batch_status", None)
    gold = (item.get("report") or {}).get("gold") or gold_numbers(item.get("gold_snapshot"))
    return {**item, "gold": gold, "report_url": report_url(review_id), "articles": articles, "insights": stored_insights,
            "events": events, "relationship_assessment": assessment, "document_approval": approval}


# ---------------------------------------------------------------------------
# Batch status from n8n (D2.1, D2.19)
# ---------------------------------------------------------------------------
def _reopen_events(conn, batch_id) -> None:
    """Events of items that will not get a decision go back to `open` for the next review."""
    conn.execute(
        """update gold.risk_change_events e set status = 'open'
           from review.items i where e.review_id = i.review_id and i.batch_id = %s
             and e.status = 'in_review' and i.final_decision is null""", (batch_id,))


def _fail_batch(conn, batch_id, message: str, execution_id: Optional[str] = None) -> None:
    """Batch -> `failed`; unfinished items fail with it and their events go back to `open`."""
    conn.execute("update review.batches set status = 'failed', error_message = %s, "
                 "n8n_execution_id = coalesce(%s, n8n_execution_id) where batch_id = %s",
                 (message, execution_id, batch_id))
    conn.execute("""update review.items set status = 'failed', error_message = coalesce(error_message, %s)
                    where batch_id = %s and status in ('pending', 'running')""", (message, batch_id))
    _reopen_events(conn, batch_id)


def _expire_overdue(conn) -> list[UUID]:
    """D3.8: a batch still processing REVIEW_TIMEOUT_MINUTES after its first status report is marked failed."""
    approvals.expire_stuck(conn)
    rows = conn.execute(
        """select batch_id from review.batches
           where status = any(%s) and processing_started_at < now() - make_interval(mins => %s)
           for update skip locked""", (list(PROCESSING_BATCH), config.REVIEW_TIMEOUT_MINUTES)).fetchall()
    for row in rows:
        _fail_batch(conn, row["batch_id"],
                    f"Review timed out: still processing after {config.REVIEW_TIMEOUT_MINUTES} minutes")
        logger.warning("Batch %s timed out", row["batch_id"])
    return [r["batch_id"] for r in rows]


def expire_overdue_batches() -> list[UUID]:
    with db.transaction() as conn:
        return _expire_overdue(conn)


def set_status(batch_id: UUID, body: BatchStatusIn) -> dict[str, Any]:
    with db.transaction() as conn:
        _expire_overdue(conn)
        batch = conn.execute("select status from review.batches where batch_id = %s for update",
                             (batch_id,)).fetchone()
        if batch is None:
            raise NotFound(f"Batch {batch_id} not found")
        current = batch["status"]
        if body.status == "failed":
            if current not in RUNNING_BATCH:
                raise Conflict(f"Batch {batch_id} is {current}; it can no longer be marked failed")
            _fail_batch(conn, batch_id, body.error_message or "Reported failed by n8n", body.n8n_execution_id)
            return {"batch_id": batch_id, "status": "failed", "changed": True}
        if current not in STATUS_ORDER:
            if current in ("decided", "failed", "cancelled"):
                raise Conflict(f"Batch {batch_id} is {current}")
            return {"batch_id": batch_id, "status": current, "changed": False}
        if STATUS_ORDER[body.status] < STATUS_ORDER[current]:
            return {"batch_id": batch_id, "status": current, "changed": False}
        conn.execute("update review.batches set status = %s, n8n_execution_id = coalesce(%s, n8n_execution_id), "
                     "processing_started_at = coalesce(processing_started_at, now()) "
                     "where batch_id = %s", (body.status, body.n8n_execution_id, batch_id))
        return {"batch_id": batch_id, "status": body.status, "changed": current != body.status}


def fail_execution(execution_id: str, body: ExecutionFailedIn) -> dict[str, Any]:
    """WF-D branch (D3.11): the n8n execution of WF-C failed; fail its batch while it is still processing.
    A batch that already finished processing is left unchanged (200, changed false)."""
    with db.transaction() as conn:
        batch = conn.execute(
            """select batch_id, status from review.batches where n8n_execution_id = %s
               order by created_at desc limit 1 for update""", (execution_id,)).fetchone()
        if batch is None:
            raise NotFound(f"No batch is linked to n8n execution {execution_id}")
        if batch["status"] not in RUNNING_BATCH:
            return {"batch_id": batch["batch_id"], "status": batch["status"], "changed": False}
        _fail_batch(conn, batch["batch_id"], body.error_message or f"n8n execution {execution_id} failed")
    return {"batch_id": batch["batch_id"], "status": "failed", "changed": True}


CANCEL_MESSAGE = "Cancelled from the dashboard"


def _stop_execution(execution_id: str) -> str:
    """D4.20: stop the WF-C execution through the n8n public API; its sub-workflows stop with it.
    Returns `stopped` or `not_running` (finished or unknown to n8n); raises Upstream when n8n cannot be asked."""
    if not config.N8N_API_KEY:
        raise Upstream("N8N_API_KEY is not configured, so the n8n execution cannot be stopped")
    try:
        response = httpx.post(f"{config.N8N_API_BASE_URL}/executions/{execution_id}/stop",
                              headers={"X-N8N-API-KEY": config.N8N_API_KEY}, timeout=config.N8N_WEBHOOK_TIMEOUT)
    except httpx.HTTPError as exc:
        raise Upstream(f"n8n could not be reached to stop execution {execution_id}: {exc}") from exc
    if response.status_code in (404, 409):
        return "not_running"
    if response.status_code >= 400:
        raise Upstream(f"n8n answered {response.status_code} when stopping execution {execution_id}: "
                       f"{response.text[:300]}")
    return "stopped"


def cancel_batch(batch_id: UUID) -> dict[str, Any]:
    """D4.20: stop a batch that is still processing. The n8n execution is stopped first, so a batch is only
    marked `cancelled` when n8n has stopped (or was not running it); unfinished items are cancelled with it,
    finished items keep their results, and the events of undecided items go back to `open`."""
    with db.transaction() as conn:
        batch = conn.execute("select status, n8n_execution_id from review.batches where batch_id = %s for update",
                             (batch_id,)).fetchone()
        if batch is None:
            raise NotFound(f"Batch {batch_id} not found")
        if batch["status"] not in RUNNING_BATCH:
            raise Conflict(f"Batch {batch_id} is {batch['status']}; only a batch that is still processing "
                           f"can be cancelled")
        execution = batch["n8n_execution_id"]
        n8n = _stop_execution(execution) if execution else "not_started"
        conn.execute("update review.batches set status = 'cancelled', error_message = %s where batch_id = %s",
                     (CANCEL_MESSAGE, batch_id))
        conn.execute("""update review.items set status = 'cancelled', error_message = %s, completed_at = now()
                        where batch_id = %s and status in ('pending', 'running')""", (CANCEL_MESSAGE, batch_id))
        _reopen_events(conn, batch_id)
    logger.info("Batch %s cancelled (n8n execution %s: %s)", batch_id, execution, n8n)
    return {"batch_id": batch_id, "status": "cancelled", "n8n_execution_id": execution, "n8n": n8n}


def mark_email_sent(batch_id: UUID) -> dict[str, Any]:
    """D3.10: WF-C reports that it is sending the digest; recorded each time it is (re)sent. While a document is
    open the email is the analyst alert, which is not recorded."""
    with db.transaction() as conn:
        if approvals.open_documents(conn, batch_id):
            row = conn.execute("select batch_id, status, email_sent_at from review.batches where batch_id = %s",
                               (batch_id,)).fetchone()
            return dict(row)
        row = conn.execute(
            """update review.batches set email_sent_at = now() where batch_id = %s and status = 'awaiting_decision'
               returning batch_id, status, email_sent_at""", (batch_id,)).fetchone()
        if row is None:
            batch = conn.execute("select status from review.batches where batch_id = %s", (batch_id,)).fetchone()
            if batch is None:
                raise NotFound(f"Batch {batch_id} not found")
            raise Conflict(f"Batch {batch_id} is {batch['status']}; the digest is sent when it awaits a decision")
    return dict(row)


def _followup(conn, item: dict) -> Optional[dict[str, Any]]:
    """The approval whose follow-up may still write to this completed item, if any."""
    if item["status"] != "completed" or item["batch_status"] != "awaiting_decision" or item["final_decision"]:
        return None
    approvals.expire_stuck(conn)
    row = approvals.current(conn, item["review_id"])
    return row if row and row["status"] == "running" else None


def _check_writable(item: dict, module: Optional[str] = None, followup: Optional[dict] = None) -> None:
    if followup is None:
        if item["batch_status"] not in RUNNING_BATCH:
            raise Conflict(f"Batch is {item['batch_status']}; review item {item['review_id']} cannot change")
        if item["status"] not in ("pending", "running"):
            raise Conflict(f"Review item {item['review_id']} is already {item['status']}")
    if module and module not in item["modules"]:
        raise Conflict(f"Module {module} was not selected for review item {item['review_id']} "
                       f"(modules: {', '.join(item['modules'])})")


def _complete_batch_if_done(conn, batch_id) -> Optional[str]:
    counts = conn.execute(
        """select count(*) filter (where status in ('pending', 'running')) as open,
                  count(*) filter (where status = 'completed') as completed
           from review.items where batch_id = %s""", (batch_id,)).fetchone()
    if counts["open"]:
        return None
    status = "awaiting_decision" if counts["completed"] else "failed"
    updated = conn.execute(
        """update review.batches set status = %s,
               error_message = case when %s = 'failed' then 'Every review item failed' else error_message end
           where batch_id = %s and status = any(%s) returning status""",
        (status, status, batch_id, list(RUNNING_BATCH))).fetchone()
    if updated and status == "failed":
        _reopen_events(conn, batch_id)
    return updated["status"] if updated else None


# ---------------------------------------------------------------------------
# L2 web research (SPEC §5.3)
# ---------------------------------------------------------------------------
def store_web_research(review_id: UUID, out: WebResearchOut) -> dict[str, Any]:
    with db.connection() as conn:
        item = _item(conn, review_id)
    _check_writable(item, "L2")
    ticker = item["ticker"]

    texts = [insights.insight_text(i.finding, i.why_it_matters) for i in out.insights]
    vectors, tokens = insights.embed(texts)
    usage = _entries(out.llm_usage)
    if tokens:
        usage.append(usage_entry("embedding", "embedding", config.OPENAI_EMBEDDING_MODEL, tokens, 0))

    relevant = [a for a in out.articles if a.relevance >= config.L2_MIN_RELEVANCE]
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        _check_writable(item, "L2")
        ids = news.store_articles(conn, ticker, out.articles)
        conn.execute("delete from review.evidence where review_id = %s", (review_id,))
        for article in relevant:
            conn.execute("insert into review.evidence (review_id, article_id) values (%s, %s) "
                         "on conflict do nothing", (review_id, ids[normalize_url(article.url)]))
        returns = news.compute_event_study(
            conn, ticker, [(ids[normalize_url(a.url)], a.published_at) for a in relevant])
        by_url = {normalize_url(a.url): a for a in out.articles}
        rows = []
        for insight in out.insights:
            key = normalize_url(insight.source_url)
            article = by_url[key]
            rows.append({"finding": insight.finding, "why_it_matters": insight.why_it_matters,
                         "source_url": article.url, "article_id": ids[key],
                         "published_at": news.published_timestamp(insight.published_at or article.published_at)})
        stored = insights.store(conn, review_id, ticker, "L2", rows, vectors)
        payload = out.model_dump(mode="json", exclude={"llm_usage"})
        conn.execute("""update review.items set web_research = %s, status = 'running', llm_usage = %s
                        where review_id = %s""",
                     (Jsonb(payload), Jsonb(merge_usage(item["llm_usage"], usage)), review_id))

    articles = []
    for article in relevant:
        article_id = ids[normalize_url(article.url)]
        r = returns.get(article_id, {})
        articles.append({"article_id": article_id, "url": article.url, "title": article.title,
                         "published_at": article.published_at, "relevance": article.relevance,
                         "no_date": article.published_at is None,
                         **{k: r.get(k) for k in ("base_date", "event_date", "return_t1", "return_t5",
                                                  "abnormal_return_t1", "abnormal_return_t5", "beta_used")}})
    return jsonable({"review_id": review_id, "status": "stored", "insights_stored": stored,
                     "articles_stored": len(out.articles), "articles_excluded": len(out.articles) - len(relevant),
                     "event_study": articles})


# ---------------------------------------------------------------------------
# L3 document analysis (SPEC §5.4)
# ---------------------------------------------------------------------------
FIGURE_KEYS = {"revenue": "total_revenue", "net_income": "net_income", "total_assets": "total_assets"}


def _yfinance_figures(conn, ticker: str, fiscal_year: int) -> dict[str, Optional[float]]:
    rows = conn.execute(
        """select statement, line_item_key, value from silver.financial_line_items
           where ticker = %s and frequency = 'annual' and extract(year from period_end) = %s""",
        (ticker, fiscal_year)).fetchall()
    values = {(r["statement"], r["line_item_key"]): float(r["value"]) for r in rows if r["value"] is not None}
    figures = {}
    for metric, key in FIGURE_KEYS.items():
        statement, aliases = ALIASES[key]
        figures[metric] = next((values[(statement, a)] for a in aliases if (statement, a) in values), None)
    return figures


def figure_comparison(report_value: Optional[float], yf_value: Optional[float]) -> dict[str, Any]:
    if report_value is None or yf_value is None or yf_value == 0:
        return {"yfinance_value": yf_value, "difference_pct": None, "matches": None}
    diff = report_value / yf_value - 1
    return {"yfinance_value": yf_value, "difference_pct": round(diff, 6),
            "matches": abs(diff) <= config.FIGURE_MATCH_TOLERANCE}


def remap_pages(payload: dict[str, Any], page_map: list[int]) -> None:
    """Cited pages count within the attached file; store them as pages of the original report."""
    cited = [(f"{key}[{i}]", row) for key in ("disclosed_risks", "narrative_vs_numbers", "new_insights",
                                              "analyst_checklist", "figure_checks")
             for i, row in enumerate(payload[key])]
    cited += [(key, payload[key]) for key in ("auditor_opinion", "going_concern")]
    outside = [f"{name}.page_number {row['page_number']}" for name, row in cited
               if row.get("page_number") is not None and not 1 <= row["page_number"] <= len(page_map)]
    if outside:
        raise Invalid(f"Outside the attached file (pages 1-{len(page_map)}): {'; '.join(outside)}")
    for _, row in cited:
        if row.get("page_number") is not None:
            row["page_number"] = page_map[row["page_number"] - 1]


def store_document_analysis(review_id: UUID, out: DocumentAnalysisOut) -> dict[str, Any]:
    with db.transaction() as conn:
        item = _item(conn, review_id)
        _check_writable(item, "L3", _followup(conn, item))
    ticker = item["ticker"]
    payload = out.model_dump(mode="json", exclude={"llm_usage", "notebook_url", "report_file_name", "report_file_md5"})
    if out.page_selection:                       # before any paid call: a wrong page is answered with 422
        remap_pages(payload, out.page_selection.page_map)

    found = [f for section in ("disclosed_risks", "narrative_vs_numbers", "new_insights")
             for f in payload[section] if not f["not_found"]]
    vectors, tokens = insights.embed([insights.insight_text(f["finding"], f["why_it_matters"]) for f in found])
    usage = _entries(out.llm_usage)
    if tokens:
        usage.append(usage_entry("embedding", "embedding", config.OPENAI_EMBEDDING_MODEL, tokens, 0))

    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        followup = _followup(conn, item)
        _check_writable(item, "L3", followup)
        figures = _yfinance_figures(conn, ticker, out.fiscal_year)
        for check in payload["figure_checks"]:
            check.update(figure_comparison(check["report_value"], figures[check["metric"]]))
        rows = [{"finding": f["finding"], "why_it_matters": f["why_it_matters"], "page_number": f["page_number"],
                 "source_url": None} for f in found]
        conn.execute("delete from rag.insights where review_id = %s and module = 'L3'", (review_id,))   # a retry
        stored = insights.store(conn, review_id, ticker, "L3", rows, vectors)
        conn.execute(
            """update review.items set document_analysis = %s, document_analysis_error = null, notebook_url = %s, report_file_name = %s,
                   report_file_md5 = %s, document_analysis_reused_from = null, status = %s, llm_usage = %s
               where review_id = %s""",
            (Jsonb(payload), out.notebook_url, out.report_file_name, out.report_file_md5,
             "completed" if followup else "running", Jsonb(merge_usage(item["llm_usage"], usage)), review_id))
    return jsonable({"review_id": review_id, "status": "stored", "insights_stored": stored,
                     "figure_checks": payload["figure_checks"]})


# ---------------------------------------------------------------------------
# Final assessment and failure (SPEC §5.6)
# ---------------------------------------------------------------------------
def reuse_document_analysis(review_id: UUID, body: DocumentReuseIn) -> dict[str, Any]:
    """D4.22: copy the stored L3 result of an earlier review of the same ticker and the same PDF (md5)."""
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        followup = _followup(conn, item)
        _check_writable(item, "L3", followup)
        source = conn.execute(
            """select review_id, document_analysis, notebook_url, report_file_name, document_analysis_reused_from
               from review.items
               where ticker = %s and report_file_md5 = %s and document_analysis is not null and review_id <> %s
                     and document_analysis ? 'analyst_checklist'
               order by created_at desc limit 1""",
            (item["ticker"], body.report_file_md5, review_id)).fetchone()
        if source is None:
            return {"review_id": str(review_id), "reused": False}
        origin = source["document_analysis_reused_from"] or source["review_id"]
        conn.execute(
            """update review.items set document_analysis = %s, document_analysis_error = null, notebook_url = %s,
                   report_file_name = %s, report_file_md5 = %s, document_analysis_reused_from = %s,
                   status = %s where review_id = %s""",
            (Jsonb(source["document_analysis"]), source["notebook_url"],
             body.report_file_name or source["report_file_name"], body.report_file_md5, origin,
             "completed" if followup else "running", review_id))
    return jsonable({"review_id": review_id, "reused": True, "reused_from": origin,
                     "notebook_url": source["notebook_url"]})


def store_assessment(review_id: UUID, out: AssessmentOut) -> dict[str, Any]:
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        followup = _followup(conn, item)
        _check_writable(item, followup=followup)
        mismatches = []
        if normalize_symbol(out.ticker) != item["ticker"]:
            mismatches.append(f"ticker is {item['ticker']}, got {out.ticker}")
        if out.review_type != item["review_type"]:
            mismatches.append(f"review_type is {item['review_type']}, got {out.review_type}")
        if sorted(out.modules) != sorted(item["modules"]):
            mismatches.append(f"modules are {','.join(item['modules'])}, got {','.join(out.modules)}")
        if out.trigger_reason != item["trigger_reason"]:
            mismatches.append(f"trigger_reason is {item['trigger_reason']}, got {out.trigger_reason}")
        if mismatches:
            raise Invalid([{"loc": ["body"], "msg": m, "type": "value_error"} for m in mismatches])

        gaps = []
        if "L2" in item["modules"] and item["web_research"] is None:
            raise Conflict("L2 was selected but no web-research output is stored yet")
        if "L3" in item["modules"] and item["document_analysis"] is None:
            request = approvals.current(conn, review_id)
            waiting = {"pending": approvals.GAP_PENDING, "declined": approvals.GAP_DECLINED}.get(
                request["status"] if request else None)
            if followup:
                raise Conflict("The approved document has no document-analysis output yet")
            if waiting:
                gaps.append(waiting)
            elif item["document_analysis_error"]:
                gaps.append(f"Annual report analysis failed: {item['document_analysis_error']}")
            elif item["report_location"]:
                raise Conflict("L3 was selected but no document-analysis output is stored yet")
            else:
                gaps.append("No annual report location in the intake sheet; L3 document analysis was not possible.")

        snapshot = item["gold_snapshot"]
        if snapshot is None:
            snapshot = build_gold_snapshot(conn, item["ticker"])
            conn.execute("update review.items set gold_snapshot = %s where review_id = %s",
                         (Jsonb(snapshot), review_id))
        report = {**out.model_dump(mode="json", exclude={"llm_usage"}), "gold": gold_numbers(snapshot),
                  "diligence_gaps": gaps}
        conn.execute(
            """update review.items set report = %s, ai_risk_level = %s, ai_recommendation = %s,
                   status = 'completed', completed_at = now(), error_message = null, llm_usage = %s
               where review_id = %s""",
            (Jsonb(report), out.risk_level, out.recommendation,
             Jsonb(merge_usage(item["llm_usage"], _entries(out.llm_usage))), review_id))
        if followup:
            approvals.set_status(conn, review_id, followup["file_md5"], "done")
        batch_status = _complete_batch_if_done(conn, item["batch_id"])
    return jsonable({"review_id": review_id, "status": "completed", "batch_id": item["batch_id"],
                     "batch_status": batch_status, "report_url": report_url(review_id)})


L3_STEP = "document_analysis"


def store_failure(review_id: UUID, body: FailureIn) -> dict[str, Any]:
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        followup = _followup(conn, item)
        _check_writable(item, followup=followup)
        message = f"[{body.step}] {body.error_message}" if body.step else body.error_message
        if body.attempts is not None:
            message += f" (after {body.attempts} attempts)"
        if followup:                          # the first conclusion stays; the analyst may try again
            approvals.set_status(conn, review_id, followup["file_md5"], "failed")
            approvals.set_gap(conn, review_id, approvals.GAP_FAILED)
            conn.execute("update review.items set llm_usage = %s where review_id = %s",
                         (Jsonb(merge_usage(item["llm_usage"], _entries(body.llm_usage))), review_id))
            logger.warning("Follow-up of review %s failed: %s", review_id, message)
            return jsonable({"review_id": review_id, "status": item["status"], "batch_id": item["batch_id"],
                             "batch_status": item["batch_status"], "followup_failed": True})
        if body.step == L3_STEP and "L3" in item["modules"]:
            # D4.21: an L3 failure is a diligence gap, not a failed review; the synthesis still runs.
            conn.execute("""update review.items set document_analysis_error = %s, llm_usage = %s
                            where review_id = %s""",
                         (message, Jsonb(merge_usage(item["llm_usage"], _entries(body.llm_usage))), review_id))
            return jsonable({"review_id": review_id, "status": item["status"], "batch_id": item["batch_id"],
                             "batch_status": item["batch_status"], "continue_without_l3": True})
        conn.execute("""update review.items set status = 'failed', error_message = %s, completed_at = now(),
                            llm_usage = %s where review_id = %s""",
                     (message, Jsonb(merge_usage(item["llm_usage"], _entries(body.llm_usage))), review_id))
        conn.execute("""update gold.risk_change_events set status = 'open'
                        where review_id = %s and status = 'in_review'""", (review_id,))
        batch_status = _complete_batch_if_done(conn, item["batch_id"])
    return jsonable({"review_id": review_id, "status": "failed", "batch_id": item["batch_id"],
                     "batch_status": batch_status})


# ---------------------------------------------------------------------------
# MCP helpers
# ---------------------------------------------------------------------------
def review_context(review_id: UUID) -> dict[str, Any]:
    """get_review_context: stores the gold snapshot on the first call and returns the stored one afterwards."""
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        snapshot = item["gold_snapshot"]
        if snapshot is None:
            snapshot = build_gold_snapshot(conn, item["ticker"])
            conn.execute("update review.items set gold_snapshot = %s where review_id = %s",
                         (Jsonb(snapshot), review_id))
    return jsonable({
        "review_id": review_id, "ticker": item["ticker"], "company_name": item["company_name"],
        "relationship_status": item["relationship_status"], "evaluation_purpose": item["evaluation_purpose"],
        "deal_value_idr": item["deal_value"], "report_location": item["report_location"],
        "review_type": item["review_type"], "modules": item["modules"],
        "suggested_modules": item["suggested_modules"], "trigger_reason": item["trigger_reason"],
        "output_language": config.OUTPUT_LANGUAGE, "gold_snapshot": snapshot,
    })


def module_results(review_id: UUID) -> dict[str, Any]:
    with db.connection() as conn:
        item = _item(conn, review_id)
        articles = news.review_articles(conn, review_id) if item["web_research"] is not None else []
    return jsonable({
        "review_id": review_id, "ticker": item["ticker"], "modules": item["modules"],
        "web_research": item["web_research"], "event_study": articles,
        "document_analysis": item["document_analysis"], "notebook_url": item["notebook_url"],
        "report_file_name": item["report_file_name"],
        "report_location_missing": "L3" in item["modules"] and not item["report_location"],
        "document_analysis_error": item["document_analysis_error"],
    })


# ---------------------------------------------------------------------------
# Decisions (D2.4, D2.5, D2.6, D2.11, D2.12)
# ---------------------------------------------------------------------------
def request_document_approval(review_id: UUID, body: DocumentApprovalRequestIn) -> dict[str, Any]:
    """C2, before anything leaves for the model: `approved` true only for the file the analyst approved."""
    with db.transaction() as conn:
        item = _item(conn, review_id, for_update=True)
        followup = _followup(conn, item)
        if followup and followup["file_md5"] == body.file_md5:
            return jsonable({"review_id": review_id, "approved": True})
        _check_writable(item, "L3", followup)
        row = approvals.current(conn, review_id)
        if row and row["file_md5"] == body.file_md5 and row["status"] == "declined":
            return jsonable({"review_id": review_id, "approved": False})
        conn.execute("""update review.document_approvals set status = 'closed'
                        where review_id = %s and status in ('pending', 'running', 'failed')""", (review_id,))
        conn.execute(
            """insert into review.document_approvals (review_id, file_md5, file_name, page_count, size_bytes, reason)
               values (%s, %s, %s, %s, %s, %s)
               on conflict (review_id, file_md5) do update set file_name = excluded.file_name,
                   page_count = excluded.page_count, size_bytes = excluded.size_bytes, reason = excluded.reason,
                   status = 'pending', requested_at = clock_timestamp()""",
            (review_id, body.file_md5, body.file_name, body.page_count, body.size_bytes, body.reason))
        if followup:                          # the file in the folder changed after the approval
            approvals.set_gap(conn, review_id, approvals.GAP_PENDING)
    return jsonable({"review_id": review_id, "approved": False})


def answer_document_approval(review_id: UUID, body: DocumentApprovalIn) -> dict[str, Any]:
    """The analyst's answer; both tell the follow-up workflow, which sends the email that is then due."""
    with db.transaction() as conn:
        conn.execute("select pg_advisory_xact_lock(hashtext('review.document_approvals'))")   # the allowance
        item = _item(conn, review_id, for_update=True)
        approvals.expire_stuck(conn)
        row = approvals.current(conn, review_id)
        if row is None:
            raise NotFound(f"Review item {review_id} has no document waiting for approval")
        if item["status"] != "completed":
            raise Conflict(f"Review item {review_id} is {item['status']}; approval needs a completed review")
        used = approvals.approved_this_month(conn) if body.approve else set()
        problem = approvals.refusal(row["status"], item["batch_status"], item["final_decision"] is not None, used,
                                    row["file_md5"], config.L3_WHOLE_FILE_QUOTA)
        if problem:
            raise Conflict(problem)
        if not body.approve:
            approvals.set_status(conn, review_id, row["file_md5"], "declined")
            approvals.set_gap(conn, review_id, approvals.GAP_DECLINED)
        else:
            conn.execute("""update review.document_approvals set status = 'running', approved_at = now(),
                                previous_risk_level = %s, previous_recommendation = %s
                            where review_id = %s and file_md5 = %s""",
                         (item["ai_risk_level"], item["ai_recommendation"], review_id, row["file_md5"]))
            approvals.set_gap(conn, review_id, approvals.GAP_RUNNING)

    if not body.approve:                                    # n8n sends the email that is now due
        error = _call_followup(review_id, "decline")
        if error:
            logger.warning("Email after declining review %s not started: %s", review_id, error)
        return jsonable({"review_id": review_id, "status": "declined", "warning": error})
    error = _call_followup(review_id, "approve", row["file_md5"])   # after the commit: n8n calls back at once
    if error is None:
        return jsonable({"review_id": review_id, "status": "running", "warning": None})
    with db.transaction() as conn:
        # nothing was sent, so this attempt does not use the allowance
        conn.execute("""update review.document_approvals set status = 'failed', approved_at = %s
                        where review_id = %s and file_md5 = %s and status = 'running'""",
                     (row["approved_at"], review_id, row["file_md5"]))
        approvals.set_gap(conn, review_id, approvals.GAP_FAILED)
    logger.warning("Follow-up of review %s not started: %s", review_id, error)
    return jsonable({"review_id": review_id, "status": "failed", "warning": error})


def _call_followup(review_id: UUID, action: str, file_md5: Optional[str] = None) -> Optional[str]:
    if not config.N8N_FOLLOWUP_WEBHOOK_URL:
        return "N8N_FOLLOWUP_WEBHOOK_URL is not configured"
    try:
        body = {"review_id": str(review_id), "action": action}
        if file_md5:
            body["approved_file_md5"] = file_md5
        httpx.post(config.N8N_FOLLOWUP_WEBHOOK_URL, json=body,
                   headers=security.outbound_headers(), timeout=config.N8N_WEBHOOK_TIMEOUT).raise_for_status()
    except httpx.HTTPError as exc:
        return f"n8n webhook call failed: {type(exc).__name__}: {exc}"
    return None


def record_decisions(batch_id: UUID, body: DecisionsIn) -> dict[str, Any]:
    decided_by = body.decided_by or config.DIGEST_RECIPIENT or None
    with db.transaction() as conn:
        batch = conn.execute("select status from review.batches where batch_id = %s for update",
                             (batch_id,)).fetchone()
        if batch is None:
            raise NotFound(f"Batch {batch_id} not found")
        if batch["status"] != "awaiting_decision":
            raise Conflict(f"Batch {batch_id} is {batch['status']}; decisions need status awaiting_decision")
        items = conn.execute("select * from review.items where batch_id = %s for update", (batch_id,)).fetchall()
        approvals.expire_stuck(conn)
        waiting = approvals.open_documents(conn, batch_id)
        by_id = {i["review_id"]: i for i in items}
        by_ticker = {i["ticker"]: i for i in items}

        errors, plan, seen = [], [], set()
        for n, decision in enumerate(body.decisions):
            item = by_id.get(decision.review_id) if decision.review_id else by_ticker.get(
                normalize_symbol(decision.ticker))
            label = decision.review_id or decision.ticker
            if item is None:
                errors.append(f"decisions[{n}]: {label} is not part of batch {batch_id}")
            elif item["review_id"] in seen:
                errors.append(f"decisions[{n}]: {item['ticker']} appears twice")
            elif item["status"] != "completed":
                errors.append(f"decisions[{n}]: {item['ticker']} is {item['status']} and cannot be decided")
            elif item["review_id"] in waiting:
                errors.append(f"decisions[{n}]: {item['ticker']} waits for its document ({waiting[item['review_id']]}); "
                              f"approve or decline it on the report page first")
            elif item["final_decision"] is not None:
                errors.append(f"decisions[{n}]: {item['ticker']} was already decided ({item['final_decision']})")
            elif decision.final_decision not in RECOMMENDATIONS[item["review_type"]]:
                errors.append(f"decisions[{n}]: {decision.final_decision} is not valid for a "
                              f"{item['review_type']} review of {item['ticker']}")
            else:
                seen.add(item["review_id"])
                plan.append((item, decision))
        if errors:
            raise Invalid([{"loc": ["body", "decisions"], "msg": e, "type": "value_error"} for e in errors])

        now = datetime.now(timezone.utc)
        results = []
        for item, decision in plan:
            final = decision.final_decision
            conn.execute("""update review.items set final_decision = %s, decision_notes = %s, decided_by = %s,
                                decided_at = %s where review_id = %s""",
                         (final, decision.decision_notes, decided_by, now, item["review_id"]))
            if final.startswith("PROCEED") or final.startswith("CONTINUE"):
                status = "active_partner"
            elif final == "TERMINATE":
                status = "terminated"
            else:
                status = None            # DO_NOT_PROCEED: stays candidate
            next_review = now + timedelta(days=config.QUARTERLY_REVIEW_DAYS) if status == "active_partner" else None
            conn.execute(
                """update ops.watchlist set
                       relationship_status = coalesce(%s, relationship_status),
                       terminated_at = case when %s = 'terminated' then %s else terminated_at end,
                       last_reviewed_at = %s, next_quarterly_review_at = %s, updated_at = now()
                   where ticker = %s""",
                (status, status, now, now, next_review, item["ticker"]))
            conn.execute("""update gold.risk_change_events set status = 'closed'
                            where review_id = %s and status = 'in_review'""", (item["review_id"],))
            results.append({"review_id": item["review_id"], "ticker": item["ticker"], "final_decision": final,
                            "relationship_status": status or "candidate",
                            "next_quarterly_review_at": next_review})

        pending = conn.execute(
            """select count(*) n from review.items where batch_id = %s and status = 'completed'
               and final_decision is null""", (batch_id,)).fetchone()["n"]
        batch_status = "awaiting_decision"
        if pending == 0:
            conn.execute("update review.batches set status = 'decided', decided_at = %s where batch_id = %s",
                         (now, batch_id))
            _reopen_events(conn, batch_id)
            batch_status = "decided"
    return jsonable({"batch_id": batch_id, "status": batch_status, "decided_by": decided_by,
                     "decisions": results, "pending": pending})
