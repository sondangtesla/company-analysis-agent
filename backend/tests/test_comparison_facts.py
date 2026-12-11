"""Company comparison fact sheet (implementation/comparison_design.md): facts, marks and warnings."""
from __future__ import annotations

from datetime import datetime, timezone

import document_approvals as approvals
from comparison_facts import build_facts

ASPECTS = ("price", "risk", "profitability", "leverage", "cash_flow")


def item(ticker, *, modules=("L1", "L2", "L3"), sector="Energy", gaps=(), going_concern="no",
         opinion="unqualified", flags=(), reliable=True, risk_level="MEDIUM", profile="partner",
         completed_at=datetime(2026, 12, 11, tzinfo=timezone.utc), **scores):
    """A minimal completed review item; keyword scores set single aspect scores."""
    document = None
    if "L3" in modules and not gaps:
        document = {"auditor_opinion": {"opinion": opinion, "auditor": "KAP", "page_number": 1},
                    "going_concern": {"doubt": going_concern, "detail": None, "page_number": 2},
                    "figure_checks": [{"metric": "revenue", "report_value": 1.0, "matches": True}],
                    "analyst_checklist": [{"item": "debt_due_12m", "status": "found", "summary": "Utang jatuh tempo",
                                           "page_number": 3, "section": None}]}
    return {
        "ticker": ticker, "company_name": f"PT {ticker}", "sector": sector, "review_id": f"id-{ticker}",
        "completed_at": completed_at, "modules": list(modules), "ai_risk_level": risk_level,
        "ai_recommendation": "CONTINUE_WITH_CONDITIONS", "document_analysis": document,
        "web_research": {"overall_tone": "campuran"} if "L2" in modules else None,
        "gold_snapshot": {"score": {"profile": profile}},
        "report": {"recommended_conditions": [], "diligence_gaps": list(gaps), "gold": {
            "total_score": 60.0, "band": "needs_attention", "score_reliable": reliable, "flags": list(flags),
            "aspect_scores": {key: scores.get(key, 50.0) for key in ASPECTS}}},
    }


def fact(sheet, fact_id):
    return next(f for f in sheet["facts"] if f["id"] == fact_id)


def critical(sheet):
    return {f["id"] for f in sheet["facts"] if f["critical"]}


def test_companies_are_alphabetical():
    sheet = build_facts([item("WIKA.JK"), item("AKRA.JK")])
    assert [c["ticker"] for c in sheet["companies"]] == ["AKRA.JK", "WIKA.JK"]
    assert sheet["companies"][0]["reviewed_at"] == "2026-12-11T00:00:00+00:00"


def test_marks_need_a_ten_point_gap():
    sheet = build_facts([item("A.JK", cash_flow=70, risk=58), item("B.JK", cash_flow=40, risk=50)])
    assert sheet["marks"]["cash_flow"] == {"stronger": ["A.JK"], "weaker": ["B.JK"]}
    assert sheet["marks"]["risk"] == {"stronger": [], "weaker": []}


def test_a_gap_of_exactly_ten_is_marked_despite_float_noise():
    sheet = build_facts([item("A.JK", price=64.1), item("B.JK", price=54.1)])
    assert sheet["marks"]["price"] == {"stronger": ["A.JK"], "weaker": ["B.JK"]}


def test_near_equal_scores_share_a_mark():
    sheet = build_facts([item("A.JK", cash_flow=70, risk=60), item("B.JK", cash_flow=68, risk=52),
                         item("C.JK", cash_flow=40, risk=45)])
    assert sheet["marks"]["cash_flow"] == {"stronger": ["A.JK", "B.JK"], "weaker": ["C.JK"]}
    assert sheet["marks"]["risk"] == {"stronger": ["A.JK"], "weaker": ["C.JK"]}   # B is near both ends


def test_a_missing_score_gets_no_mark():
    sheet = build_facts([item("A.JK", leverage=None), item("B.JK", leverage=40)])
    assert sheet["marks"]["leverage"] == {"stronger": [], "weaker": []}
    assert fact(sheet, "A.JK.leverage")["value"] == "tidak tersedia"


def test_scores_use_a_decimal_comma():
    sheet = build_facts([item("A.JK", cash_flow=72.45), item("B.JK", cash_flow=70.0)])
    assert fact(sheet, "A.JK.cash_flow")["value"] == "72,45"
    assert fact(sheet, "B.JK.cash_flow")["value"] == "70"


def test_critical_facts():
    flags = [{"code": "NEGATIVE_EQUITY", "severity": "HIGH", "message": "x"},
             {"code": "LOW_LIQUIDITY", "severity": "MEDIUM", "message": "y"}]
    sheet = build_facts([item("A.JK", going_concern="yes", opinion="qualified", flags=flags),
                         item("B.JK", reliable=False, risk_level="HIGH")])
    assert critical(sheet) == {"A.JK.going_concern", "A.JK.auditor_opinion", "A.JK.flag.NEGATIVE_EQUITY",
                               "B.JK.score_reliable", "B.JK.risk_level"}
    assert fact(sheet, "A.JK.flag.NEGATIVE_EQUITY")["label"] == "Ekuitas negatif"
    assert fact(sheet, "A.JK.flag.LOW_LIQUIDITY")["value"] == "ada (peringatan sedang)"


def test_a_diligence_gap_is_critical_and_translated():
    sheet = build_facts([item("A.JK"), item("B.JK", gaps=["Annual report analysis failed: Gemini 429"])])
    gap = fact(sheet, "B.JK.gap.1")
    assert gap["critical"] and gap["value"] == "Analisis laporan tahunan gagal; kesimpulan tidak memakai dokumen."
    declined = build_facts([item("A.JK"), item("B.JK", gaps=[approvals.GAP_DECLINED])])
    assert "ditolak" in fact(declined, "B.JK.gap.1")["value"]


def test_missing_l3_is_not_good_news():
    sheet = build_facts([item("A.JK", modules=["L1"]), item("B.JK")])
    for key in ("auditor_opinion", "going_concern", "checklist.debt_due_12m", "news_tone"):
        assert fact(sheet, f"A.JK.{key}")["value"] == "tidak tersedia"
    assert fact(sheet, "B.JK.checklist.debt_due_12m")["value"] == "Utang jatuh tempo"
    assert fact(sheet, "B.JK.checklist.related_party")["value"] == "tidak tersedia"


def test_only_mismatched_figures_become_facts():
    other = item("B.JK")
    other["document_analysis"]["figure_checks"] = [
        {"metric": "net_income", "report_value": 2.0, "matches": False, "difference_pct": 3.25}]
    sheet = build_facts([item("A.JK"), other])
    assert [f["id"] for f in sheet["facts"] if f["key"].startswith("figure_mismatch")] == [
        "B.JK.figure_mismatch.net_income"]
    assert "3,25%" in fact(sheet, "B.JK.figure_mismatch.net_income")["value"]


def test_every_company_has_the_same_base_facts():
    sheet = build_facts([item("A.JK", modules=["L1"]), item("B.JK")])
    keys = lambda ticker: [f["key"] for f in sheet["facts"] if f["ticker"] == ticker]
    assert keys("A.JK") == keys("B.JK")
    assert len(keys("A.JK")) == 21   # 3 score facts, 5 aspects, 3 AI conclusion, 2 audit, 7 checklist, news tone
    assert len({f["id"] for f in sheet["facts"]}) == len(sheet["facts"])


def test_no_warnings_for_comparable_reviews():
    assert build_facts([item("A.JK"), item("B.JK")])["warnings"] == []


def test_warns_when_reviews_are_not_comparable():
    sheet = build_facts([item("A.JK", sector="Energy", profile="partner"),
                         item("B.JK", sector="Industrials", profile="investment", modules=["L1"],
                              completed_at=datetime(2026, 10, 1, tzinfo=timezone.utc))])
    text = " ".join(sheet["warnings"])
    assert len(sheet["warnings"]) == 4
    for word in ("sektor", "profil skor", "30 hari", "Modul"):
        assert word in text
