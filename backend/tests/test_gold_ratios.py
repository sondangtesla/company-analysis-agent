from datetime import date

import pytest

from pipeline import gold_ratios as gr


def stmts(bs=None, inc=None, cf=None):
    return {"balance_sheet": bs or {}, "income_statement": inc or {}, "cash_flow": cf or {}}


BASE = dict(
    bs={"current_assets": 200, "current_liabilities": 100, "total_debt": 50, "stockholders_equity": 100,
        "ordinary_shares_number": 10},
    inc={"total_revenue": 1000, "operating_income": 150, "net_income": 100},
    cf={"operating_cash_flow": 120, "capital_expenditure": -40},
)


def values(**override):
    parts = {k: dict(v) for k, v in BASE.items()}
    for key, val in override.items():
        section, item = key.split("__")
        if val is None:
            parts[section].pop(item, None)
        else:
            parts[section][item] = val
    return gr.extract_inputs(stmts(**parts))[0]


def codes(result):
    return sorted(f["code"] for f in result["flags"])


def test_healthy_company_has_no_flags():
    r = gr.compute_period(values(), None, 0, "annual")
    assert r["current_ratio"] == 2.0
    assert r["debt_to_equity"] == 0.5
    assert r["operating_margin"] == 0.15
    assert r["free_cash_flow"] == 80
    assert r["fcf_margin"] == 0.08
    assert r["roe"] == 1.0
    assert r["ocf_margin"] == 0.12
    assert r["earnings_quality"] == 1.2
    assert codes(r) == [] and r["risk_signal"] == "LOW"


@pytest.mark.parametrize("override, expected", [
    ({"bs__current_assets": 99.9}, ["LOW_LIQUIDITY"]),
    ({"bs__current_assets": 100}, []),                       # exactly 1.0 is not below
    ({"bs__total_debt": 200.1}, ["HIGH_LEVERAGE"]),
    ({"bs__total_debt": 200}, []),                           # exactly 2.0 is not above
    ({"bs__stockholders_equity": 0}, ["NEGATIVE_EQUITY"]),
    ({"bs__stockholders_equity": -5}, ["NEGATIVE_EQUITY"]),
    ({"inc__operating_income": -1}, ["OPERATING_LOSS"]),
    ({"inc__operating_income": 49.9}, ["THIN_OPERATING_MARGIN"]),
    ({"inc__operating_income": 50}, []),
    ({"cf__operating_cash_flow": 30}, ["NEGATIVE_FCF"]),
    ({"cf__operating_cash_flow": -10}, ["NEGATIVE_FCF", "PROFIT_WITHOUT_CASH"]),
])
def test_flag_edges(override, expected):
    assert codes(gr.compute_period(values(**override), None, 0, "annual")) == expected


def test_zero_denominators_and_missing_items():
    r = gr.compute_period(values(bs__current_liabilities=0, inc__total_revenue=None), None, None, "annual")
    assert r["current_ratio"] is None
    assert r["operating_margin"] is None and r["fcf_margin"] is None
    r = gr.compute_period(values(cf__capital_expenditure=None), None, None, "annual")
    assert r["free_cash_flow"] is None


def test_negative_equity_makes_der_and_roe_undefined():
    r = gr.compute_period(values(bs__stockholders_equity=-10), None, 0, "annual")
    assert r["debt_to_equity"] is None and r["roe"] is None


def test_loss_two_years_only_for_annual():
    v = values(inc__net_income=-5)
    assert "LOSS_TWO_YEARS" in codes(gr.compute_period(v, None, 2, "annual"))
    assert "LOSS_TWO_YEARS" not in codes(gr.compute_period(v, None, 1, "annual"))
    assert "LOSS_TWO_YEARS" not in codes(gr.compute_period(v, None, 2, "quarterly"))


@pytest.mark.parametrize("severities, signal", [
    ([], "LOW"), (["MEDIUM"], "LOW"), (["MEDIUM", "MEDIUM"], "MEDIUM"), (["HIGH"], "MEDIUM"),
    (["HIGH", "MEDIUM"], "MEDIUM"), (["HIGH", "HIGH"], "HIGH"),
])
def test_risk_signal_rule(severities, signal):
    assert gr.risk_signal([{"code": str(i), "severity": s} for i, s in enumerate(severities)]) == signal


def test_operating_cash_flow_mapping():
    direct = gr.extract_inputs(stmts(cf={"cash_flowsfromusedin_operating_activities_direct": 70,
                                         "capital_expenditure": -20}))
    assert direct[0]["operating_cash_flow"] == 70 and direct[1]["operating_cash_flow"] == "direct_method"
    derived = gr.extract_inputs(stmts(cf={"free_cash_flow": 50, "capital_expenditure": -20}))
    assert derived[0]["operating_cash_flow"] == 70 and derived[1]["operating_cash_flow"] == "fcf_minus_capex"


def test_total_debt_fallback():
    v, m = gr.extract_inputs(stmts(bs={"long_term_debt": 30, "current_debt": 5}))
    assert v["total_debt"] == 35 and m["total_debt"] == "long_term_plus_current"


def test_compute_all_growth_losses_and_issues():
    periods = {
        ("annual", date(2024, 12, 31)): stmts(bs=BASE["bs"], inc={"total_revenue": 800, "operating_income": 10,
                                                                 "net_income": -5}, cf=BASE["cf"]),
        ("annual", date(2025, 12, 31)): stmts(bs=BASE["bs"], inc={"total_revenue": 1000, "operating_income": 10,
                                                                 "net_income": -1},
                                              cf={"operating_cash_flow": 120, "capital_expenditure": 40}),
    }
    rows, issues = gr.compute_all(periods)
    latest = gr.latest_annual(rows)
    assert latest["period_end"] == date(2025, 12, 31)
    assert latest["revenue_growth"] == pytest.approx(0.25)
    assert latest["loss_years"] == 2
    assert "LOSS_TWO_YEARS" in codes(latest)
    assert any(i["check_name"] == "capex_sign" for i in issues)


def altman_values(**kw):
    base = {"total_assets": 1000, "total_liabilities": 500, "working_capital": 100, "retained_earnings": 200,
            "ebit": 100, "stockholders_equity": 500}
    base.update(kw)
    return base


def test_altman_formula():
    z = gr.altman_z(altman_values())
    expected = 3.25 + 6.56 * 0.1 + 3.26 * 0.2 + 6.72 * 0.1 + 1.05 * 1.0
    assert z == pytest.approx(expected)


@pytest.mark.parametrize("z, zone", [(5.86, "safe"), (5.85, "grey"), (4.15, "grey"), (4.14, "distress"),
                                     (-3, "distress"), (None, None)])
def test_altman_zone_edges(z, zone):
    assert gr.altman_zone(z) == zone


@pytest.mark.parametrize("override", [{"total_assets": None}, {"total_assets": 0}, {"total_liabilities": 0},
                                      {"retained_earnings": None}])
def test_altman_missing_or_invalid_inputs(override):
    assert gr.altman_z(altman_values(**override)) is None


def test_distress_zone_flag_and_fallbacks():
    v = values(**{"bs__total_assets": 1000, "bs__total_liabilities_net_minority_interest": 900,
                  "bs__retained_earnings": -400})
    assert v["working_capital"] == 100 and v["ebit"] == 150       # derived from CA-CL and operating income
    r = gr.compute_period(v, None, 0, "annual")
    assert r["altman_zone"] == "distress"
    assert "DISTRESS_ZONE" in codes(r)
