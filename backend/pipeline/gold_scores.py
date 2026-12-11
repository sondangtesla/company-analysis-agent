"""Gold: rule-based quantitative score 0-100 (SPEC §4.7, D1.16).

Metric score = linear interpolation between the "good" anchor (100) and the "bad" anchor (0), clipped.
Aspect score = mean of its available metrics. Total = weighted mean of available aspects, weights renormalised.
"""
from __future__ import annotations

from typing import Any, Optional

import config


def metric_score(value: Optional[float], good: float, bad: float) -> Optional[float]:
    if value is None:
        return None
    score = (value - bad) / (good - bad) * 100.0
    return max(0.0, min(100.0, score))


def band(total: Optional[float]) -> Optional[str]:
    if total is None:
        return None
    if total >= config.BAND_HEALTHY_MIN:
        return "healthy"
    if total >= config.BAND_NEEDS_ATTENTION_MIN:
        return "needs_attention"
    return "weak"


def _diff(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return None if a is None or b is None else a - b


def metric_values(financial: Optional[dict[str, Any]], market: Optional[dict[str, Any]]) -> dict[str, Optional[float]]:
    """Collect the raw metric values from the latest annual ratio row and the latest market signals."""
    fin = financial or {}
    inputs = fin.get("inputs") or {}
    mkt = market or {}
    if any(f["code"] == "TRADING_SUSPENDED" for f in mkt.get("flags") or []):
        mkt = {}   # a price that cannot move says nothing about return or risk: both aspects stay unscored
    equity = inputs.get("stockholders_equity")
    negative_equity = equity is not None and equity <= 0

    def from_row(name: str) -> Optional[float]:
        value = fin.get(name)
        return None if value is None else float(value)

    def from_inputs(name: str) -> Optional[float]:
        value = inputs.get(name)
        return None if value is None else float(value)

    def from_market(name: str) -> Optional[float]:
        value = mkt.get(name)
        return None if value is None else float(value)

    debt_to_equity = from_row("debt_to_equity")
    roe = from_row("roe")
    if negative_equity:
        # Equity <= 0: DER and ROE are undefined; both are scored as the worst case.
        debt_to_equity = config.SCORE_ANCHORS["leverage"]["debt_to_equity"][1]
        roe = config.SCORE_ANCHORS["profitability"]["roe"][1]

    return {
        "debt_to_equity": debt_to_equity,
        "current_ratio": from_row("current_ratio"),
        "ocf_margin": from_inputs("ocf_margin"),
        "fcf_margin": from_row("fcf_margin"),
        "earnings_quality": from_inputs("earnings_quality"),
        "revenue_growth": from_row("revenue_growth"),
        "operating_margin": from_row("operating_margin"),
        "roe": roe,
        "consecutive_loss_years": from_inputs("loss_years"),
        "volatility_30d": from_market("volatility_30d"),
        "max_drawdown_90d": from_market("max_drawdown_90d"),
        "return_1m": from_market("return_1m"),
        "return_3m": from_market("return_3m"),
        "return_1y": from_market("return_1y"),
        "relative_return_1m": _diff(from_market("return_1m"), from_market("benchmark_return_1m")),
        "relative_return_3m": _diff(from_market("return_3m"), from_market("benchmark_return_3m")),
        "relative_return_1y": _diff(from_market("return_1y"), from_market("benchmark_return_1y")),
    }


def compute_score(financial: Optional[dict[str, Any]], market: Optional[dict[str, Any]], purpose: str,
                  currency_mismatch: bool = False) -> dict[str, Any]:
    profile = config.PURPOSE_PROFILE[purpose]
    weights = config.SCORE_WEIGHTS[profile]
    values = metric_values(financial, market)

    metrics_detail: dict[str, dict[str, Any]] = {}
    aspect_scores: dict[str, Optional[float]] = {}
    total_metrics = available = 0
    for aspect, anchors in config.SCORE_ANCHORS.items():
        scores = []
        for metric, (good, bad) in anchors.items():
            total_metrics += 1
            value = values.get(metric)
            score = metric_score(value, good, bad)
            metrics_detail[metric] = {"aspect": aspect, "value": value, "good": good, "bad": bad, "score": score}
            if score is not None:
                available += 1
                scores.append(score)
        aspect_scores[aspect] = sum(scores) / len(scores) if scores else None

    used = {a: w for a, w in weights.items() if aspect_scores[a] is not None}
    total = None
    if used:
        total = sum(aspect_scores[a] * w for a, w in used.items()) / sum(used.values())

    coverage = available / total_metrics if total_metrics else 0.0
    reliable = coverage >= config.SCORE_MIN_COVERAGE and not currency_mismatch

    def r(x: Optional[float]) -> Optional[float]:
        return None if x is None else round(x, 2)

    return {
        "profile": profile,
        "price_score": r(aspect_scores["price"]),
        "risk_score": r(aspect_scores["risk"]),
        "profitability_score": r(aspect_scores["profitability"]),
        "leverage_score": r(aspect_scores["leverage"]),
        "cash_flow_score": r(aspect_scores["cash_flow"]),
        "total_score": r(total),
        "band": band(total),
        "data_coverage": round(coverage, 4),
        "reliable": reliable,
        "inputs": {
            "metrics": metrics_detail,
            "weights": weights,
            "weights_used": used,
            "currency_mismatch": currency_mismatch,
            "financial_period_end": (financial or {}).get("period_end"),
            "market_as_of": (market or {}).get("as_of_date"),
        },
    }
