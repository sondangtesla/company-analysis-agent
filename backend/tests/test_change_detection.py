from datetime import date

from pipeline import change_detection as cd

HIGH_FCF = {"code": "NEGATIVE_FCF", "severity": "HIGH"}
HIGH_LEV = {"code": "HIGH_LEVERAGE", "severity": "HIGH"}
LIQ = {"code": "LOW_LIQUIDITY", "severity": "MEDIUM"}
SHOCK = {"code": "PRICE_SHOCK", "severity": "HIGH"}


def state(signal="LOW", fin=(), mkt=(), annual=date(2025, 12, 31), quarterly=date(2026, 9, 30)):
    return cd.build_state(signal, list(fin), list(mkt), annual, quarterly)


def types(events):
    return sorted(e["event_type"] for e in events)


def test_first_evaluation_creates_no_events():
    assert cd.detect(None, state("HIGH", [HIGH_FCF, HIGH_LEV], [SHOCK])) == []


def test_no_change_no_events():
    assert cd.detect(state("MEDIUM", [LIQ]), state("MEDIUM", [LIQ])) == []


def test_risk_signal_worsened_uses_new_level_as_severity():
    events = cd.detect(state("LOW"), state("MEDIUM", [HIGH_FCF]))
    worsened = [e for e in events if e["event_type"] == "risk_signal_worsened"][0]
    assert worsened["severity"] == "MEDIUM"
    assert types(events) == ["new_high_financial_flag", "risk_signal_worsened"]


def test_improvement_creates_no_event():
    assert cd.detect(state("HIGH", [HIGH_FCF, HIGH_LEV]), state("LOW")) == []


def test_new_high_market_flag():
    events = cd.detect(state(), state(mkt=[SHOCK]))
    assert types(events) == ["new_high_market_flag"] and events[0]["severity"] == "HIGH"


def test_medium_flags_alone_do_not_create_flag_events():
    assert cd.detect(state(), state(fin=[LIQ], mkt=[{"code": "DEEP_DRAWDOWN", "severity": "MEDIUM"}])) == []


def test_new_fiscal_period_is_low():
    events = cd.detect(state(), state(quarterly=date(2026, 12, 31)))
    assert types(events) == ["new_fiscal_period"] and events[0]["severity"] == "LOW"


def test_long_gap_produces_one_consolidated_event_per_type():
    old = state("LOW", annual=date(2024, 12, 31), quarterly=date(2025, 6, 30))
    new = state("HIGH", [HIGH_FCF, HIGH_LEV], [SHOCK], annual=date(2025, 12, 31), quarterly=date(2026, 9, 30))
    events = cd.detect(old, new)
    assert types(events) == ["new_fiscal_period", "new_high_financial_flag", "new_high_market_flag",
                             "risk_signal_worsened"]
    fin = [e for e in events if e["event_type"] == "new_high_financial_flag"][0]
    assert fin["current"]["new"] == ["HIGH_LEVERAGE", "NEGATIVE_FCF"]
    period = [e for e in events if e["event_type"] == "new_fiscal_period"][0]
    assert set(period["current"]) == {"latest_annual_period", "latest_quarterly_period"}
