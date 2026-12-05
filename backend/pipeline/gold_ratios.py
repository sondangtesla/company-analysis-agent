"""Gold: financial ratios, flags and the financial risk signal (SPEC §4.5, D1.7, D1.8).

Pure functions work on silver line items grouped by period:
    periods[(frequency, period_end)] = {"balance_sheet": {key: value}, "income_statement": {...}, "cash_flow": {...}}
Formula and flag logic ported from the old analytics.py.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

import config
from pipeline.common import flag, safe_div, to_float

Statements = dict[str, dict[str, float]]
PeriodKey = tuple[str, date]

# line_item_key aliases, first match wins
ALIASES: dict[str, tuple[str, list[str]]] = {
    "current_assets": ("balance_sheet", ["current_assets", "total_current_assets"]),
    "current_liabilities": ("balance_sheet", ["current_liabilities", "total_current_liabilities"]),
    "total_debt": ("balance_sheet", ["total_debt"]),
    "long_term_debt": ("balance_sheet", ["long_term_debt_and_capital_lease_obligation", "long_term_debt"]),
    "current_debt": ("balance_sheet", ["current_debt_and_capital_lease_obligation", "current_debt"]),
    "stockholders_equity": ("balance_sheet", ["stockholders_equity", "common_stock_equity", "total_stockholder_equity"]),
    "shares_outstanding": ("balance_sheet", ["ordinary_shares_number", "share_issued"]),
    "total_assets": ("balance_sheet", ["total_assets"]),
    "total_liabilities": ("balance_sheet", ["total_liabilities_net_minority_interest", "total_liabilities"]),
    "retained_earnings": ("balance_sheet", ["retained_earnings"]),
    "working_capital": ("balance_sheet", ["working_capital"]),
    "ebit": ("income_statement", ["ebit"]),
    "total_revenue": ("income_statement", ["total_revenue", "operating_revenue"]),
    "operating_income": ("income_statement", ["operating_income", "total_operating_income_as_reported"]),
    "net_income": ("income_statement", ["net_income", "net_income_common_stockholders"]),
    "operating_cash_flow": ("cash_flow", ["operating_cash_flow", "cash_flow_from_continuing_operating_activities",
                                          "total_cash_from_operating_activities"]),
    "operating_cash_flow_direct": ("cash_flow", ["cash_flowsfromusedin_operating_activities_direct"]),
    "capital_expenditure": ("cash_flow", ["capital_expenditure", "capital_expenditures"]),
    "reported_free_cash_flow": ("cash_flow", ["free_cash_flow"]),
}

# Ratio -> required inputs (a ratio is computed only when all of them exist)
REQUIRED: dict[str, list[str]] = {
    "altman_z": ["total_assets", "total_liabilities", "retained_earnings", "working_capital", "ebit",
                 "stockholders_equity"],
    "current_ratio": ["current_assets", "current_liabilities"],
    "debt_to_equity": ["total_debt", "stockholders_equity"],
    "operating_margin": ["operating_income", "total_revenue"],
    "free_cash_flow": ["operating_cash_flow", "capital_expenditure"],
    "roe": ["net_income", "stockholders_equity"],
}

# Expected distance between a period and its "previous year" period (days)
_YEAR_GAP = (335, 400)


def extract_inputs(statements: Statements) -> tuple[dict[str, Optional[float]], dict[str, str]]:
    """Pick the canonical inputs for one period; returns (values, methods)."""
    values: dict[str, Optional[float]] = {}
    for name, (statement, keys) in ALIASES.items():
        items = statements.get(statement, {})
        values[name] = next((to_float(items[k]) for k in keys if to_float(items.get(k)) is not None), None)

    methods: dict[str, str] = {}
    # Total debt: reported, else long-term + current debt
    if values["total_debt"] is not None:
        methods["total_debt"] = "reported"
    elif values["long_term_debt"] is not None or values["current_debt"] is not None:
        values["total_debt"] = (values["long_term_debt"] or 0.0) + (values["current_debt"] or 0.0)
        methods["total_debt"] = "long_term_plus_current"

    # Operating cash flow (Finding F1.2): indirect label, else direct-method label, else FCF - CapEx
    if values["operating_cash_flow"] is not None:
        methods["operating_cash_flow"] = "reported"
    elif values["operating_cash_flow_direct"] is not None:
        values["operating_cash_flow"] = values["operating_cash_flow_direct"]
        methods["operating_cash_flow"] = "direct_method"
    elif values["reported_free_cash_flow"] is not None and values["capital_expenditure"] is not None:
        # yfinance FCF = OCF + CapEx (CapEx negative), so OCF = FCF - CapEx
        values["operating_cash_flow"] = values["reported_free_cash_flow"] - values["capital_expenditure"]
        methods["operating_cash_flow"] = "fcf_minus_capex"
    # Working capital: reported, else current assets - current liabilities
    if values["working_capital"] is None and values["current_assets"] is not None             and values["current_liabilities"] is not None:
        values["working_capital"] = values["current_assets"] - values["current_liabilities"]
    # EBIT: reported, else operating income
    if values["ebit"] is None and values["operating_income"] is not None:
        values["ebit"] = values["operating_income"]
        methods["ebit"] = "operating_income"
    return values, methods


def altman_z(values: dict[str, Optional[float]]) -> Optional[float]:
    """Emerging-market Altman Z''-score (D1.20); None when an input is missing or a denominator is not positive."""
    ta, tl = values.get("total_assets"), values.get("total_liabilities")
    needed = [values.get(k) for k in ("working_capital", "retained_earnings", "ebit", "stockholders_equity")]
    if ta is None or tl is None or ta <= 0 or tl <= 0 or any(v is None for v in needed):
        return None
    wc, re_, ebit, equity = needed
    a, b = config.ALTMAN_COEFFICIENTS, config.ALTMAN_CONSTANT
    return b + a["wc_ta"] * wc / ta + a["re_ta"] * re_ / ta + a["ebit_ta"] * ebit / ta + a["eq_tl"] * equity / tl


def altman_zone(z: Optional[float]) -> Optional[str]:
    if z is None:
        return None
    if z > config.ALTMAN_SAFE_ABOVE:
        return "safe"
    if z >= config.ALTMAN_DISTRESS_BELOW:
        return "grey"
    return "distress"


def _previous_year_key(key: PeriodKey, keys: list[PeriodKey]) -> Optional[PeriodKey]:
    frequency, period_end = key
    for other in keys:
        if other[0] == frequency and _YEAR_GAP[0] <= (period_end - other[1]).days <= _YEAR_GAP[1]:
            return other
    return None


def risk_signal(flags: list[dict[str, str]]) -> str:
    """D1.8: >=2 HIGH -> HIGH; 1 HIGH or >=2 MEDIUM -> MEDIUM; else LOW."""
    high = sum(f["severity"] == "HIGH" for f in flags)
    medium = sum(f["severity"] == "MEDIUM" for f in flags)
    if high >= 2:
        return "HIGH"
    if high == 1 or medium >= 2:
        return "MEDIUM"
    return "LOW"


def compute_period(values: dict[str, Optional[float]], previous: Optional[dict[str, Optional[float]]],
                   loss_years: Optional[int], frequency: str) -> dict[str, Any]:
    """Ratios + flags for one period. `previous` = inputs of the period one year earlier."""
    v = values
    equity, revenue = v["stockholders_equity"], v["total_revenue"]

    current_ratio = safe_div(v["current_assets"], v["current_liabilities"])
    debt_to_equity = v["total_debt"] / equity if v["total_debt"] is not None and equity and equity > 0 else None
    operating_margin = safe_div(v["operating_income"], revenue) if revenue and revenue > 0 else None

    ocf, capex = v["operating_cash_flow"], v["capital_expenditure"]
    free_cash_flow = ocf - abs(capex) if ocf is not None and capex is not None else None
    fcf_margin = free_cash_flow / revenue if free_cash_flow is not None and revenue and revenue > 0 else None
    ocf_margin = ocf / revenue if ocf is not None and revenue and revenue > 0 else None

    net_income = v["net_income"]
    roe = None
    if net_income is not None and equity is not None:
        roe = net_income / equity if equity > 0 else None

    revenue_growth = None
    if previous is not None and revenue is not None:
        prev_revenue = previous.get("total_revenue")
        if prev_revenue and prev_revenue > 0:
            revenue_growth = revenue / prev_revenue - 1

    z = altman_z(v)
    zone = altman_zone(z)

    earnings_quality = ocf / net_income if ocf is not None and net_income is not None and net_income > 0 else None

    flags: list[dict[str, str]] = []
    if current_ratio is not None and current_ratio < config.LIQUIDITY_MIN:
        flags.append(flag("LOW_LIQUIDITY", "MEDIUM",
                          f"Current ratio {current_ratio:.2f} is below {config.LIQUIDITY_MIN:.1f}."))
    if equity is not None and equity <= 0:
        flags.append(flag("NEGATIVE_EQUITY", "HIGH", "Stockholders' equity is zero or negative."))
    elif debt_to_equity is not None and debt_to_equity > config.LEVERAGE_MAX:
        flags.append(flag("HIGH_LEVERAGE", "HIGH",
                          f"Debt-to-equity {debt_to_equity:.2f} exceeds {config.LEVERAGE_MAX:.1f}."))
    if operating_margin is not None:
        if operating_margin < 0:
            flags.append(flag("OPERATING_LOSS", "HIGH", f"Operating margin {operating_margin:.2%} is negative."))
        elif operating_margin < config.THIN_MARGIN:
            flags.append(flag("THIN_OPERATING_MARGIN", "MEDIUM",
                              f"Operating margin {operating_margin:.2%} is below {config.THIN_MARGIN:.0%}."))
    if free_cash_flow is not None and free_cash_flow < 0:
        flags.append(flag("NEGATIVE_FCF", "HIGH", f"Free cash flow is negative ({free_cash_flow:,.0f})."))
    if frequency == "annual" and loss_years is not None and loss_years >= 2:
        flags.append(flag("LOSS_TWO_YEARS", "HIGH", "Net income was negative in the two latest years."))
    if net_income is not None and ocf is not None and net_income > 0 and ocf < 0:
        flags.append(flag("PROFIT_WITHOUT_CASH", "MEDIUM",
                          "Net income is positive while operating cash flow is negative."))
    if zone == "distress":
        flags.append(flag("DISTRESS_ZONE", "HIGH",
                          f"Altman Z''-score {z:.2f} is below {config.ALTMAN_DISTRESS_BELOW} (distress zone)."))

    return {
        "current_ratio": current_ratio,
        "debt_to_equity": debt_to_equity,
        "operating_margin": operating_margin,
        "free_cash_flow": free_cash_flow,
        "fcf_margin": fcf_margin,
        "roe": roe,
        "revenue_growth": revenue_growth,
        "altman_z": z,
        "altman_zone": zone,
        "ocf_margin": ocf_margin,
        "earnings_quality": earnings_quality,
        "loss_years": loss_years,
        "flags": flags,
        "risk_signal": risk_signal(flags),
    }


def compute_all(periods: dict[PeriodKey, Statements]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Compute ratio rows for every period plus data-quality issues.

    Returns (rows, issues). A row is produced when at least one ratio is computable.
    """
    keys = sorted(periods, key=lambda k: (k[0], k[1]))
    extracted = {k: extract_inputs(periods[k]) for k in keys}
    rows: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []

    for key in keys:
        frequency, period_end = key
        values, methods = extracted[key]
        prev_key = _previous_year_key(key, keys)
        previous = extracted[prev_key][0] if prev_key else None

        loss_years = None
        if frequency == "annual" and values["net_income"] is not None:
            loss_years = 0
            if values["net_income"] < 0:
                loss_years = 1
                if previous is not None and previous.get("net_income") is not None and previous["net_income"] < 0:
                    loss_years = 2

        missing = sorted({item for ratio, needed in REQUIRED.items() for item in needed if values[item] is None})
        if missing:
            issues.append({"check_name": "missing_required_item", "severity": "warning",
                           "detail": f"{frequency} {period_end}: missing {', '.join(missing)}"})
        if values["capital_expenditure"] is not None and values["capital_expenditure"] > 0:
            issues.append({"check_name": "capex_sign", "severity": "info",
                           "detail": f"{frequency} {period_end}: capital expenditure is positive "
                                     f"({values['capital_expenditure']:,.0f}); its absolute value is used"})

        result = compute_period(values, previous, loss_years, frequency)
        ratio_names = ["current_ratio", "debt_to_equity", "operating_margin", "free_cash_flow", "roe"]
        if all(result[name] is None for name in ratio_names) and values["stockholders_equity"] is None:
            continue
        result.update({
            "frequency": frequency,
            "period_end": period_end,
            "inputs": {**{k: v for k, v in values.items() if v is not None}, "methods": methods,
                       "ocf_margin": result["ocf_margin"], "earnings_quality": result["earnings_quality"],
                       "loss_years": result["loss_years"],
                       "previous_period": prev_key[1].isoformat() if prev_key else None},
        })
        rows.append(result)
    return rows, issues


def latest_annual(rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """D1.7: the latest complete annual period drives the financial risk signal and the score."""
    annual = [r for r in rows if r["frequency"] == "annual"]
    return max(annual, key=lambda r: r["period_end"]) if annual else None
