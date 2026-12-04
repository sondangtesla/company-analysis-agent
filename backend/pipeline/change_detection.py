"""Change detection against the last evaluated state (SPEC §4.8, D1.7, D1.9, D1.10).

The comparison is always with gold.evaluation_baselines (not with "yesterday"), so a long gap between runs
produces one consolidated event per event type.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

LEVEL = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


def _high_codes(flags: list[dict[str, Any]]) -> list[str]:
    return sorted({f["code"] for f in flags or [] if f.get("severity") == "HIGH"})


def _slim(flags: list[dict[str, Any]]) -> list[dict[str, str]]:
    return sorted(({"code": f["code"], "severity": f["severity"]} for f in flags or []), key=lambda f: f["code"])


def _iso(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def build_state(financial_risk_signal: Optional[str], financial_flags: list[dict[str, Any]],
                market_flags: list[dict[str, Any]], latest_annual_period: Optional[date],
                latest_quarterly_period: Optional[date]) -> dict[str, Any]:
    return {
        "financial_risk_signal": financial_risk_signal,
        "financial_flags": _slim(financial_flags),
        "market_flags": _slim(market_flags),
        "latest_annual_period": latest_annual_period,
        "latest_quarterly_period": latest_quarterly_period,
    }


def detect(baseline: Optional[dict[str, Any]], current: dict[str, Any]) -> list[dict[str, Any]]:
    """Return change events (event_type, severity, previous, current). D1.9: no baseline -> no events."""
    if baseline is None:
        return []
    events: list[dict[str, Any]] = []

    old_signal, new_signal = baseline.get("financial_risk_signal"), current.get("financial_risk_signal")
    if old_signal and new_signal and LEVEL[new_signal] > LEVEL[old_signal]:
        events.append({"event_type": "risk_signal_worsened", "severity": new_signal,
                       "previous": {"risk_signal": old_signal}, "current": {"risk_signal": new_signal}})

    for kind, event_type in (("financial_flags", "new_high_financial_flag"), ("market_flags", "new_high_market_flag")):
        old_high, new_high = _high_codes(baseline.get(kind)), _high_codes(current.get(kind))
        added = [code for code in new_high if code not in old_high]
        if added:
            events.append({"event_type": event_type, "severity": "HIGH",
                           "previous": {"high_flags": old_high}, "current": {"high_flags": new_high, "new": added}})

    advanced = {}
    for field in ("latest_annual_period", "latest_quarterly_period"):
        old, new = baseline.get(field), current.get(field)
        if new is not None and (old is None or new > old):
            advanced[field] = (old, new)
    if advanced:
        events.append({"event_type": "new_fiscal_period", "severity": "LOW",
                       "previous": {f: _iso(o) for f, (o, _) in advanced.items()},
                       "current": {f: _iso(n) for f, (_, n) in advanced.items()}})
    return events
