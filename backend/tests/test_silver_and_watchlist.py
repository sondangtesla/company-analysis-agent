import json
from datetime import date
from pathlib import Path

import pytest

from pipeline import gold_ratios, silver_statements as ss
from schemas import WatchlistRowIn, parse_idr_amount, parse_modules
import watchlist

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def group(rows):
    periods = {}
    for r in rows:
        periods.setdefault((r["frequency"], r["period_end"]), {}).setdefault(r["statement"], {})[r["line_item_key"]] = r["value"]
    return periods


def test_tlkm_flatten_and_direct_method_mapping():
    payload = load("tlkm_statements.json")
    rows = ss.flatten(payload["statements"])
    expected = sum(len(items) for f in payload["statements"].values() for s in f.values() for items in s.values())
    assert len(rows) == expected
    assert all(r["value"] == r["value"] for r in rows)                      # no NaN
    ratios, _ = gold_ratios.compute_all(group(rows))
    latest = gold_ratios.latest_annual(ratios)
    assert latest["inputs"]["methods"]["operating_cash_flow"] == "direct_method"
    assert latest["free_cash_flow"] is not None
    assert latest["current_ratio"] < 1.0
    assert "LOW_LIQUIDITY" in [f["code"] for f in latest["flags"]]


def test_tlkm_partial_period_detected_and_no_currency_issue():
    payload = load("tlkm_statements.json")
    issues = ss.quality_checks(payload["statements"], payload["info"], None)
    names = {i["check_name"] for i in issues}
    assert "partial_period" in names
    assert "currency_mismatch" not in names


def test_usd_reporter_gets_currency_mismatch():
    payload = load("adro_statements.json")
    issues = ss.quality_checks(payload["statements"], payload["info"], None)
    assert any(i["check_name"] == "currency_mismatch" and i["severity"] == "error" for i in issues)


def test_unrecoverable_gap():
    statements = {"quarterly": {"balance_sheet": {"2026-06-30": {"x": 1}, "2026-09-30": {"x": 1}}}}
    assert any(i["check_name"] == "unrecoverable_gap" for i in ss.quality_checks(statements, {}, date(2025, 9, 30)))
    assert not any(i["check_name"] == "unrecoverable_gap" for i in ss.quality_checks(statements, {}, date(2026, 3, 31)))


@pytest.mark.parametrize("raw, symbol", [("tlkm", "TLKM.JK"), (" TLKM.JK ", "TLKM.JK"), ("BBCA.JK", "BBCA.JK")])
def test_normalize_symbol(raw, symbol):
    assert watchlist.normalize_symbol(raw) == symbol


@pytest.mark.parametrize("symbol, ok", [("TLKM.JK", True), ("T$LK.JK", False), ("", False), ("A" * 20, False)])
def test_valid_format(symbol, ok):
    assert watchlist.valid_format(symbol) is ok


def test_row_validation():
    row = WatchlistRowIn.model_validate({
        "ticker": "akra", "company_name": " AKR Corporindo ", "relationship_status": "Candidate",
        "evaluation_purpose": "minority investment", "deal_value": "Rp50.000.000.000", "analysis_modules": "l3, L1",
    })
    assert row.ticker == "AKRA" and row.company_name == "AKR Corporindo"
    assert row.relationship_status == "candidate" and row.evaluation_purpose == "Minority Investment"
    assert row.deal_value == 50_000_000_000 and row.analysis_modules == ["L1", "L3"]


@pytest.mark.parametrize("value, expected", [(5e9, 5e9), ("5000000000", 5e9), ("Rp 5,000,000,000", 5e9)])
def test_parse_idr_amount(value, expected):
    assert parse_idr_amount(value) == expected


def test_parse_modules_rejects_unknown():
    assert parse_modules("") is None
    with pytest.raises(ValueError):
        parse_modules("L4")


def test_upsert_rows_reports_invalid_rows_without_touching_the_database():
    results = watchlist.upsert_rows([
        {"ticker": "T$LK", "company_name": "x", "relationship_status": "candidate",
         "evaluation_purpose": "Joint Venture", "deal_value": 1, "sheet_row": 2},
        {"ticker": "NOPE", "company_name": "x", "relationship_status": "candidate",
         "evaluation_purpose": "Joint Venture", "deal_value": 1, "sheet_row": 3},
        {"ticker": "TLKM", "company_name": "x", "relationship_status": "partner",
         "evaluation_purpose": "Joint Venture", "deal_value": 1, "sheet_row": 4},
    ], price_check=lambda s: False)
    assert [r.intake_status for r in results] == ["invalid_ticker", "invalid_ticker", "error"]
    assert results[0].sheet_row == 2 and results[1].ticker == "NOPE.JK"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_deal_value_is_optional(value):
    row = WatchlistRowIn.model_validate({"ticker": "AKRA", "company_name": "AKR", "relationship_status": "candidate",
                                         "evaluation_purpose": "Joint Venture", "deal_value": value})
    assert row.deal_value is None


def test_deal_value_must_be_positive_when_given():
    with pytest.raises(ValueError):
        WatchlistRowIn.model_validate({"ticker": "AKRA", "company_name": "AKR", "relationship_status": "candidate",
                                       "evaluation_purpose": "Joint Venture", "deal_value": 0})
