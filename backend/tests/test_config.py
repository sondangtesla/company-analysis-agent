import pytest

import config


def test_missing_database_url_gives_clear_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(config.ConfigError, match="DATABASE_URL is not set"):
        config.database_url()


def test_idx_market_defaults():
    assert config.MARKET_SUFFIX == ".JK"
    assert config.MARKET_BENCHMARK == "^JKSE"
    assert config.MARKET_CALENDAR == "XIDX"
    assert config.MARKET_CURRENCY == "IDR"
    assert config.OUTPUT_LANGUAGE == "id"


def test_decided_thresholds():
    assert config.PRICE_SHOCK_RETURN_1M == -0.20
    assert config.DEEP_DRAWDOWN_90D == -0.40
    assert config.VOLATILITY_SPIKE_RATIO == 2.5
    assert config.PRICE_BACKFILL_DAYS == 730


def test_every_purpose_has_a_profile():
    assert set(config.PURPOSE_PROFILE.values()) == set(config.SCORE_WEIGHTS)
