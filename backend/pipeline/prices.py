"""Bronze + silver: daily prices for watchlist tickers and the benchmark (SPEC §4.2, §4.3, D1.14, D1.19).

Only completed IDX sessions are stored. One batched yf.download call covers every ticker that needs data.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Optional

import pandas as pd
import pandas_market_calendars as mcal
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential

import config
from db import Jsonb
from pipeline.common import payload_hash, to_float

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _calendar():
    return mcal.get_calendar(config.MARKET_CALENDAR)


def last_completed_session(now: Optional[datetime] = None) -> date:
    """The latest session whose close is at or before `now` (UTC aware)."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    schedule = _calendar().schedule(start_date=(now - timedelta(days=20)).date(), end_date=now.date())
    closed = schedule[schedule["market_close"] <= pd.Timestamp(now)]
    if closed.empty:
        raise RuntimeError("No completed session in the last 20 days")
    return closed.index[-1].date()


def sessions_between(start: date, end: date) -> list[date]:
    if start > end:
        return []
    return [d.date() for d in _calendar().valid_days(start_date=start, end_date=end)]


def fetch_start(watermark: Optional[date], last_session: date) -> Optional[date]:
    """Start date for a ticker: day after the watermark, or the backfill start; None when up to date."""
    if watermark is None:
        return last_session - timedelta(days=config.PRICE_BACKFILL_DAYS)
    if watermark >= last_session:
        return None
    return watermark + timedelta(days=1)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20), reraise=True)
def _download(tickers: list[str], start: date, end: date) -> pd.DataFrame:
    # yfinance `end` is exclusive
    return yf.download(tickers, start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                       auto_adjust=False, actions=False, progress=False, group_by="column", threads=True)


def download_frame_to_rows(frame: pd.DataFrame, tickers: list[str], last_session: date) -> dict[str, list[dict[str, Any]]]:
    """yf.download frame -> {ticker: [rows]} with completed sessions only and NaN closes dropped."""
    out: dict[str, list[dict[str, Any]]] = {t: [] for t in tickers}
    if frame is None or frame.empty:
        return out
    multi = isinstance(frame.columns, pd.MultiIndex)
    for ticker in tickers:
        def col(field: str) -> Optional[pd.Series]:
            if multi:
                return frame[(field, ticker)] if (field, ticker) in frame.columns else None
            return frame[field] if field in frame.columns else None

        close = col("Close")
        if close is None:
            continue
        fields = {name: col(field) for name, field in
                  (("open", "Open"), ("high", "High"), ("low", "Low"), ("adj_close", "Adj Close"), ("volume", "Volume"))}
        for ts, value in close.items():
            trade_date = pd.Timestamp(ts).date()
            close_value = to_float(value)
            if close_value is None or trade_date > last_session:
                continue
            row = {"trade_date": trade_date, "close": close_value}
            for name, series in fields.items():
                row[name] = to_float(series.get(ts)) if series is not None else None
            if row["volume"] is not None:
                row["volume"] = int(row["volume"])
            out[ticker].append(row)
    return out


def watermarks(conn, tickers: list[str]) -> dict[str, Optional[date]]:
    rows = conn.execute(
        "select ticker, max(trade_date) as last from silver.price_history where ticker = any(%s) group by ticker",
        (tickers,),
    ).fetchall()
    found = {r["ticker"]: r["last"] for r in rows}
    return {t: found.get(t) for t in tickers}


def update_prices(conn, run_id, tickers: list[str], now: Optional[datetime] = None) -> dict[str, Any]:
    """Fetch and store new completed sessions for `tickers` + benchmark. Returns a summary.

    Per-ticker result: {"new_rows": n} or {"error": "..."}; tickers already up to date are not downloaded.
    """
    symbols = list(dict.fromkeys(list(tickers) + [config.MARKET_BENCHMARK]))
    last_session = last_completed_session(now)
    marks = watermarks(conn, symbols)
    starts = {t: fetch_start(marks[t], last_session) for t in symbols}
    needed = [t for t in symbols if starts[t] is not None]
    summary: dict[str, Any] = {"last_session": last_session.isoformat(), "tickers": {}}
    if not needed:
        summary["skipped"] = "no new completed session"
        for t in symbols:
            summary["tickers"][t] = {"new_rows": 0}
        return summary

    start = min(starts[t] for t in needed)
    status, error, rows_by_ticker = "success", None, {t: [] for t in needed}
    try:
        frame = _download(needed, start, last_session)
        rows_by_ticker = download_frame_to_rows(frame, needed, last_session)
    except Exception as exc:  # recorded in bronze, then reported per ticker
        status, error = "failed", f"{type(exc).__name__}: {exc}"
        logger.warning("Price download failed: %s", error)

    if status == "success" and any(not rows_by_ticker[t] and starts[t] < last_session for t in needed):
        status = "partial"

    payload = {t: [{**r, "trade_date": r["trade_date"].isoformat()} for r in rows] for t, rows in rows_by_ticker.items()}
    fetch_id = conn.execute(
        """insert into bronze.price_fetches (run_id, tickers, start_date, end_date, status, error_message,
                                             payload_hash, payload)
           values (%s, %s, %s, %s, %s, %s, %s, %s) returning fetch_id""",
        (run_id, needed, start, last_session, status, error,
         payload_hash(payload) if status != "failed" else None, Jsonb(payload) if status != "failed" else None),
    ).fetchone()["fetch_id"]

    for t in symbols:
        if t not in needed:
            summary["tickers"][t] = {"new_rows": 0}
            continue
        if status == "failed":
            summary["tickers"][t] = {"error": error}
            continue
        # Only rows after the ticker's own watermark (D1.14: per-ticker filtering)
        rows = [r for r in rows_by_ticker[t] if r["trade_date"] >= starts[t]]
        with conn.cursor() as cur:
            cur.executemany(
                """insert into silver.price_history (ticker, trade_date, open, high, low, close, adj_close, volume,
                                                     source_fetch_id)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (ticker, trade_date) do update set
                     open = excluded.open, high = excluded.high, low = excluded.low, close = excluded.close,
                     adj_close = excluded.adj_close, volume = excluded.volume,
                     source_fetch_id = excluded.source_fetch_id""",
                [(t, r["trade_date"], r["open"], r["high"], r["low"], r["close"], r["adj_close"], r["volume"],
                  fetch_id) for r in rows],
            )
        summary["tickers"][t] = {"new_rows": len(rows)}
        if not rows and starts[t] < last_session:
            summary["tickers"][t]["warning"] = "no price rows returned"
    summary["fetch_id"] = fetch_id
    return summary


def load_history(conn, ticker: str) -> pd.DataFrame:
    rows = conn.execute(
        "select trade_date, close, adj_close, volume from silver.price_history where ticker = %s order by trade_date",
        (ticker,),
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["close", "adj_close", "volume"])
    df = pd.DataFrame(rows).set_index("trade_date")
    return df.astype(float)
