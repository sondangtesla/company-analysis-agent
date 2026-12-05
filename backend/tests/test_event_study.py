"""Event study (step 2.5, D1.24, D2.14): event day, windows, raw and abnormal returns."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

import news

# Sessions around the 2026 year end: 24-25 Dec are IDX holidays, 26-27 Dec a weekend.
SESSIONS = [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14, 15, 16, 17, 18, 21, 22, 23, 28, 29, 30)]


def close_of(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 8, 50, tzinfo=timezone.utc)      # 15:50 WIB


def prices(start: float, step: float) -> dict[date, float]:
    return {d: start + step * i for i, d in enumerate(SESSIONS)}


def test_date_only_on_a_session_day():
    assert news.locate_event(date(2026, 12, 3), SESSIONS, close_of) == (date(2026, 12, 2), date(2026, 12, 3))


def test_publication_on_a_holiday_uses_the_next_session():
    assert news.locate_event(date(2026, 12, 25), SESSIONS, close_of) == (date(2026, 12, 23), date(2026, 12, 28))


def test_publication_after_the_close_moves_to_the_next_session():
    wib = news.MARKET_TZ
    after = datetime(2026, 12, 3, 16, 30, tzinfo=wib)
    before = datetime(2026, 12, 3, 10, 0, tzinfo=wib)
    assert news.locate_event(after, SESSIONS, close_of) == (date(2026, 12, 3), date(2026, 12, 4))
    assert news.locate_event(before, SESSIONS, close_of) == (date(2026, 12, 2), date(2026, 12, 3))
    # UTC timestamp 09:30 = 16:30 WIB -> after the close; a naive timestamp is read as WIB
    assert news.locate_event(datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc), SESSIONS, close_of)[1] == \
        date(2026, 12, 4)
    assert news.locate_event(datetime(2026, 12, 3, 16, 30), SESSIONS, close_of)[1] == date(2026, 12, 4)


def test_friday_after_close_goes_to_monday():
    friday = datetime(2026, 12, 4, 17, 0, tzinfo=news.MARKET_TZ)
    assert news.locate_event(friday, SESSIONS, close_of) == (date(2026, 12, 4), date(2026, 12, 7))


def test_no_date_gives_empty_returns():
    row = news.event_returns(None, SESSIONS, close_of, {}, {}, lambda d: 1.0)
    assert row["no_date"] is True
    assert all(row[k] is None for k in ("base_date", "return_t1", "return_t5", "abnormal_return_t1"))


def test_outside_the_session_list():
    assert news.locate_event(date(2027, 1, 5), SESSIONS, close_of) is None
    assert news.locate_event(date(2026, 12, 1), SESSIONS, close_of) is None      # no t-1 in the list


def test_raw_and_abnormal_returns_with_known_beta():
    stock = {date(2026, 12, 2): 100.0, date(2026, 12, 4): 110.0, date(2026, 12, 10): 90.0}
    bench = {date(2026, 12, 2): 1000.0, date(2026, 12, 4): 1020.0, date(2026, 12, 10): 990.0}
    row = news.event_returns(date(2026, 12, 3), SESSIONS, close_of, stock, bench, lambda d: 1.5)
    assert row["base_date"] == date(2026, 12, 2) and row["event_date"] == date(2026, 12, 3)
    assert row["return_t1"] == pytest.approx(0.10)
    assert row["abnormal_return_t1"] == pytest.approx(0.10 - 1.5 * 0.02)
    assert row["return_t5"] == pytest.approx(-0.10)                # t+5 = 10 Dec
    assert row["abnormal_return_t5"] == pytest.approx(-0.10 - 1.5 * -0.01)
    assert row["beta_used"] == 1.5


def test_no_beta_leaves_abnormal_returns_empty():
    row = news.event_returns(date(2026, 12, 3), SESSIONS, close_of, prices(100, 1), prices(1000, 1), lambda d: None)
    assert row["return_t1"] is not None and row["abnormal_return_t1"] is None and row["beta_used"] is None


def test_missing_prices_leave_that_window_empty():
    stock = prices(100, 1)
    del stock[date(2026, 12, 10)]                                  # t+5 of a 3 Dec article
    row = news.event_returns(date(2026, 12, 3), SESSIONS, close_of, stock, prices(1000, 1), lambda d: 1.0)
    assert row["return_t1"] is not None and row["return_t5"] is None and row["abnormal_return_t5"] is None


def test_window_beyond_the_last_session():
    row = news.event_returns(date(2026, 12, 29), SESSIONS, close_of, prices(100, 1), prices(1000, 1), lambda d: 1.0)
    assert row["return_t1"] is not None and row["return_t5"] is None


def test_beta_is_taken_on_the_base_date():
    seen = []
    news.event_returns(date(2026, 12, 25), SESSIONS, close_of, prices(100, 1), prices(1000, 1),
                       lambda d: seen.append(d) or 1.0)
    assert seen == [date(2026, 12, 23)]
