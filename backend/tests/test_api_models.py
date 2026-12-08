"""D4.9: the GET endpoints the dashboard reads declare response models, and the models keep the JSON unchanged."""
from datetime import datetime, timezone
from decimal import Decimal

import main
from api_models import WatchlistRow

DASHBOARD_GETS = {
    "/watchlist": "WatchlistRow",
    "/companies/{ticker}": "CompanyDetail",
    "/reviews": "BatchSummary",
    "/reviews/{batch_id}": "BatchDetail",
    "/reviews/items/{review_id}": "ReviewItemReport",
}


def test_dashboard_gets_have_typed_responses():
    paths = main.app.openapi()["paths"]
    for path, model in DASHBOARD_GETS.items():
        schema = paths[path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        ref = schema.get("$ref") or schema.get("items", {}).get("$ref", "")
        assert ref.endswith(f"/{model}"), f"{path} -> {schema}"
    created = paths["/reviews"]["post"]["responses"]["201"]["content"]["application/json"]["schema"]
    assert created["$ref"].endswith("/BatchCreated")


def test_numeric_columns_stay_strings_and_unknown_keys_are_dropped():
    now = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    row = {"ticker": "TLKM.JK", "company_name": "PT Telkom Indonesia (Persero) Tbk",
           "relationship_status": "active_partner", "evaluation_purpose": "Strategic Partnership",
           "deal_value": Decimal("250000000000.00"), "added_via": "spreadsheet", "added_at": now, "updated_at": now,
           "total_score": Decimal("66.42"), "band": "needs_attention", "open_event_count": 0,
           "market_flags": [{"code": "DEEP_DRAWDOWN", "message": "x", "severity": "MEDIUM"}],
           "not_a_column": 1}
    out = WatchlistRow.model_validate(row).model_dump(mode="json")
    assert out["deal_value"] == "250000000000.00"
    assert out["total_score"] == "66.42"
    assert out["added_at"] == "2026-12-07T09:00:00Z"
    assert "not_a_column" not in out
