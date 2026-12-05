"""L2 article storage, ticker mapping and the event study (SPEC §5.3, D1.24, D2.14).

Event study around each publication:
  t0   = the first IDX session on or after the publication date; a timestamp after that session's close
         moves t0 to the next session; a date without a time counts as published during the day.
  base = t-1, the last session before t0.
  return_t1 = P(t+1) / P(t-1) - 1, return_t5 = P(t+5) / P(t-1) - 1 (adjusted closes, `close` when missing).
  abnormal return = R - beta * R_IHSG over the same window, beta = `beta_1y` of the last market-signal
  row on or before t-1; no beta -> abnormal return empty. Missing prices -> that return empty.
"""
from __future__ import annotations

import bisect
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Optional, Union
from zoneinfo import ZoneInfo

import pandas as pd

import config
from pipeline import prices
from schemas import ArticleIn, normalize_url

MARKET_TZ = ZoneInfo("Asia/Jakarta")
Published = Optional[Union[datetime, date]]


# ---------------------------------------------------------------------------
# Pure event-study helpers (unit-tested without a database)
# ---------------------------------------------------------------------------
def locate_event(published: Published, sessions: list[date],
                 close_of: Callable[[date], Optional[datetime]]) -> Optional[tuple[date, date]]:
    """(base t-1, t0) or None when the date is missing or outside the session list."""
    if published is None:
        return None
    after_close = False
    if isinstance(published, datetime):
        moment = published if published.tzinfo else published.replace(tzinfo=MARKET_TZ)
        day = moment.astimezone(MARKET_TZ).date()
        close = close_of(day)
        after_close = close is not None and moment >= close
    else:
        day = published
    pos = bisect.bisect_right(sessions, day) if after_close else bisect.bisect_left(sessions, day)
    if pos >= len(sessions) or pos == 0:
        return None
    return sessions[pos - 1], sessions[pos]


def window_return(series: dict[date, float], sessions: list[date], base: date, t0: date,
                  offset: int) -> Optional[float]:
    """Return from t-1 to t0+offset sessions; None when a price is missing."""
    pos = bisect.bisect_left(sessions, t0) + offset
    if pos >= len(sessions):
        return None
    start, end = series.get(base), series.get(sessions[pos])
    if start is None or end is None or start == 0:
        return None
    return end / start - 1


def event_returns(published: Published, sessions: list[date], close_of: Callable[[date], Optional[datetime]],
                  stock: dict[date, float], benchmark: dict[date, float],
                  beta_on: Callable[[date], Optional[float]]) -> dict[str, Any]:
    """All event-study numbers for one article (the dict matches `rag.news_event_returns`)."""
    empty = {"base_date": None, "event_date": None, "return_t1": None, "return_t5": None,
             "abnormal_return_t1": None, "abnormal_return_t5": None, "beta_used": None,
             "no_date": published is None}
    located = locate_event(published, sessions, close_of)
    if located is None:
        return empty
    base, t0 = located
    beta = beta_on(base)
    out = {**empty, "base_date": base, "event_date": t0, "beta_used": beta}
    for label, offset in (("t1", 1), ("t5", 5)):
        r = window_return(stock, sessions, base, t0, offset)
        rm = window_return(benchmark, sessions, base, t0, offset)
        out[f"return_{label}"] = r
        if r is not None and rm is not None and beta is not None:
            out[f"abnormal_return_{label}"] = r - beta * rm
    return out


# ---------------------------------------------------------------------------
# Database side
# ---------------------------------------------------------------------------
def published_timestamp(value: Published) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=MARKET_TZ)
    return datetime.combine(value, time(0, 0), tzinfo=MARKET_TZ)


def store_articles(conn, ticker: str, articles: list[ArticleIn]) -> dict[str, int]:
    """Upsert articles (one row per URL) and their ticker mapping; returns normalized URL -> article_id."""
    ids: dict[str, int] = {}
    for article in articles:
        article_id = conn.execute(
            """insert into rag.news_articles (url, title, source, published_at, content, provider)
               values (%s, %s, %s, %s, %s, 'tavily')
               on conflict (url) do update set
                 published_at = coalesce(rag.news_articles.published_at, excluded.published_at),
                 content = coalesce(rag.news_articles.content, excluded.content)
               returning article_id""",
            (article.url, article.title, article.source, published_timestamp(article.published_at),
             article.content),
        ).fetchone()["article_id"]
        conn.execute(
            """insert into rag.news_article_tickers (article_id, ticker, relevance, query)
               values (%s, %s, %s, %s)
               on conflict (article_id, ticker) do update set relevance = excluded.relevance,
                 query = coalesce(excluded.query, rag.news_article_tickers.query)""",
            (article_id, ticker, article.relevance, article.query),
        )
        ids[normalize_url(article.url)] = article_id
    return ids


def _price_series(conn, ticker: str, start: date, end: date) -> dict[date, float]:
    rows = conn.execute(
        """select trade_date, coalesce(adj_close, close) as px from silver.price_history
           where ticker = %s and trade_date between %s and %s""", (ticker, start, end)).fetchall()
    return {r["trade_date"]: float(r["px"]) for r in rows if r["px"] is not None}


def _beta_lookup(conn, ticker: str) -> Callable[[date], Optional[float]]:
    cache: dict[date, Optional[float]] = {}

    def beta_on(day: date) -> Optional[float]:
        if day not in cache:
            row = conn.execute(
                """select beta_1y from gold.market_signals
                   where ticker = %s and as_of_date <= %s and beta_1y is not null
                   order by as_of_date desc limit 1""", (ticker, day)).fetchone()
            cache[day] = float(row["beta_1y"]) if row else None
        return cache[day]
    return beta_on


def compute_event_study(conn, ticker: str, articles: list[tuple[int, Published]],
                        today: Optional[date] = None) -> dict[int, dict[str, Any]]:
    """Compute and store the event-study row of each (article_id, published) pair."""
    dated = [published_timestamp(p).astimezone(MARKET_TZ).date() for _, p in articles if p is not None]
    results: dict[int, dict[str, Any]] = {}
    if dated:
        today = today or datetime.now(timezone.utc).date()
        start = min(dated) - timedelta(days=20)
        end = min(max(dated) + timedelta(days=20), today)
        sessions = prices.sessions_between(start, end)
        schedule = prices._calendar().schedule(start_date=start, end_date=end) if sessions else pd.DataFrame()
        closes = {ts.date(): row["market_close"].to_pydatetime() for ts, row in schedule.iterrows()}
        stock = _price_series(conn, ticker, start, end)
        benchmark = _price_series(conn, config.MARKET_BENCHMARK, start, end)
        beta_on = _beta_lookup(conn, ticker)
    for article_id, published in articles:
        if published is None:
            row = event_returns(None, [], lambda d: None, {}, {}, lambda d: None)
        else:
            row = event_returns(published, sessions, closes.get, stock, benchmark, beta_on)
        conn.execute(
            """insert into rag.news_event_returns (article_id, ticker, base_date, return_t1, return_t5,
                   abnormal_return_t1, abnormal_return_t5, beta_used)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (article_id, ticker) do update set base_date = excluded.base_date,
                 return_t1 = excluded.return_t1, return_t5 = excluded.return_t5,
                 abnormal_return_t1 = excluded.abnormal_return_t1,
                 abnormal_return_t5 = excluded.abnormal_return_t5,
                 beta_used = excluded.beta_used, computed_at = now()""",
            (article_id, ticker, row["base_date"], row["return_t1"], row["return_t5"],
             row["abnormal_return_t1"], row["abnormal_return_t5"], row["beta_used"]),
        )
        results[article_id] = row
    return results


def review_articles(conn, review_id) -> list[dict[str, Any]]:
    """Articles used by a review with their event-study returns (for the report and MCP)."""
    return conn.execute(
        """select a.article_id, a.url, a.title, a.source, a.published_at, t.relevance,
                  r.base_date, r.return_t1, r.return_t5, r.abnormal_return_t1, r.abnormal_return_t5, r.beta_used
           from review.evidence e
           join review.items i on i.review_id = e.review_id
           join rag.news_articles a on a.article_id = e.article_id
           left join rag.news_article_tickers t on t.article_id = a.article_id and t.ticker = i.ticker
           left join rag.news_event_returns r on r.article_id = a.article_id and r.ticker = i.ticker
           where e.review_id = %s order by a.published_at desc nulls last""", (review_id,)).fetchall()
