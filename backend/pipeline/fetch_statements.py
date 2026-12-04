"""Bronze: raw yfinance statements and company info (SPEC §4.3, §4.4)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential

import config
from db import Jsonb
from pipeline.common import payload_hash, to_float

logger = logging.getLogger(__name__)

STATEMENT_ATTRS = {
    "annual": {"balance_sheet": "balance_sheet", "income_statement": "income_stmt", "cash_flow": "cashflow"},
    "quarterly": {"balance_sheet": "quarterly_balance_sheet", "income_statement": "quarterly_income_stmt",
                  "cash_flow": "quarterly_cashflow"},
}
INFO_KEYS = ["longName", "shortName", "sector", "industry", "country", "currency", "financialCurrency", "marketCap",
             "fullTimeEmployees", "exchange", "exchangeTimezoneName", "sharesOutstanding", "quoteType"]


def serialize_statement(df: Optional[pd.DataFrame]) -> dict[str, dict[str, float]]:
    """DataFrame (rows = labels, columns = period ends) -> {"YYYY-MM-DD": {label: value}}, NaN dropped."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return {}
    out: dict[str, dict[str, float]] = {}
    for column in df.columns:
        period = pd.Timestamp(column).date().isoformat()
        values = {}
        for label, value in df[column].items():
            number = to_float(value)
            if number is not None:
                values[str(label)] = number
        if values:
            out[period] = values
    return out


def is_fresh(last_success_at: Optional[datetime], now: Optional[datetime] = None, force_refresh: bool = False) -> bool:
    """True when the last successful fetch is younger than the freshness window (and no force refresh)."""
    if force_refresh or last_success_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now - last_success_at < timedelta(hours=config.STATEMENT_FRESHNESS_HOURS)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20), reraise=True)
def _load(ticker_obj: yf.Ticker, attr: str) -> Any:
    return getattr(ticker_obj, attr)


def fetch_raw(ticker: str) -> dict[str, Any]:
    """Call yfinance. Returns {"status", "error_message", "info", "statements"}."""
    ticker_obj = yf.Ticker(ticker)
    statements: dict[str, dict[str, Any]] = {"annual": {}, "quarterly": {}}
    errors: list[str] = []
    for frequency, attrs in STATEMENT_ATTRS.items():
        for statement, attr in attrs.items():
            try:
                statements[frequency][statement] = serialize_statement(_load(ticker_obj, attr))
            except Exception as exc:
                errors.append(f"{attr}: {type(exc).__name__}: {exc}")
                statements[frequency][statement] = {}
    try:
        raw_info = _load(ticker_obj, "info") or {}
        info = {k: raw_info.get(k) for k in INFO_KEYS if raw_info.get(k) is not None}
    except Exception as exc:
        errors.append(f"info: {type(exc).__name__}: {exc}")
        info = {}

    filled = sum(bool(s) for f in statements.values() for s in f.values())
    if filled == 0:
        status = "failed"
    elif filled < 6 or not info:
        status = "partial"
    else:
        status = "success"
    if status == "failed" and not errors:
        errors.append("yfinance returned no statements")
    return {"status": status, "error_message": "; ".join(errors) or None, "info": info, "statements": statements}


def last_successful_fetch(conn, ticker: str) -> Optional[dict[str, Any]]:
    return conn.execute(
        """select fetch_id, fetched_at, payload_hash from bronze.statement_fetches
           where ticker = %s and status in ('success','partial') order by fetched_at desc limit 1""",
        (ticker,),
    ).fetchone()


def fetch_and_store(conn, run_id, ticker: str, force_refresh: bool = False,
                    now: Optional[datetime] = None) -> dict[str, Any]:
    """Freshness check, then fetch and append a bronze row.

    Returns {"skipped": True, "fetch_id": previous} when fresh, else {"fetch_id", "status", "previous_hash", ...}.
    """
    previous = last_successful_fetch(conn, ticker)
    if is_fresh(previous["fetched_at"] if previous else None, now, force_refresh):
        return {"skipped": True, "fetch_id": previous["fetch_id"], "status": "fresh"}

    raw = fetch_raw(ticker)
    payload = {"info": raw["info"], "statements": raw["statements"]}
    digest = payload_hash(payload) if raw["status"] != "failed" else None
    fetch_id = conn.execute(
        """insert into bronze.statement_fetches (ticker, run_id, status, error_message, yfinance_version,
                                                 payload_hash, info, statements)
           values (%s, %s, %s, %s, %s, %s, %s, %s) returning fetch_id""",
        (ticker, run_id, raw["status"], raw["error_message"], yf.__version__, digest,
         Jsonb(raw["info"]), Jsonb(raw["statements"])),
    ).fetchone()["fetch_id"]
    return {
        "skipped": False,
        "fetch_id": fetch_id,
        "status": raw["status"],
        "error_message": raw["error_message"],
        "payload_hash": digest,
        "previous_hash": previous["payload_hash"] if previous else None,
        "previous_fetch_id": previous["fetch_id"] if previous else None,
    }
