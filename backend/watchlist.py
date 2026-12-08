"""Watchlist intake and listing (SPEC §4.1, D1.3, D1.4)."""
from __future__ import annotations

import logging
import re
from typing import Any, Callable, Optional

import yfinance as yf
from pydantic import ValidationError

import config
import db
from schemas import WatchlistRowIn, WatchlistRowResult

logger = logging.getLogger(__name__)

TICKER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")


def normalize_symbol(ticker: str) -> str:
    """'tlkm' -> 'TLKM.JK'; a symbol that already has a suffix is kept."""
    symbol = str(ticker or "").strip().upper()
    if symbol and "." not in symbol:
        symbol += config.MARKET_SUFFIX
    return symbol


def valid_format(symbol: str) -> bool:
    return bool(TICKER_PATTERN.fullmatch(symbol))


def has_recent_prices(symbol: str) -> bool:
    """D1.4: the ticker must return price history for the last month."""
    try:
        history = yf.Ticker(symbol).history(period="1mo", auto_adjust=False)
    except Exception as exc:
        logger.warning("Price check failed for %s: %s", symbol, exc)
        return False
    return history is not None and not history.empty


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    field = ".".join(str(p) for p in err.get("loc", ())) or "row"
    return f"{field}: {err.get('msg')}"


def upsert_rows(rows: list[dict[str, Any]], added_via: str = "spreadsheet",
                price_check: Optional[Callable[[str], bool]] = None) -> list[WatchlistRowResult]:
    """Validate and upsert each row independently; one bad row never fails the others."""
    price_check = price_check or has_recent_prices
    results: list[WatchlistRowResult] = []
    for index, raw in enumerate(rows):
        sheet_row = raw.get("sheet_row") if isinstance(raw, dict) else None
        ticker_raw = raw.get("ticker") if isinstance(raw, dict) else None
        try:
            row = WatchlistRowIn.model_validate(raw)
        except ValidationError as exc:
            symbol = normalize_symbol(ticker_raw) if ticker_raw else None
            status = "invalid_ticker" if any(e.get("loc", ("",))[0] == "ticker" for e in exc.errors()) else "error"
            results.append(WatchlistRowResult(index=index, sheet_row=sheet_row, ticker=symbol,
                                              intake_status=status, intake_message=_first_error(exc)))
            continue

        symbol = normalize_symbol(row.ticker)
        if not valid_format(symbol):
            results.append(WatchlistRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                              intake_status="invalid_ticker",
                                              intake_message=f"'{row.ticker}' is not a valid ticker format"))
            continue
        if not price_check(symbol):
            results.append(WatchlistRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                              intake_status="invalid_ticker",
                                              intake_message=f"{symbol} returned no price history for the last month"))
            continue
        try:
            with db.transaction() as conn:
                inserted = conn.execute(
                    """insert into ops.watchlist (ticker, company_name, relationship_status, evaluation_purpose,
                           deal_value, report_location, analysis_modules_override, added_via, sheet_row)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (ticker) do update set
                         company_name = excluded.company_name,
                         relationship_status = excluded.relationship_status,
                         evaluation_purpose = excluded.evaluation_purpose,
                         deal_value = excluded.deal_value,
                         report_location = excluded.report_location,
                         analysis_modules_override = excluded.analysis_modules_override,
                         sheet_row = coalesce(excluded.sheet_row, ops.watchlist.sheet_row),
                         terminated_at = null,
                         updated_at = now()
                       returning (xmax = 0) as inserted""",
                    (symbol, row.company_name, row.relationship_status, row.evaluation_purpose, row.deal_value,
                     row.report_location, row.analysis_modules, added_via, row.sheet_row),
                ).fetchone()["inserted"]
            status = "added" if inserted else "updated"
            results.append(WatchlistRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                              intake_status=status, intake_message=f"{symbol} {status}"))
        except Exception as exc:
            logger.exception("Watchlist upsert failed for %s", symbol)
            results.append(WatchlistRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                              intake_status="error", intake_message=f"{type(exc).__name__}: {exc}"))
    return results


LIST_SQL = """
with latest_score as (
  select distinct on (ticker) ticker, as_of_date, total_score, band, reliable, data_coverage
  from gold.quant_scores order by ticker, as_of_date desc
),
latest_ratio as (
  select distinct on (ticker) ticker, period_end, risk_signal, flags, altman_z, altman_zone
  from gold.financial_ratios where frequency = 'annual' order by ticker, period_end desc
),
latest_market as (
  select distinct on (ticker) ticker, as_of_date, close, flags, beta_1y, relative_volatility, relative_drawdown_90d
  from gold.market_signals order by ticker, as_of_date desc
),
open_events as (
  select ticker, count(*) as open_event_count from gold.risk_change_events where status = 'open' group by ticker
)
select w.*, s.as_of_date as score_as_of, s.total_score, s.band, s.reliable as score_reliable, s.data_coverage,
       r.period_end as financial_period_end, r.risk_signal, r.flags as financial_flags, r.altman_z, r.altman_zone,
       m.as_of_date as market_as_of, m.close, m.flags as market_flags, m.beta_1y, m.relative_volatility,
       m.relative_drawdown_90d,
       coalesce(e.open_event_count, 0) as open_event_count,
       v.suggested_modules, v.trigger_reason as suggestion_reason,
       d.last_decision, d.last_decision_at
from ops.watchlist w
left join latest_score s using (ticker)
left join latest_ratio r using (ticker)
left join latest_market m using (ticker)
left join open_events e using (ticker)
left join gold.v_review_suggestions v using (ticker)
left join lateral (
  select i.final_decision as last_decision, i.decided_at as last_decision_at from review.items i
  where i.ticker = w.ticker and i.final_decision is not null order by i.decided_at desc limit 1
) d on true
{where}
order by w.ticker
"""


def list_watchlist(include_terminated: bool = False) -> list[dict[str, Any]]:
    where = "" if include_terminated else "where w.relationship_status <> 'terminated'"
    with db.connection() as conn:
        return conn.execute(LIST_SQL.format(where=where)).fetchall()


def get_entry(ticker: str) -> Optional[dict[str, Any]]:
    with db.connection() as conn:
        return conn.execute("select * from ops.watchlist where ticker = %s", (ticker,)).fetchone()
