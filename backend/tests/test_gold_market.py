from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from pipeline import gold_market as gm


def series(values, start=date(2025, 1, 1)):
    idx = [start + timedelta(days=i) for i in range(len(values))]
    return pd.DataFrame({"close": values, "adj_close": values}, index=idx)


def test_price_shock_after_a_25_percent_month():
    values = [100.0] * 30 + [75.0]
    sig = gm.compute_signals(series(values), None)
    last = sig.iloc[-1]
    assert last["return_1m"] == pytest.approx(-0.25)
    assert [f["code"] for f in last["flags"]] == ["PRICE_SHOCK"]


def test_exactly_minus_20_percent_triggers_price_shock():
    sig = gm.compute_signals(series([100.0] * 21 + [80.0]), None)
    assert "PRICE_SHOCK" in [f["code"] for f in sig.iloc[-1]["flags"]]


def test_flat_series_has_zero_volatility_and_no_flags():
    sig = gm.compute_signals(series([50.0] * 300), None)
    last = sig.iloc[-1]
    assert last["volatility_30d"] == 0
    assert last["max_drawdown_90d"] == 0
    assert last["return_1y"] == 0
    assert last["flags"] == []


def test_windows_not_filled_yield_nan():
    sig = gm.compute_signals(series([10.0] * 30), None)
    assert np.isnan(sig.iloc[-1]["return_3m"])
    assert np.isnan(sig.iloc[-1]["max_drawdown_90d"])


def test_drawdown_measures_peak_to_trough_inside_the_window():
    values = [100.0] * 40 + [120.0] + [60.0] * 22     # 63 values, peak 120 then 60
    sig = gm.compute_signals(series(values), None)
    last = sig.iloc[-1]
    assert last["max_drawdown_90d"] == pytest.approx(-0.5)
    assert "DEEP_DRAWDOWN" in [f["code"] for f in last["flags"]]


def test_benchmark_returns_align_by_date():
    prices = series([100.0 + i for i in range(30)])
    bench_idx = list(prices.index)
    bench = pd.Series([1000.0 * (1 + 0.01 * i) for i in range(30)], index=bench_idx)
    bench = bench.drop(bench_idx[5])                    # a missing benchmark day must not shift the alignment
    sig = gm.compute_signals(prices, bench)
    expected = bench.iloc[-1] / bench.iloc[-1 - 21] - 1
    assert sig.iloc[-1]["benchmark_return_1m"] == pytest.approx(expected)


def test_volatility_spike_uses_one_year_median():
    rng = np.random.default_rng(0)
    calm = 100 * np.cumprod(1 + rng.normal(0, 0.005, 300))
    wild = calm[-1] * np.cumprod(1 + rng.normal(0, 0.05, 21))
    sig = gm.compute_signals(series(list(calm) + list(wild)), None)
    assert "VOLATILITY_SPIKE" in [f["code"] for f in sig.iloc[-1]["flags"]]


def test_market_cap_uses_shares_outstanding():
    sig = gm.compute_signals(series([10.0, 11.0]), None, shares_outstanding=1000)
    assert sig.iloc[-1]["market_cap"] == 11000
    records = gm.to_records(sig)
    assert records[0]["return_1m"] is None and records[-1]["market_cap"] == 11000


def test_beta_of_a_levered_copy_of_the_benchmark():
    rng = np.random.default_rng(1)
    m = rng.normal(0, 0.01, 300)
    bench_px = 1000 * np.cumprod(1 + m)
    stock_px = 100 * np.cumprod(1 + 1.5 * m)
    prices = series(list(stock_px))
    bench = pd.Series(bench_px, index=prices.index)
    sig = gm.compute_signals(prices, bench)
    assert sig.iloc[-1]["beta_1y"] == pytest.approx(1.5, rel=1e-6)
    assert sig.iloc[-1]["relative_volatility"] == pytest.approx(1.5, rel=1e-6)
    assert np.isnan(sig.iloc[100]["beta_1y"])                    # window not filled yet


def test_relative_drawdown():
    idx_values = [100.0] * 40 + [100.0] + [80.0] * 22             # benchmark -20%
    stock_values = [100.0] * 40 + [100.0] + [50.0] * 22           # stock -50%
    prices = series(stock_values)
    sig = gm.compute_signals(prices, pd.Series(idx_values, index=prices.index))
    assert sig.iloc[-1]["relative_drawdown_90d"] == pytest.approx(-0.30)


def test_flat_benchmark_gives_no_beta():
    prices = series([10.0 + i for i in range(300)])
    sig = gm.compute_signals(prices, pd.Series([1000.0] * 300, index=prices.index))
    assert np.isnan(sig.iloc[-1]["beta_1y"]) and np.isnan(sig.iloc[-1]["relative_volatility"])


# ---------------------------------------------------------------------------
# Suspended shares: a flat price is not a calm price
# ---------------------------------------------------------------------------
def traded(volumes):
    frame = series([204.0] * len(volumes))
    frame["volume"] = volumes
    return frame


def codes(signals, position=-1):
    return [f["code"] for f in signals.iloc[position]["flags"]]


def test_thirty_days_without_a_trade_is_a_high_flag():
    sig = gm.compute_signals(traded([1000.0] * 10 + [0.0] * 30), None)
    flag = sig.iloc[-1]["flags"][0]
    assert (flag["code"], flag["severity"]) == ("TRADING_SUSPENDED", "HIGH")
    assert flag["message"] == "No trading in the last 30 days (last trade: 2025-01-10)."
    assert "TRADING_SUSPENDED" not in codes(sig, -2)   # 29 days


def test_one_trade_ends_the_suspension():
    sig = gm.compute_signals(traded([0.0] * 40 + [5.0]), None)
    assert "TRADING_SUSPENDED" in codes(sig, -2) and codes(sig) == []


def test_never_traded_in_the_stored_history():
    sig = gm.compute_signals(traded([0.0] * 31), None)
    assert sig.iloc[-1]["flags"][0]["message"] == "No trading in the last 30 days (last trade: none)."


def test_unknown_volume_is_not_a_suspension():
    assert codes(gm.compute_signals(traded([1000.0] + [np.nan] * 40), None)) == []
    assert codes(gm.compute_signals(series([204.0] * 41), None)) == []   # no volume column at all
