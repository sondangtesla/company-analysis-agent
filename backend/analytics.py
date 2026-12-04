"""Pillar 1 - Deterministic quantitative analytics.

Every number here is computed with plain Python arithmetic on statements pulled
from yfinance. The LLM never calculates or edits these values; it only receives
them as read-only evidence.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# Rule-based thresholds
LIQUIDITY_THRESHOLD = 1.0       # current ratio below this -> liquidity warning
LEVERAGE_THRESHOLD = 2.0        # D/E above this -> high leverage warning
THIN_MARGIN_THRESHOLD = 0.05    # operating margin below 5% -> thin margin warning


class TickerDataError(Exception):
    """Raised when yfinance returns no usable financial statements for a ticker."""


BALANCE_SHEET_FIELDS: dict[str, list[str]] = {
    "current_assets": ["Current Assets", "Total Current Assets"],
    "current_liabilities": ["Current Liabilities", "Total Current Liabilities"],
    "total_debt": ["Total Debt"],
    "long_term_debt": ["Long Term Debt And Capital Lease Obligation", "Long Term Debt"],
    "current_debt": ["Current Debt And Capital Lease Obligation", "Current Debt"],
    "stockholders_equity": ["Stockholders Equity", "Total Stockholder Equity", "Common Stock Equity"],
}
INCOME_FIELDS: dict[str, list[str]] = {
    "total_revenue": ["Total Revenue", "Operating Revenue"],
    "operating_income": ["Operating Income", "Total Operating Income As Reported"],
}
CASH_FLOW_FIELDS: dict[str, list[str]] = {
    "operating_cash_flow": [
        "Operating Cash Flow",
        "Cash Flow From Continuing Operating Activities",
        "Total Cash From Operating Activities",
    ],
    "capital_expenditure": ["Capital Expenditure", "Capital Expenditures"],
    "reported_free_cash_flow": ["Free Cash Flow"],
}
REQUIRED_BALANCE = ["current_assets", "current_liabilities", "stockholders_equity"]
REQUIRED_INCOME = ["total_revenue", "operating_income"]
REQUIRED_CASH_FLOW = ["operating_cash_flow", "capital_expenditure"]


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------
def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _safe_div(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _round(value: Optional[float], digits: int = 4) -> Optional[float]:
    return None if value is None else round(value, digits)


def _format_period(column: Any) -> Optional[str]:
    if column is None:
        return None
    if hasattr(column, "strftime"):
        return column.strftime("%Y-%m-%d")
    return str(column)


def _find_row(df: pd.DataFrame, aliases: list[str]) -> Optional[pd.Series]:
    for alias in aliases:
        if alias in df.index:
            row = df.loc[alias]
            if isinstance(row, pd.DataFrame):  # duplicated index label
                row = row.iloc[0]
            return pd.to_numeric(row, errors="coerce")
    return None


def _sorted_columns(df: pd.DataFrame) -> list[Any]:
    try:
        return sorted(df.columns, reverse=True)  # newest period first
    except TypeError:
        return list(df.columns)


def _extract_statement(
    df: Optional[pd.DataFrame], fields: dict[str, list[str]], required: list[str]
) -> tuple[dict[str, Optional[float]], Optional[str]]:
    """Pick the most recent period where all required line items exist (else the most complete one)."""
    empty = {key: None for key in fields}
    if df is None or df.empty:
        return empty, None

    rows = {key: _find_row(df, aliases) for key, aliases in fields.items()}
    best_values, best_column, best_score = empty, None, -1
    for column in _sorted_columns(df):
        values = {key: (_to_float(row.get(column)) if row is not None else None) for key, row in rows.items()}
        score = sum(values[key] is not None for key in required)
        if score == len(required):
            return values, _format_period(column)
        if score > best_score:
            best_values, best_column, best_score = values, column, score
    return best_values, _format_period(best_column)


def _load_statement(ticker_obj: yf.Ticker, annual: str, quarterly: str) -> tuple[Optional[pd.DataFrame], Optional[str]]:
    for attr, basis in ((annual, "annual"), (quarterly, "quarterly")):
        try:
            df = getattr(ticker_obj, attr)
        except Exception as exc:  # yfinance raises a variety of network/parsing errors
            logger.warning("yfinance failed to load %s for %s: %s", attr, ticker_obj.ticker, exc)
            df = None
        if isinstance(df, pd.DataFrame) and not df.empty:
            return df, basis
    return None, None


def _company_profile(ticker_obj: yf.Ticker) -> dict[str, Optional[str]]:
    try:
        info = ticker_obj.info or {}
    except Exception as exc:
        logger.warning("yfinance info lookup failed for %s: %s", ticker_obj.ticker, exc)
        info = {}
    return {
        "long_name": info.get("longName") or info.get("shortName"),
        "currency": info.get("financialCurrency") or info.get("currency"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
    }


def _flag(code: str, severity: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def compute_financial_health(ticker: str) -> dict[str, Any]:
    """Fetch statements via yfinance and compute the 4 core financial-health ratios."""
    ticker = ticker.strip().upper()
    logger.info("Pillar 1: fetching financial statements for %s", ticker)
    ticker_obj = yf.Ticker(ticker)

    balance_df, balance_basis = _load_statement(ticker_obj, "balance_sheet", "quarterly_balance_sheet")
    income_df, income_basis = _load_statement(ticker_obj, "income_stmt", "quarterly_income_stmt")
    cash_df, cash_basis = _load_statement(ticker_obj, "cashflow", "quarterly_cashflow")

    if balance_df is None and income_df is None and cash_df is None:
        raise TickerDataError(
            f"No financial statements available from yfinance for ticker '{ticker}'. "
            "Check the symbol (e.g. WMT, TGT, NVDA) or try again later."
        )

    bal, bal_period = _extract_statement(balance_df, BALANCE_SHEET_FIELDS, REQUIRED_BALANCE)
    inc, inc_period = _extract_statement(income_df, INCOME_FIELDS, REQUIRED_INCOME)
    cf, cf_period = _extract_statement(cash_df, CASH_FLOW_FIELDS, REQUIRED_CASH_FLOW)

    # Total debt: prefer the reported figure, fall back to long-term + current debt.
    total_debt, debt_method = bal["total_debt"], "reported_total_debt"
    if total_debt is None and (bal["long_term_debt"] is not None or bal["current_debt"] is not None):
        total_debt = (bal["long_term_debt"] or 0.0) + (bal["current_debt"] or 0.0)
        debt_method = "long_term_debt_plus_current_debt"
    elif total_debt is None:
        debt_method = "unavailable"

    equity = bal["stockholders_equity"]
    revenue = inc["total_revenue"]

    # 1. Current Ratio
    current_ratio = _safe_div(bal["current_assets"], bal["current_liabilities"])

    # 2. Debt-to-Equity (undefined when equity <= 0)
    debt_to_equity = None
    if total_debt is not None and equity is not None and equity > 0:
        debt_to_equity = total_debt / equity

    # 3. Operating Margin (undefined when revenue <= 0)
    operating_margin = None
    if revenue is not None and revenue > 0:
        operating_margin = _safe_div(inc["operating_income"], revenue)

    # 4. Free Cash Flow = Operating Cash Flow - Capital Expenditure
    #    yfinance reports CapEx as a negative cash outflow, so we subtract its absolute value.
    ocf, capex = cf["operating_cash_flow"], cf["capital_expenditure"]
    if ocf is not None and capex is not None:
        free_cash_flow, fcf_method = ocf - abs(capex), "operating_cash_flow_minus_capex"
    elif cf["reported_free_cash_flow"] is not None:
        free_cash_flow, fcf_method = cf["reported_free_cash_flow"], "reported_free_cash_flow"
    else:
        free_cash_flow, fcf_method = None, "unavailable"

    fcf_margin = None
    if free_cash_flow is not None and revenue is not None and revenue > 0:
        fcf_margin = free_cash_flow / revenue

    # ------------------------------------------------------------------
    # Rule-based flags
    # ------------------------------------------------------------------
    flags: list[dict[str, str]] = []
    missing: list[str] = []

    if current_ratio is None:
        missing.append("current_ratio")
    elif current_ratio < LIQUIDITY_THRESHOLD:
        flags.append(_flag(
            "LOW_LIQUIDITY", "MEDIUM",
            f"Current ratio {current_ratio:.2f} is below {LIQUIDITY_THRESHOLD:.1f}: current liabilities exceed "
            "current assets (can be normal for high-turnover retailers, verify with MD&A).",
        ))

    if equity is not None and equity <= 0:
        flags.append(_flag(
            "NEGATIVE_EQUITY", "HIGH",
            "Stockholders' equity is zero or negative; debt-to-equity is not meaningful and the balance sheet "
            "is structurally weak.",
        ))
    elif debt_to_equity is None:
        missing.append("debt_to_equity")
    elif debt_to_equity > LEVERAGE_THRESHOLD:
        flags.append(_flag(
            "HIGH_LEVERAGE", "HIGH",
            f"Debt-to-equity {debt_to_equity:.2f} exceeds {LEVERAGE_THRESHOLD:.1f}: high leverage warning.",
        ))

    if operating_margin is None:
        missing.append("operating_margin")
    elif operating_margin < 0:
        flags.append(_flag(
            "OPERATING_LOSS", "HIGH",
            f"Operating margin {operating_margin * 100:.2f}% is negative: core operations are loss-making.",
        ))
    elif operating_margin < THIN_MARGIN_THRESHOLD:
        flags.append(_flag(
            "THIN_OPERATING_MARGIN", "MEDIUM",
            f"Operating margin {operating_margin * 100:.2f}% is below {THIN_MARGIN_THRESHOLD * 100:.0f}%.",
        ))

    if free_cash_flow is None:
        missing.append("free_cash_flow")
    elif free_cash_flow < 0:
        flags.append(_flag(
            "NEGATIVE_FCF", "HIGH",
            f"Free cash flow is negative ({free_cash_flow:,.0f}): the company burns cash after capital spending.",
        ))

    if missing:
        flags.append(_flag(
            "MISSING_DATA", "INFO",
            "Could not compute from yfinance data: " + ", ".join(missing) + ".",
        ))

    high = sum(f["severity"] == "HIGH" for f in flags)
    medium = sum(f["severity"] == "MEDIUM" for f in flags)
    if high >= 2:
        quantitative_signal = "HIGH"
    elif high == 1 or medium >= 2:
        quantitative_signal = "MEDIUM"
    else:
        quantitative_signal = "LOW"

    profile = _company_profile(ticker_obj)

    return {
        "ticker": ticker,
        "company_name_yfinance": profile["long_name"],
        "sector": profile["sector"],
        "industry": profile["industry"],
        "currency": profile["currency"],
        "data_source": "yfinance",
        "statement_basis": {
            "balance_sheet": balance_basis,
            "income_statement": income_basis,
            "cash_flow": cash_basis,
        },
        "fiscal_period_end": {
            "balance_sheet": bal_period,
            "income_statement": inc_period,
            "cash_flow": cf_period,
        },
        "ratios": {
            "current_ratio": _round(current_ratio),
            "debt_to_equity": _round(debt_to_equity),
            "operating_margin": _round(operating_margin),
            "operating_margin_pct": _round(operating_margin * 100, 2) if operating_margin is not None else None,
            "free_cash_flow": _round(free_cash_flow, 2),
            "free_cash_flow_margin": _round(fcf_margin),
        },
        "inputs": {
            "current_assets": bal["current_assets"],
            "current_liabilities": bal["current_liabilities"],
            "total_debt": total_debt,
            "total_debt_method": debt_method,
            "stockholders_equity": equity,
            "total_revenue": revenue,
            "operating_income": inc["operating_income"],
            "operating_cash_flow": ocf,
            "capital_expenditure": capex,
            "free_cash_flow_method": fcf_method,
        },
        "thresholds": {
            "current_ratio_min": LIQUIDITY_THRESHOLD,
            "debt_to_equity_max": LEVERAGE_THRESHOLD,
            "operating_margin_thin": THIN_MARGIN_THRESHOLD,
        },
        "flags": flags,
        "quantitative_risk_signal": quantitative_signal,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
