from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

import config
from pipeline import fetch_statements as fs
from pipeline import prices
from pipeline.common import payload_hash, snake_case

WIB = timezone(timedelta(hours=7))


@pytest.mark.parametrize("now, expected", [
    (datetime(2026, 12, 3, 15, 0, tzinfo=WIB), date(2026, 12, 2)),    # Thursday before the close
    (datetime(2026, 12, 3, 16, 0, tzinfo=WIB), date(2026, 12, 3)),    # Thursday after the close
    (datetime(2026, 12, 6, 12, 0, tzinfo=WIB), date(2026, 12, 4)),    # Sunday -> Friday
    (datetime(2026, 12, 25, 18, 0, tzinfo=WIB), date(2026, 12, 23)),  # Christmas holiday (24-25 Dec closed)
])
def test_last_completed_session(now, expected):
    assert prices.last_completed_session(now) == expected


def test_last_completed_session_requires_timezone():
    with pytest.raises(ValueError):
        prices.last_completed_session(datetime(2026, 12, 3, 16, 0))


def test_fetch_start_watermark():
    last = date(2026, 12, 3)
    assert prices.fetch_start(None, last) == last - timedelta(days=config.PRICE_BACKFILL_DAYS)
    assert prices.fetch_start(last, last) is None
    assert prices.fetch_start(date(2026, 11, 28), last) == date(2026, 11, 29)


def test_download_frame_to_rows_drops_unclosed_and_nan():
    idx = pd.to_datetime(["2026-12-02", "2026-12-03", "2026-12-04"])
    columns = pd.MultiIndex.from_product([["Open", "High", "Low", "Close", "Adj Close", "Volume"], ["A.JK", "B.JK"]])
    frame = pd.DataFrame(1.0, index=idx, columns=columns)
    frame[("Close", "B.JK")] = [float("nan"), 5.0, 6.0]
    rows = prices.download_frame_to_rows(frame, ["A.JK", "B.JK"], date(2026, 12, 3))
    assert [r["trade_date"] for r in rows["A.JK"]] == [date(2026, 12, 2), date(2026, 12, 3)]
    assert [r["close"] for r in rows["B.JK"]] == [5.0]
    assert rows["A.JK"][0]["volume"] == 1


def test_serialize_statement_drops_nan():
    df = pd.DataFrame({pd.Timestamp("2025-12-31"): [1.0, float("nan")], pd.Timestamp("2024-12-31"): [2.0, 3.0]},
                      index=["Total Revenue", "Net Income"])
    out = fs.serialize_statement(df)
    assert out == {"2025-12-31": {"Total Revenue": 1.0}, "2024-12-31": {"Total Revenue": 2.0, "Net Income": 3.0}}
    assert fs.serialize_statement(None) == {}


def test_payload_hash_is_stable_and_order_independent():
    a = {"x": {"b": 1, "a": 2}, "y": [1, 2]}
    b = {"y": [1, 2], "x": {"a": 2, "b": 1}}
    assert payload_hash(a) == payload_hash(b)
    assert payload_hash(a) != payload_hash({**a, "z": 1})


def test_freshness_decision():
    now = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
    assert fs.is_fresh(now - timedelta(hours=23), now) is True
    assert fs.is_fresh(now - timedelta(hours=24), now) is False
    assert fs.is_fresh(now - timedelta(hours=1), now, force_refresh=True) is False
    assert fs.is_fresh(None, now) is False


def test_snake_case():
    assert snake_case("Cash Flowsfromusedin Operating Activities Direct") == \
        "cash_flowsfromusedin_operating_activities_direct"
    assert snake_case("Net Income (Loss)") == "net_income_loss"
