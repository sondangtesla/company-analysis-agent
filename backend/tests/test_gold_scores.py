import pytest

import config
from pipeline import gold_scores as gs


@pytest.mark.parametrize("value, good, bad, expected", [
    (0.5, 0.5, 2.0, 100), (2.0, 0.5, 2.0, 0), (1.25, 0.5, 2.0, 50),
    (0.1, 0.5, 2.0, 100), (5.0, 0.5, 2.0, 0),            # beyond the anchors -> clipped
    (0.15, 0.15, 0.0, 100), (0.075, 0.15, 0.0, 50), (None, 0.15, 0.0, None),
])
def test_metric_score(value, good, bad, expected):
    result = gs.metric_score(value, good, bad)
    assert result == (pytest.approx(expected) if expected is not None else None)


@pytest.mark.parametrize("total, band", [(49.99, "weak"), (50, "needs_attention"), (69.99, "needs_attention"),
                                         (70, "healthy"), (None, None)])
def test_band_edges(total, band):
    assert gs.band(total) == band


FIN = {
    "current_ratio": 2.0, "debt_to_equity": 0.5, "operating_margin": 0.20, "fcf_margin": 0.10, "roe": 0.15,
    "revenue_growth": 0.10, "period_end": "2025-12-31",
    "inputs": {"stockholders_equity": 100, "ocf_margin": 0.15, "earnings_quality": 1.0, "loss_years": 0},
}
MKT = {
    "as_of_date": "2026-12-03", "close": 1, "return_1m": 0.05, "return_3m": 0.10, "return_1y": 0.20,
    "benchmark_return_1m": 0.0, "benchmark_return_3m": 0.0, "benchmark_return_1y": 0.05,
    "volatility_30d": 0.20, "max_drawdown_90d": -0.10,
}


def test_perfect_company_scores_100_with_full_coverage():
    s = gs.compute_score(FIN, MKT, "Strategic Partnership")
    assert s["total_score"] == 100 and s["band"] == "healthy"
    assert s["data_coverage"] == 1.0 and s["reliable"] is True
    assert s["profile"] == "partner"


def test_profiles_use_their_weights():
    fin = {**FIN, "debt_to_equity": 2.0, "current_ratio": 0.8}            # leverage aspect -> 0
    partner = gs.compute_score(fin, MKT, "Joint Venture")
    investment = gs.compute_score(fin, MKT, "Minority Investment")
    assert partner["leverage_score"] == 0
    assert partner["total_score"] == pytest.approx(70.0)                   # 100 * (1 - 30/100)
    assert investment["total_score"] == pytest.approx(85.0)                # 100 * (1 - 15/100)
    assert investment["profile"] == "investment"


def test_missing_metrics_renormalise_and_mark_unreliable():
    s = gs.compute_score(None, MKT, "Strategic Partnership")
    assert s["total_score"] == 100                                        # only risk + price aspects remain
    assert set(s["inputs"]["weights_used"]) == {"risk", "price"}
    assert s["data_coverage"] == pytest.approx(8 / 17, abs=1e-4)
    assert s["reliable"] is False


def test_no_data_at_all():
    s = gs.compute_score(None, None, "Minority Investment")
    assert s["total_score"] is None and s["band"] is None and s["data_coverage"] == 0


def test_extreme_roe_is_capped():
    s = gs.compute_score({**FIN, "roe": 1.71}, MKT, "Strategic Partnership")
    assert s["inputs"]["metrics"]["roe"]["score"] == 100


def test_negative_equity_scores_der_and_roe_as_worst():
    fin = {**FIN, "debt_to_equity": None, "roe": None,
           "inputs": {**FIN["inputs"], "stockholders_equity": -5}}
    s = gs.compute_score(fin, MKT, "Strategic Partnership")
    assert s["inputs"]["metrics"]["debt_to_equity"]["score"] == 0
    assert s["inputs"]["metrics"]["roe"]["score"] == 0


def test_currency_mismatch_is_unreliable():
    assert gs.compute_score(FIN, MKT, "Strategic Partnership", currency_mismatch=True)["reliable"] is False


def test_weights_sum_to_100():
    for weights in config.SCORE_WEIGHTS.values():
        assert sum(weights.values()) == 100


def test_suspended_shares_get_no_price_or_risk_score():
    flat = {**MKT, "return_1m": 0.0, "return_3m": 0.0, "return_1y": 0.0, "volatility_30d": 0.0,
            "max_drawdown_90d": 0.0, "flags": [{"code": "TRADING_SUSPENDED", "severity": "HIGH", "message": "x"}]}
    s = gs.compute_score(FIN, flat, "Strategic Partnership")
    assert s["price_score"] is None and s["risk_score"] is None
    assert s["total_score"] == 100 and set(s["inputs"]["weights_used"]) == {"profitability", "leverage", "cash_flow"}
    assert s["data_coverage"] < config.SCORE_MIN_COVERAGE and s["reliable"] is False


def test_other_market_flags_keep_the_price_scores():
    s = gs.compute_score(FIN, {**MKT, "flags": [{"code": "DEEP_DRAWDOWN", "severity": "MEDIUM", "message": "x"}]},
                         "Strategic Partnership")
    assert s["price_score"] == 100 and s["risk_score"] == 100
