"""Acceptance criterion 1 (fase2.md §7): strict validation of every AI output, plus the sheet and decision inputs."""
from __future__ import annotations

import copy
from datetime import date, datetime

import pytest
from pydantic import ValidationError

import reviews
from schemas import (CHECKLIST_ITEMS, AssessmentOut, DecisionIn, DocumentAnalysisOut, RelationshipAssessmentRowIn,
                     WebResearchOut)


# ---------------------------------------------------------------------------
# Final assessment
# ---------------------------------------------------------------------------
def assessment(**overrides):
    base = {"ticker": "EXCL", "review_type": "partner", "modules": ["L1", "L2"], "trigger_reason": "change_detected",
            "risk_level": "HIGH", "headline": "Leverage naik, pembayaran terlambat",
            "risk_summary_reason": "Ringkasan.", "key_changes": ["DER naik ke 2.4"],
            "quant_analysis": "Analisis kuantitatif.", "relationship_assessment": "Pembayaran terlambat 45 hari.",
            "price_news_correlation": "Berita negatif diikuti penurunan harga.",
            "recommendation": "CONTINUE_WITH_CONDITIONS", "recommended_conditions": ["Jaminan pembayaran"]}
    return {**base, **overrides}


def test_valid_partner_assessment():
    out = AssessmentOut.model_validate(assessment(modules="L2,L1"))
    assert out.modules == ["L1", "L2"] and out.recommended_conditions == ["Jaminan pembayaran"]


def test_partner_enum_rejected_on_candidate_review():
    with pytest.raises(ValidationError, match="candidate review must be one of"):
        AssessmentOut.model_validate(assessment(review_type="candidate", recommendation="CONTINUE"))


def test_candidate_enum_rejected_on_partner_review():
    with pytest.raises(ValidationError, match="partner review must be one of"):
        AssessmentOut.model_validate(assessment(recommendation="PROCEED"))


@pytest.mark.parametrize("review_type,recommendation", [("partner", "CONTINUE_WITH_CONDITIONS"),
                                                        ("candidate", "PROCEED_WITH_CONDITIONS")])
def test_missing_conditions_rejected(review_type, recommendation):
    with pytest.raises(ValidationError, match="recommended_conditions must contain"):
        AssessmentOut.model_validate(assessment(review_type=review_type, recommendation=recommendation,
                                                recommended_conditions=["  "]))


def test_conditions_cleared_without_conditions_recommendation():
    out = AssessmentOut.model_validate(assessment(recommendation="CONTINUE", recommended_conditions=["x"]))
    assert out.recommended_conditions == []


def test_quant_analysis_required_with_l1():
    with pytest.raises(ValidationError, match="quant_analysis is required"):
        AssessmentOut.model_validate(assessment(quant_analysis=""))
    assert AssessmentOut.model_validate(assessment(modules=["L2"], quant_analysis=None))


def test_relationship_section_required_for_partner_only():
    with pytest.raises(ValidationError, match="relationship_assessment is required"):
        AssessmentOut.model_validate(assessment(relationship_assessment=None))
    assert AssessmentOut.model_validate(assessment(review_type="candidate", recommendation="PROCEED",
                                                   relationship_assessment=None))


def test_length_limits_and_extra_fields():
    with pytest.raises(ValidationError):
        AssessmentOut.model_validate(assessment(headline="x" * 201))
    with pytest.raises(ValidationError):
        AssessmentOut.model_validate(assessment(risk_summary_reason="x" * 1000))
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        AssessmentOut.model_validate(assessment(score=90))


# ---------------------------------------------------------------------------
# L2 web research
# ---------------------------------------------------------------------------
ARTICLES = [
    {"url": "https://news.example.com/a", "title": "A", "published_at": "2026-11-02", "relevance": 0.9},
    {"url": "https://news.example.com/b", "title": "B", "published_at": "2026-11-03T16:30:00+07:00",
     "relevance": 0.8},
    {"url": "https://news.example.com/c", "title": "C (other company)", "relevance": 0.2},
]


def web(insight_urls, articles=None, **overrides):
    insights = [{"finding": f"F{i}", "why_it_matters": "W", "source_url": u} for i, u in enumerate(insight_urls)]
    return {"articles": copy.deepcopy(articles or ARTICLES), "insights": insights, "main_themes": ["Utang"],
            "overall_tone": "Negatif", **overrides}


def test_valid_web_research_and_dates():
    out = WebResearchOut.model_validate(web(["https://news.example.com/a", "https://news.example.com/b/",
                                             "https://news.example.com/a"]))
    assert out.articles[0].published_at == date(2026, 11, 2)
    assert isinstance(out.articles[1].published_at, datetime)
    assert out.articles[2].published_at is None


def test_insight_without_listed_source_rejected():
    with pytest.raises(ValidationError, match="is not in the articles list"):
        WebResearchOut.model_validate(web(["https://news.example.com/a"] * 2 + ["https://elsewhere.com/x"]))


def test_insight_from_irrelevant_article_rejected():
    with pytest.raises(ValidationError, match="below 0.5"):
        WebResearchOut.model_validate(web(["https://news.example.com/a"] * 2 + ["https://news.example.com/c"]))


@pytest.mark.parametrize("count", [2, 11])
def test_insight_count_limits(count):
    with pytest.raises(ValidationError, match="insights must contain 3-10"):
        WebResearchOut.model_validate(web(["https://news.example.com/a"] * count))


def test_duplicate_article_urls_are_merged():
    articles = ARTICLES + [{"url": "https://news.example.com/a/", "title": "A again", "relevance": 0.1}]
    out = WebResearchOut.model_validate(web(["https://news.example.com/a"] * 3, articles=articles))
    assert len(out.articles) == 3 and out.articles[0].relevance == 0.9


def test_bad_article_fields_rejected():
    with pytest.raises(ValidationError, match="http"):
        WebResearchOut.model_validate(web(["ftp://x"] * 3, articles=[{"url": "ftp://x", "title": "x",
                                                                     "relevance": 1}]))
    with pytest.raises(ValidationError, match="published_at"):
        WebResearchOut.model_validate(web(["https://a.com"] * 3, articles=[
            {"url": "https://a.com", "title": "x", "relevance": 1, "published_at": "kemarin"}]))


# ---------------------------------------------------------------------------
# L3 document analysis
# ---------------------------------------------------------------------------
def finding(page=12, not_found=False):
    return {"finding": "Risiko suku bunga", "why_it_matters": "W", "page_number": page, "section": "Risiko",
            "not_found": not_found}


def checklist():
    rows = [{"item": item, "status": "not_found"} for item in CHECKLIST_ITEMS]
    rows[0] = {"item": CHECKLIST_ITEMS[0], "status": "found", "summary": "Arus kas operasi positif.", "page_number": 2}
    return rows


def selection(**overrides):
    return {"page_map": [100, 110, 250], "total_pages": 400, "sections_found": ["statements"],
            "sections_missing": ["mda"], "sections_cut": [], "trimmed": True, **overrides}


def document(**overrides):
    base = {"fiscal_year": 2025, "disclosed_risks": [finding()], "narrative_vs_numbers": [finding(None, True)],
            "new_insights": [finding(40)],
            "figure_checks": [{"metric": "revenue", "report_value": 1.5e13, "page_number": 5},
                              {"metric": "net_income", "report_value": -1.2e12, "page_number": 6},
                              {"metric": "total_assets", "not_found": True}],
            "auditor_opinion": {"opinion": "unqualified", "auditor": "KAP X", "page_number": 3},
            "going_concern": {"doubt": "no"}, "analyst_checklist": checklist(),
            "notebook_url": "", "report_file_name": "EXCL_AR_2025.pdf"}
    return {**base, **overrides}


def test_valid_document_analysis():
    out = DocumentAnalysisOut.model_validate(document())
    assert out.notebook_url is None and out.narrative_vs_numbers[0].not_found


def test_finding_without_page_rejected():
    with pytest.raises(ValidationError, match="page_number is required"):
        DocumentAnalysisOut.model_validate(document(new_insights=[finding(None)]))


def test_not_found_with_page_rejected():
    with pytest.raises(ValidationError, match="must be empty when not_found"):
        DocumentAnalysisOut.model_validate(document(new_insights=[finding(4, True)]))


def test_figure_checks_need_each_metric_once():
    checks = document()["figure_checks"]
    with pytest.raises(ValidationError, match="exactly once"):
        DocumentAnalysisOut.model_validate(document(figure_checks=[checks[0], checks[0], checks[2]]))
    with pytest.raises(ValidationError, match="report_value is required"):
        DocumentAnalysisOut.model_validate(document(figure_checks=[{"metric": "revenue", "page_number": 5},
                                                                   *checks[1:]]))


def test_auditor_and_going_concern_pages():
    with pytest.raises(ValidationError, match="auditor_opinion: page_number is required"):
        DocumentAnalysisOut.model_validate(document(auditor_opinion={"opinion": "qualified"}))
    assert DocumentAnalysisOut.model_validate(document(auditor_opinion={"opinion": "not_found"}))
    with pytest.raises(ValidationError, match="required when doubt is 'yes'"):
        DocumentAnalysisOut.model_validate(document(going_concern={"doubt": "yes", "detail": "x"}))


def test_empty_section_rejected():
    with pytest.raises(ValidationError):
        DocumentAnalysisOut.model_validate(document(new_insights=[]))


def test_checklist_needs_every_item_once():
    rows = checklist()
    for wrong in (rows[:-1], rows[:-1] + [rows[0]]):
        with pytest.raises(ValidationError, match="exactly once"):
            DocumentAnalysisOut.model_validate(document(analyst_checklist=wrong))


@pytest.mark.parametrize("change, message", [
    ({"status": "found", "summary": "Ada"}, "page_number is required"),
    ({"status": "found", "page_number": 4}, "summary is required"),
    ({"status": "not_found", "page_number": 4}, "must be empty"),
])
def test_checklist_page_rules(change, message):
    rows = checklist()
    rows[1] = {"item": CHECKLIST_ITEMS[1], **change}
    with pytest.raises(ValidationError, match=message):
        DocumentAnalysisOut.model_validate(document(analyst_checklist=rows))


def pages_payload(page=2, **overrides):
    base = {"disclosed_risks": [{"page_number": page}], "narrative_vs_numbers": [], "new_insights": [],
            "analyst_checklist": [{"page_number": None}], "figure_checks": [{"page_number": 1}],
            "auditor_opinion": {"page_number": 3}, "going_concern": {"page_number": None}}
    return {**base, **overrides}


def test_remap_pages_to_original_numbers():
    payload = pages_payload()
    reviews.remap_pages(payload, [100, 110, 250])
    assert payload["disclosed_risks"][0]["page_number"] == 110
    assert payload["figure_checks"][0]["page_number"] == 100
    assert payload["auditor_opinion"]["page_number"] == 250
    assert payload["analyst_checklist"][0]["page_number"] is None


def test_remap_names_the_field_with_a_page_outside_the_file():
    with pytest.raises(reviews.Invalid) as error:
        reviews.remap_pages(pages_payload(page=9), [100, 110, 250])
    assert "disclosed_risks[0]" in str(error.value.detail) and "1-3" in str(error.value.detail)


@pytest.mark.parametrize("page_map", [[], [5, 5], [9, 3], [0, 1], [1, 401]])
def test_page_selection_rejects_a_broken_page_map(page_map):
    with pytest.raises(ValidationError):
        DocumentAnalysisOut.model_validate(document(page_selection=selection(page_map=page_map)))


def test_page_selection_takes_the_select_pages_response_as_it_is():
    out = DocumentAnalysisOut.model_validate(document(page_selection=selection(too_big=False, choices_ignored=False)))
    assert out.page_selection.page_map == [100, 110, 250]


def test_page_selection_remembers_whether_the_rules_or_the_model_found_the_statements():
    rules = DocumentAnalysisOut.model_validate(document(page_selection=selection()))      # as stored before the field
    model = DocumentAnalysisOut.model_validate(document(page_selection=selection(method="model_fallback")))
    titles = DocumentAnalysisOut.model_validate(document(page_selection=selection(method="title_search")))
    assert (rules.page_selection.method, titles.page_selection.method, model.page_selection.method) == \
           ("rules", "title_search", "model_fallback")
    with pytest.raises(ValidationError):
        DocumentAnalysisOut.model_validate(document(page_selection=selection(method="guess")))


# ---------------------------------------------------------------------------
# Relationship assessment rows and decisions
# ---------------------------------------------------------------------------
def rel(**overrides):
    base = {"ticker": " excl ", "period": "2026 q4", "payment_timeliness": "2", "delivery_quality": 3,
            "incident_count": "0", "previous_conditions_met": "N/A", "notes": " ", "assessor": "Tim"}
    return {**base, **overrides}


def test_relationship_row_normalised():
    row = RelationshipAssessmentRowIn.model_validate(rel())
    assert (row.ticker, row.period, row.payment_timeliness, row.previous_conditions_met, row.notes) == \
        ("EXCL", "2026Q4", 2, "n/a", None)


@pytest.mark.parametrize("field,value", [("period", "Q4 2026"), ("payment_timeliness", 6),
                                         ("delivery_quality", 0), ("incident_count", -1),
                                         ("previous_conditions_met", "maybe"), ("assessor", "")])
def test_relationship_row_rejected(field, value):
    with pytest.raises(ValidationError):
        RelationshipAssessmentRowIn.model_validate(rel(**{field: value}))


def test_decision_needs_a_target():
    with pytest.raises(ValidationError, match="review_id or a ticker"):
        DecisionIn.model_validate({"final_decision": "continue"})
    assert DecisionIn.model_validate({"ticker": "EXCL", "final_decision": "continue"}).final_decision == "CONTINUE"


def test_price_news_correlation_required_with_l2_only():
    with pytest.raises(ValidationError, match="price_news_correlation"):
        AssessmentOut.model_validate(assessment(price_news_correlation="  "))
    out = AssessmentOut.model_validate(assessment(modules=["L1"]))
    assert out.price_news_correlation is None
    with pytest.raises(ValidationError):
        WebResearchOut.model_validate(web(["https://news.example.com/a"] * 3, price_news_correlation="x"))
