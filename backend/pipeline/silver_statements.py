"""Silver: statement line items in long format, company profiles and data-quality checks (SPEC §4.4)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Optional

import config
from pipeline.common import snake_case, to_float

# A gap between the newest stored quarter and the oldest re-fetched quarter wider than one quarter
# means quarters were lost (D1.11).
_QUARTER_GAP_DAYS = 100


def flatten(statements: dict[str, dict[str, dict[str, dict[str, float]]]]) -> list[dict[str, Any]]:
    """bronze statements JSON -> long rows; NaN never stored."""
    rows = []
    for frequency, by_statement in (statements or {}).items():
        for statement, by_period in (by_statement or {}).items():
            for period, items in (by_period or {}).items():
                period_end = date.fromisoformat(period)
                for label, value in items.items():
                    number = to_float(value)
                    if number is None:
                        continue
                    rows.append({"statement": statement, "frequency": frequency, "period_end": period_end,
                                 "line_item": label, "line_item_key": snake_case(label), "value": number})
    return rows


def profile_from_info(info: dict[str, Any]) -> dict[str, Any]:
    employees = info.get("fullTimeEmployees")
    return {
        "long_name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "country": info.get("country"),
        "currency": info.get("currency"),
        "financial_currency": info.get("financialCurrency"),
        "market_cap": to_float(info.get("marketCap")),
        "employees": int(employees) if employees is not None else None,
        "exchange": info.get("exchange"),
        "exchange_timezone": info.get("exchangeTimezoneName"),
    }


def quality_checks(statements: dict[str, Any], info: dict[str, Any],
                   newest_stored_quarter: Optional[date]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    # partial_period: a period present in some statements of a frequency but not in all three
    for frequency, by_statement in (statements or {}).items():
        periods_by_statement = {s: set(p) for s, p in (by_statement or {}).items()}
        all_periods = set().union(*periods_by_statement.values()) if periods_by_statement else set()
        for period in sorted(all_periods):
            missing = sorted(s for s, periods in periods_by_statement.items() if period not in periods)
            if missing:
                issues.append({"check_name": "partial_period", "severity": "info",
                               "detail": f"{frequency} {period}: no data in {', '.join(missing)}"})

    # unrecoverable_gap (D1.11)
    quarterly_periods = {p for s in (statements.get("quarterly") or {}).values() for p in (s or {})}
    if newest_stored_quarter is not None and quarterly_periods:
        oldest_new = min(date.fromisoformat(p) for p in quarterly_periods)
        if (oldest_new - newest_stored_quarter).days > _QUARTER_GAP_DAYS:
            issues.append({"check_name": "unrecoverable_gap", "severity": "warning",
                           "detail": f"quarters between {newest_stored_quarter} and {oldest_new} are no longer "
                                     "returned by yfinance"})

    # currency_mismatch (Finding F1.3)
    fin_currency = info.get("financialCurrency")
    if fin_currency and fin_currency != config.MARKET_CURRENCY:
        issues.append({"check_name": "currency_mismatch", "severity": "error",
                       "detail": f"statements are reported in {fin_currency}, market currency is "
                                 f"{config.MARKET_CURRENCY}; the score is marked unreliable"})
    return issues


def record_issues(conn, ticker: str, source: str, fetch_id: Optional[int], issues: list[dict[str, str]]) -> None:
    if not issues:
        return
    with conn.cursor() as cur:
        cur.executemany(
            """insert into silver.data_quality_issues (ticker, source, source_fetch_id, check_name, severity, detail)
               values (%s, %s, %s, %s, %s, %s)""",
            [(ticker, source, fetch_id, i["check_name"], i["severity"], i["detail"]) for i in issues],
        )


def newest_stored_quarter(conn, ticker: str) -> Optional[date]:
    row = conn.execute(
        "select max(period_end) as p from silver.financial_line_items where ticker = %s and frequency = 'quarterly'",
        (ticker,),
    ).fetchone()
    return row["p"] if row else None


def store(conn, ticker: str, fetch_id: int) -> dict[str, Any]:
    """Load the bronze row and upsert silver line items, profile and data-quality issues."""
    bronze = conn.execute(
        "select info, statements from bronze.statement_fetches where fetch_id = %s", (fetch_id,)
    ).fetchone()
    statements, info = bronze["statements"] or {}, bronze["info"] or {}

    issues = quality_checks(statements, info, newest_stored_quarter(conn, ticker))
    rows = flatten(statements)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into silver.financial_line_items
                 (ticker, statement, frequency, period_end, line_item, line_item_key, value, source_fetch_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (ticker, statement, frequency, period_end, line_item) do update set
                 value = excluded.value, line_item_key = excluded.line_item_key,
                 source_fetch_id = excluded.source_fetch_id, updated_at = now()""",
            [(ticker, r["statement"], r["frequency"], r["period_end"], r["line_item"], r["line_item_key"], r["value"],
              fetch_id) for r in rows],
        )
    if info:
        profile = profile_from_info(info)
        conn.execute(
            """insert into silver.company_profiles (ticker, long_name, sector, industry, country, currency,
                   financial_currency, market_cap, employees, exchange, exchange_timezone, source_fetch_id)
               values (%(ticker)s, %(long_name)s, %(sector)s, %(industry)s, %(country)s, %(currency)s,
                   %(financial_currency)s, %(market_cap)s, %(employees)s, %(exchange)s, %(exchange_timezone)s,
                   %(fetch_id)s)
               on conflict (ticker) do update set
                 long_name = excluded.long_name, sector = excluded.sector, industry = excluded.industry,
                 country = excluded.country, currency = excluded.currency,
                 financial_currency = excluded.financial_currency, market_cap = excluded.market_cap,
                 employees = excluded.employees, exchange = excluded.exchange,
                 exchange_timezone = excluded.exchange_timezone, source_fetch_id = excluded.source_fetch_id,
                 updated_at = now()""",
            {**profile, "ticker": ticker, "fetch_id": fetch_id},
        )
    record_issues(conn, ticker, "statements", fetch_id, issues)
    return {"line_items": len(rows), "issues": len(issues)}


def load_periods(conn, ticker: str) -> dict[tuple[str, date], dict[str, dict[str, float]]]:
    """Silver line items grouped as periods[(frequency, period_end)][statement][line_item_key] = value."""
    rows = conn.execute(
        """select statement, frequency, period_end, line_item_key, value
           from silver.financial_line_items where ticker = %s""",
        (ticker,),
    ).fetchall()
    periods: dict[tuple[str, date], dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        periods[(r["frequency"], r["period_end"])][r["statement"]][r["line_item_key"]] = float(r["value"])
    return {k: dict(v) for k, v in periods.items()}


def currency_mismatch(conn, ticker: str) -> bool:
    row = conn.execute(
        "select financial_currency from silver.company_profiles where ticker = %s", (ticker,)
    ).fetchone()
    return bool(row and row["financial_currency"] and row["financial_currency"] != config.MARKET_CURRENCY)
