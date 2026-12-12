"""D5.6: choosing which L3 checksums to clear (no database needed)."""
from clear_l3_checksums import gemini_models, pick


def _row(review_id, model=None, reused_from=None, provider="gemini"):
    calls = [] if model is None and reused_from else [{"provider": provider, "model": model}]
    return {"review_id": review_id, "document_analysis_reused_from": reused_from,
            "llm_usage": {"calls": calls} if calls else None}


def test_gemini_models_ignores_other_providers():
    usage = {"calls": [{"provider": "embedding", "model": "text-embedding-3-small"},
                       {"provider": "gemini", "model": "gemini-3.5-flash-lite"}]}
    assert gemini_models(usage) == ["gemini-3.5-flash-lite"]
    assert gemini_models(None) == []


def test_picks_flash_lite_and_keeps_flash():
    rows = [_row("a", "gemini-3.5-flash-lite"), _row("b", "gemini-3.5-flash")]
    assert [r["review_id"] for r in pick(rows)] == ["a"]


def test_picks_rows_reused_from_flash_lite_including_chains():
    rows = [_row("a", "gemini-3.5-flash-lite"), _row("b", reused_from="a"), _row("c", reused_from="b"),
            _row("d", "gemini-3.5-flash"), _row("e", reused_from="d")]
    assert sorted(r["review_id"] for r in pick(rows)) == ["a", "b", "c"]


def test_unknown_model_is_kept():
    rows = [_row("a", None, provider="gemini")]
    assert pick(rows) == []
