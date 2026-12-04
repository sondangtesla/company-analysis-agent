"""Gold: daily market signals and market flags (SPEC §4.6, D1.5, D1.6, D1.17).

Windows are counted in trading sessions (rows of the price series), returns use adj_close.
"""
from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

import config
from pipeline.common import flag


def _max_drawdown(window: np.ndarray) -> float:
    """Largest peak-to-trough fall inside the window (<= 0)."""
    peaks = np.maximum.accumulate(window)
    return float(np.min(window / peaks - 1.0))


def compute_signals(prices: pd.DataFrame, benchmark: Optional[pd.Series],
                    shares_outstanding: Optional[float] = None) -> pd.DataFrame:
    """Signals for every date of `prices`.

    prices: index = trade_date (sorted), columns `close`, `adj_close` (adj_close may be NaN -> close is used).
    benchmark: adj_close of the benchmark indexed by trade_date.
    Returns a frame indexed by trade_date with one column per gold.market_signals field (NaN when the window
    is not filled yet) plus `flags` (list of dicts).
    """
    df = prices.sort_index().copy()
    px = df["adj_close"].where(df["adj_close"].notna(), df["close"]).astype(float)
    out = pd.DataFrame(index=df.index)
    out["close"] = df["close"].astype(float)

    for name, window in (("1m", config.WINDOW_1M), ("3m", config.WINDOW_3M), ("1y", config.WINDOW_1Y)):
        out[f"return_{name}"] = px / px.shift(window) - 1

    if benchmark is not None and not benchmark.empty:
        bench = benchmark.sort_index().astype(float)
        for name, window in (("1m", config.WINDOW_1M), ("3m", config.WINDOW_3M), ("1y", config.WINDOW_1Y)):
            bench_ret = bench / bench.shift(window) - 1
            out[f"benchmark_return_{name}"] = bench_ret.reindex(out.index)
    else:
        for name in ("1m", "3m", "1y"):
            out[f"benchmark_return_{name}"] = np.nan

    out["max_drawdown_90d"] = px.rolling(config.WINDOW_90D, min_periods=config.WINDOW_90D).apply(
        _max_drawdown, raw=True)
    daily = px.pct_change()
    vol = daily.rolling(config.VOLATILITY_WINDOW, min_periods=config.VOLATILITY_WINDOW).std() \
        * math.sqrt(config.ANNUALISATION_DAYS)
    out["volatility_30d"] = vol
    out["volatility_30d_median_1y"] = vol.rolling(config.WINDOW_1Y, min_periods=config.WINDOW_1Y).median()
    out["market_cap"] = out["close"] * shares_outstanding if shares_outstanding else np.nan

    out["flags"] = [market_flags(row) for row in out.to_dict("records")]
    return out


def _num(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


# Tolerance for "at or below" comparisons: 80/100 - 1 is -0.19999999999999996 in floating point.
_EPS = 1e-9


def market_flags(row: dict[str, Any]) -> list[dict[str, str]]:
    flags: list[dict[str, str]] = []
    r1m = _num(row.get("return_1m"))
    if r1m is not None and r1m <= config.PRICE_SHOCK_RETURN_1M + _EPS:
        flags.append(flag("PRICE_SHOCK", "HIGH",
                          f"1-month return {r1m:.1%} is at or below {config.PRICE_SHOCK_RETURN_1M:.0%}."))
    dd = _num(row.get("max_drawdown_90d"))
    if dd is not None and dd <= config.DEEP_DRAWDOWN_90D + _EPS:
        flags.append(flag("DEEP_DRAWDOWN", "MEDIUM",
                          f"90-day max drawdown {dd:.1%} is at or below {config.DEEP_DRAWDOWN_90D:.0%}."))
    vol, median = _num(row.get("volatility_30d")), _num(row.get("volatility_30d_median_1y"))
    if vol is not None and median and vol > config.VOLATILITY_SPIKE_RATIO * median:
        flags.append(flag("VOLATILITY_SPIKE", "MEDIUM",
                          f"30-day volatility {vol:.1%} exceeds {config.VOLATILITY_SPIKE_RATIO}x "
                          f"its one-year median ({median:.1%})."))
    return flags


SIGNAL_COLUMNS = [
    "close", "return_1m", "return_3m", "return_1y", "benchmark_return_1m", "benchmark_return_3m",
    "benchmark_return_1y", "max_drawdown_90d", "volatility_30d", "volatility_30d_median_1y", "market_cap",
]


def to_records(signals: pd.DataFrame) -> list[dict[str, Any]]:
    """Frame -> list of dicts with None instead of NaN (ready for the database)."""
    records = []
    for as_of, row in signals.iterrows():
        rec = {"as_of_date": as_of}
        for col in SIGNAL_COLUMNS:
            rec[col] = _num(row[col])
        rec["flags"] = row["flags"]
        records.append(rec)
    return records
