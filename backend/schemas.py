"""Pydantic models: API inputs/outputs and the strict validation of every AI output (SPEC §5.6)."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Literal, Optional, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

import config

EvaluationPurpose = Literal["Strategic Partnership", "Minority Investment", "Joint Venture"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
ModuleCode = Literal["L1", "L2", "L3"]
ReviewType = Literal["candidate", "partner"]
TriggerReason = Literal["new_candidate", "change_detected", "weak_fundamentals", "quarterly", "analyst_manual"]
FinalDecision = Literal["PROCEED", "PROCEED_WITH_CONDITIONS", "DO_NOT_PROCEED",
                        "CONTINUE", "CONTINUE_WITH_CONDITIONS", "TERMINATE"]

CANDIDATE_RECOMMENDATIONS: tuple[str, ...] = ("PROCEED", "PROCEED_WITH_CONDITIONS", "DO_NOT_PROCEED")
PARTNER_RECOMMENDATIONS: tuple[str, ...] = ("CONTINUE", "CONTINUE_WITH_CONDITIONS", "TERMINATE")
RECOMMENDATIONS: dict[str, tuple[str, ...]] = {"candidate": CANDIDATE_RECOMMENDATIONS,
                                                "partner": PARTNER_RECOMMENDATIONS}

SUMMARY_MAX_CHARS = 1000
HEADLINE_MAX_CHARS = 200
_PURPOSES: tuple[str, ...] = ("Strategic Partnership", "Minority Investment", "Joint Venture")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class StrictModel(BaseModel):
    """AI outputs: unknown fields are rejected so the model learns the exact shape on retry."""

    model_config = ConfigDict(extra="forbid")


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def normalize_url(url: str) -> str:
    return str(url or "").strip().rstrip("/")


def parse_published(value: Any) -> Optional[Union[datetime, date]]:
    """'2026-11-02' -> date (time unknown); ISO timestamps -> datetime; empty -> None."""
    value = _blank_to_none(value)
    if value is None or isinstance(value, (datetime, date)):
        return value
    text = str(value).strip()
    if _DATE_ONLY.match(text):
        return date.fromisoformat(text)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"published_at '{value}' is not an ISO date (YYYY-MM-DD) or timestamp") from exc


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------
class ErrorResponse(BaseModel):
    detail: Any
    request_id: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    database: bool
    market: str
    openai_configured: bool
    embedding_model: str
    n8n_webhook_configured: bool
    webhook_secret_configured: bool


# ---------------------------------------------------------------------------
# Phase 1: watchlist, pipeline runs
# ---------------------------------------------------------------------------
RelationshipStatus = Literal["candidate", "active_partner"]
IntakeStatus = Literal["added", "updated", "invalid_ticker", "error"]


def normalize_purpose(value: Any) -> str:
    key = " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())
    for purpose in _PURPOSES:
        if purpose.lower() == key:
            return purpose
    return str(value)


def parse_idr_amount(value: Any) -> float:
    """Accept 50000000000, "50000000000", "Rp50.000.000.000", "Rp 50,000,000,000" (IDR has no decimals here)."""
    if isinstance(value, bool):
        raise ValueError("deal_value must be a number")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().lower().replace("rp", "").replace("idr", "").strip()
    text = text.replace(".", "").replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+", text):
        raise ValueError(f"Cannot parse deal_value '{value}'. Use a plain IDR amount such as 50000000000.")
    return float(text)


def parse_modules(value: Any) -> Optional[list[str]]:
    """'L1,L3' / ['L1','L3'] -> ['L1','L3']; empty -> None (no override)."""
    if value is None:
        return None
    items = value if isinstance(value, list) else str(value).split(",")
    modules = []
    for item in items:
        code = str(item).strip().upper()
        if not code:
            continue
        if code not in ("L1", "L2", "L3"):
            raise ValueError(f"Unknown analysis module '{item}'. Use L1, L2 and/or L3.")
        if code not in modules:
            modules.append(code)
    return sorted(modules) or None


class WatchlistRowIn(BaseModel):
    """One intake row (Google Sheet columns)."""

    ticker: str = Field(..., examples=["TLKM"])
    company_name: str = Field(..., min_length=1, max_length=200)
    relationship_status: RelationshipStatus
    evaluation_purpose: EvaluationPurpose
    deal_value: Optional[float] = Field(None, gt=0, description="IDR; optional (unknown for early candidates)")
    report_location: Optional[str] = None
    analysis_modules: Optional[list[ModuleCode]] = Field(None, description="Override, e.g. 'L1,L3'")
    sheet_row: Optional[int] = None

    @field_validator("ticker", mode="before")
    @classmethod
    def _ticker(cls, v: Any) -> str:
        return str(v or "").strip().upper()

    @field_validator("company_name", "report_location", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Optional[str]:
        text = str(v).strip() if v is not None else None
        return text or None

    @field_validator("relationship_status", mode="before")
    @classmethod
    def _status(cls, v: Any) -> str:
        return str(v or "").strip().lower().replace(" ", "_")

    @field_validator("evaluation_purpose", mode="before")
    @classmethod
    def _purpose(cls, v: Any) -> str:
        return normalize_purpose(v)

    @field_validator("deal_value", mode="before")
    @classmethod
    def _deal(cls, v: Any) -> Optional[float]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return parse_idr_amount(v)

    @field_validator("analysis_modules", mode="before")
    @classmethod
    def _modules(cls, v: Any) -> Optional[list[str]]:
        return parse_modules(v)


class WatchlistUpsertRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(..., min_length=1, description="Raw sheet rows; each is validated separately")


class WatchlistRowResult(BaseModel):
    index: int
    sheet_row: Optional[int] = None
    ticker: Optional[str] = None
    intake_status: IntakeStatus
    intake_message: str


class WatchlistUpsertResult(BaseModel):
    results: list[WatchlistRowResult]
    added: int
    updated: int
    invalid: int
    errors: int


class PipelineRunRequest(BaseModel):
    tickers: Optional[list[str]] = Field(None, description="Default: the whole active watchlist")
    force_refresh: bool = False
    trigger: Literal["schedule", "manual", "intake"] = "manual"


class PipelineRunStarted(BaseModel):
    run_id: str
    status: str


# ---------------------------------------------------------------------------
# Relationship assessment (D2.20-D2.22)
# ---------------------------------------------------------------------------
ConditionsMet = Literal["yes", "partial", "no", "n/a"]


class RelationshipAssessmentRowIn(BaseModel):
    """One row of the `relationship_assessment` sheet tab."""

    ticker: str
    period: str = Field(..., description="YYYYQn, e.g. 2026Q4")
    payment_timeliness: int = Field(..., ge=1, le=5)
    delivery_quality: int = Field(..., ge=1, le=5)
    incident_count: int = Field(..., ge=0)
    previous_conditions_met: ConditionsMet
    notes: Optional[str] = None
    assessor: str = Field(..., min_length=1, max_length=200)
    sheet_row: Optional[int] = None

    @field_validator("ticker", mode="before")
    @classmethod
    def _ticker(cls, v: Any) -> str:
        return str(v or "").strip().upper()

    @field_validator("period", mode="before")
    @classmethod
    def _period(cls, v: Any) -> str:
        text = str(v or "").strip().upper().replace(" ", "").replace("-", "")
        if not re.fullmatch(r"\d{4}Q[1-4]", text):
            raise ValueError(f"period '{v}' must look like 2026Q4")
        return text

    @field_validator("previous_conditions_met", mode="before")
    @classmethod
    def _conditions(cls, v: Any) -> str:
        text = str(v or "").strip().lower()
        return {"na": "n/a", "n.a.": "n/a", "-": "n/a"}.get(text, text)

    @field_validator("notes", "assessor", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Optional[str]:
        text = str(v).strip() if v is not None else None
        return text or None


class RelationshipAssessmentRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(..., min_length=1, description="Raw sheet rows; each is validated separately")


class RelationshipRowResult(BaseModel):
    index: int
    sheet_row: Optional[int] = None
    ticker: Optional[str] = None
    intake_status: Literal["added", "error"]
    intake_message: str
    assessment_id: Optional[int] = None
    event_severity: Optional[RiskLevel] = None


class RelationshipAssessmentResult(BaseModel):
    results: list[RelationshipRowResult]
    added: int
    errors: int
    events_opened: int


# ---------------------------------------------------------------------------
# Reviews: batch creation, status, failures (D2.1-D2.3, D2.9, D2.10)
# ---------------------------------------------------------------------------
class LlmUsageIn(StrictModel):
    step: str = Field(..., min_length=1, description="e.g. web_research, document_analysis, synthesis")
    provider: Literal["openai", "gemini"]
    model: Optional[str] = None
    input_tokens: int = Field(..., ge=0)
    output_tokens: int = Field(0, ge=0)


class ReviewItemIn(BaseModel):
    ticker: str
    modules: list[ModuleCode] = Field(..., min_length=1)

    @field_validator("ticker", mode="before")
    @classmethod
    def _ticker(cls, v: Any) -> str:
        return str(v or "").strip().upper()

    @field_validator("modules", mode="before")
    @classmethod
    def _modules(cls, v: Any) -> list[str]:
        return parse_modules(v) or []


class ReviewCreateIn(BaseModel):
    items: list[ReviewItemIn] = Field(..., min_length=1)


class BatchStatusIn(BaseModel):
    status: Literal["collecting_evidence", "running", "failed"]
    n8n_execution_id: Optional[str] = None
    error_message: Optional[str] = Field(None, max_length=4000)


class ExecutionFailedIn(BaseModel):
    error_message: Optional[str] = Field(None, max_length=4000)


class FailureIn(BaseModel):
    error_message: str = Field(..., min_length=1, max_length=4000)
    step: Optional[str] = Field(None, description="e.g. web_research, document_analysis, synthesis")
    attempts: Optional[int] = Field(None, ge=0)
    llm_usage: Optional[list[LlmUsageIn]] = None


# ---------------------------------------------------------------------------
# L2 web research output (SPEC §5.2, §5.3, D2.15)
# ---------------------------------------------------------------------------
class ArticleIn(StrictModel):
    url: str
    title: str = Field(..., min_length=1)
    source: Optional[str] = None
    published_at: Optional[Union[datetime, date]] = None
    content: Optional[str] = None
    relevance: float = Field(..., ge=0, le=1)
    relevance_reason: Optional[str] = None
    query: Optional[str] = None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = str(v).strip()
        if not re.match(r"^https?://\S+$", v):
            raise ValueError(f"url '{v}' must be an http(s) URL")
        return v

    @field_validator("published_at", mode="before")
    @classmethod
    def _published(cls, v: Any) -> Any:
        return parse_published(v)

    @field_validator("source", "content", "relevance_reason", "query", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        return _blank_to_none(v)


class L2Insight(StrictModel):
    finding: str = Field(..., min_length=1)
    why_it_matters: str = Field(..., min_length=1, description="Why it matters for the relationship")
    source_url: str = Field(..., min_length=1)
    published_at: Optional[date] = None

    @field_validator("published_at", mode="before")
    @classmethod
    def _published(cls, v: Any) -> Any:
        parsed = parse_published(v)
        return parsed.date() if isinstance(parsed, datetime) else parsed


class WebResearchOut(StrictModel):
    articles: list[ArticleIn] = Field(..., min_length=1)
    insights: list[L2Insight]
    main_themes: list[str] = Field(..., min_length=1)
    overall_tone: str = Field(..., min_length=1, max_length=300, description="One line")
    llm_usage: Optional[list[LlmUsageIn]] = None

    @model_validator(mode="after")
    def _check(self) -> "WebResearchOut":
        errors: list[str] = []
        seen: dict[str, ArticleIn] = {}
        for article in self.articles:
            seen.setdefault(normalize_url(article.url), article)
        self.articles = list(seen.values())
        if not config.L2_MIN_INSIGHTS <= len(self.insights) <= config.L2_MAX_INSIGHTS:
            errors.append(f"insights must contain {config.L2_MIN_INSIGHTS}-{config.L2_MAX_INSIGHTS} items, got {len(self.insights)}")
        for i, insight in enumerate(self.insights):
            article = seen.get(normalize_url(insight.source_url))
            if article is None:
                errors.append(f"insights[{i}].source_url '{insight.source_url}' is not in the articles list")
            elif article.relevance < config.L2_MIN_RELEVANCE:
                errors.append(f"insights[{i}].source_url '{insight.source_url}' has relevance {article.relevance} "
                              f"(below {config.L2_MIN_RELEVANCE}); articles below the threshold cannot support insights")
        if errors:
            raise ValueError("; ".join(errors))
        return self


# ---------------------------------------------------------------------------
# L3 document analysis output (SPEC §5.2, §5.4)
# ---------------------------------------------------------------------------
def _page_rule(not_found: bool, page_number: Optional[int], what: str) -> None:
    if not_found and page_number is not None:
        raise ValueError(f"{what}: page_number must be empty when not_found is true")
    if not not_found and page_number is None:
        raise ValueError(f"{what}: page_number is required (or set not_found to true)")


class L3Finding(StrictModel):
    finding: str = Field(..., min_length=1)
    why_it_matters: Optional[str] = None
    page_number: Optional[int] = Field(None, ge=1)
    section: Optional[str] = None
    not_found: bool = False

    @model_validator(mode="after")
    def _pages(self) -> "L3Finding":
        _page_rule(self.not_found, self.page_number, "finding")
        return self


class FigureCheckIn(StrictModel):
    metric: Literal["revenue", "net_income", "total_assets"]
    report_value: Optional[float] = Field(None, description="Full IDR amount as stated in the report")
    page_number: Optional[int] = Field(None, ge=1)
    not_found: bool = False

    @model_validator(mode="after")
    def _pages(self) -> "FigureCheckIn":
        _page_rule(self.not_found, self.page_number, f"figure_checks[{self.metric}]")
        if not self.not_found and self.report_value is None:
            raise ValueError(f"figure_checks[{self.metric}]: report_value is required (or set not_found to true)")
        return self


class AuditorOpinionIn(StrictModel):
    opinion: Literal["unqualified", "unqualified_with_emphasis", "qualified", "adverse", "disclaimer", "not_found"]
    auditor: Optional[str] = None
    page_number: Optional[int] = Field(None, ge=1)

    @model_validator(mode="after")
    def _pages(self) -> "AuditorOpinionIn":
        _page_rule(self.opinion == "not_found", self.page_number, "auditor_opinion")
        return self


class GoingConcernIn(StrictModel):
    doubt: Literal["yes", "no", "not_found"]
    detail: Optional[str] = None
    page_number: Optional[int] = Field(None, ge=1)

    @model_validator(mode="after")
    def _pages(self) -> "GoingConcernIn":
        if self.doubt == "yes" and self.page_number is None:
            raise ValueError("going_concern: page_number is required when doubt is 'yes'")
        if self.doubt == "not_found" and self.page_number is not None:
            raise ValueError("going_concern: page_number must be empty when doubt is 'not_found'")
        return self


class DocumentReuseIn(StrictModel):
    """C2 asks whether this PDF was analysed before (D4.22)."""
    report_file_md5: str = Field(..., min_length=1, max_length=64)
    report_file_name: Optional[str] = None


class DocumentApprovalRequestIn(StrictModel):
    """C2 asks to send a file whole that the page selection cannot handle."""
    file_md5: str = Field(..., min_length=1, max_length=64)
    file_name: str = Field(..., min_length=1)
    page_count: int = Field(..., ge=1)
    size_bytes: int = Field(..., ge=1)
    reason: Literal["no_statements", "no_notes", "notes_truncated"]


class DocumentApprovalIn(StrictModel):
    """The analyst's answer on the report page."""
    approve: bool


class ChapterChoice(StrictModel):
    """A chapter of the annual report chosen by the model from the table of contents (printed page numbers)."""
    key: Literal["risk_management", "mda", "statements"]
    printed_start: int = Field(..., ge=1)
    printed_end: int = Field(..., ge=1)

    @model_validator(mode="after")
    def _order(self) -> "ChapterChoice":
        if self.printed_end < self.printed_start:
            raise ValueError(f"chapter {self.key}: printed_end is before printed_start")
        return self


class SelectionChoices(StrictModel):
    """What the page-selection model picked; Python turns it into PDF pages and verifies them."""
    chapters: list[ChapterChoice] = Field(default_factory=list)
    notes: list[int] = Field(default_factory=list, description="Numbers of the notes to the financial statements")


# The questions every L3 analysis answers, in the order the report shows them.
CHECKLIST_ITEMS = ("operating_cash_flow", "debt_due_12m", "covenant_breach", "contingencies_litigation",
                   "related_party", "concentration", "subsequent_events")


class ChecklistItemIn(StrictModel):
    item: Literal[CHECKLIST_ITEMS]
    status: Literal["found", "not_found"]
    summary: Optional[str] = None
    page_number: Optional[int] = Field(None, ge=1)
    section: Optional[str] = None

    @model_validator(mode="after")
    def _pages(self) -> "ChecklistItemIn":
        _page_rule(self.status == "not_found", self.page_number, f"analyst_checklist[{self.item}]")
        if self.status == "found" and not (self.summary or "").strip():
            raise ValueError(f"analyst_checklist[{self.item}]: summary is required when status is 'found'")
        return self


class SectionCutIn(BaseModel):
    section: str
    included: int = Field(..., ge=0)
    pages: int = Field(..., ge=1)


class PageSelectionIn(BaseModel):
    """How the attached file was cut from the report: written by POST /documents/select-pages, not by a model, so
    n8n may pass that response on as it is (other fields are ignored)."""
    page_map: list[int] = Field(..., min_length=1, description="Original page of each page of the attached file")
    total_pages: int = Field(..., ge=1)
    sections_found: list[str] = Field(default_factory=list)
    sections_missing: list[str] = Field(default_factory=list)
    sections_cut: list[SectionCutIn] = Field(default_factory=list)
    trimmed: bool
    method: Literal["rules", "title_search", "model_fallback"] = Field(
        "rules", description="title_search: the statement titles were searched in the page tops; model_fallback: "
                             "neither could find the statements, the model pointed to them")

    @model_validator(mode="after")
    def _map(self) -> "PageSelectionIn":
        pages = self.page_map
        if pages[0] < 1 or pages[-1] > self.total_pages or any(a >= b for a, b in zip(pages, pages[1:])):
            raise ValueError("page_map must hold increasing page numbers between 1 and total_pages")
        return self


class DocumentAnalysisOut(StrictModel):
    fiscal_year: int = Field(..., ge=2000, le=2100)
    disclosed_risks: list[L3Finding] = Field(..., min_length=1, description="(a)")
    narrative_vs_numbers: list[L3Finding] = Field(..., min_length=1, description="(b)")
    new_insights: list[L3Finding] = Field(..., min_length=1, description="(c)")
    figure_checks: list[FigureCheckIn] = Field(..., min_length=3, max_length=3)
    auditor_opinion: AuditorOpinionIn
    going_concern: GoingConcernIn
    analyst_checklist: list[ChecklistItemIn]
    page_selection: Optional[PageSelectionIn] = Field(None, description="Added by n8n when pages were selected")
    notebook_url: Optional[str] = None
    report_file_name: Optional[str] = None
    report_file_md5: Optional[str] = Field(None, description="Drive md5Checksum of the analysed PDF (D4.22)")
    llm_usage: Optional[list[LlmUsageIn]] = None

    @field_validator("notebook_url", "report_file_name", "report_file_md5", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        return _blank_to_none(v)

    @model_validator(mode="after")
    def _metrics(self) -> "DocumentAnalysisOut":
        metrics = sorted(f.metric for f in self.figure_checks)
        if metrics != ["net_income", "revenue", "total_assets"]:
            raise ValueError("figure_checks must contain revenue, net_income and total_assets exactly once")
        if sorted(row.item for row in self.analyst_checklist) != sorted(CHECKLIST_ITEMS):
            raise ValueError(f"analyst_checklist must contain each of {', '.join(CHECKLIST_ITEMS)} exactly once")
        return self


# ---------------------------------------------------------------------------
# Final assessment (SPEC §5.6)
# ---------------------------------------------------------------------------
class AssessmentOut(StrictModel):
    ticker: str
    review_type: ReviewType
    modules: list[ModuleCode] = Field(..., min_length=1)
    trigger_reason: TriggerReason
    risk_level: RiskLevel
    headline: str = Field(..., min_length=1, max_length=HEADLINE_MAX_CHARS)
    risk_summary_reason: str = Field(..., min_length=1, max_length=SUMMARY_MAX_CHARS - 1)
    key_changes: list[str] = Field(default_factory=list)
    quant_analysis: Optional[str] = None
    relationship_assessment: Optional[str] = Field(
        None, description="Partner reviews: section on the internal relationship assessment (D2.23)")
    price_news_correlation: Optional[str] = Field(
        None, description="L2: price-news correlation written from the event study (D3.9)")
    recommendation: str
    recommended_conditions: list[str] = Field(default_factory=list)
    llm_usage: Optional[list[LlmUsageIn]] = None

    @field_validator("ticker", mode="before")
    @classmethod
    def _ticker(cls, v: Any) -> str:
        return str(v or "").strip().upper()

    @field_validator("modules", mode="before")
    @classmethod
    def _modules(cls, v: Any) -> list[str]:
        return parse_modules(v) or []

    @field_validator("quant_analysis", "relationship_assessment", "price_news_correlation", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        return _blank_to_none(v)

    @model_validator(mode="after")
    def _check(self) -> "AssessmentOut":
        allowed = RECOMMENDATIONS[self.review_type]
        if self.recommendation not in allowed:
            raise ValueError(f"recommendation for a {self.review_type} review must be one of {', '.join(allowed)}; "
                             f"got '{self.recommendation}'")
        conditions = [c.strip() for c in self.recommended_conditions if c and c.strip()]
        if self.recommendation.endswith("_WITH_CONDITIONS"):
            if not conditions:
                raise ValueError(f"recommended_conditions must contain at least one item when recommendation "
                                 f"is {self.recommendation}")
            self.recommended_conditions = conditions
        else:
            self.recommended_conditions = []
        if "L1" in self.modules and not self.quant_analysis:
            raise ValueError("quant_analysis is required when L1 is selected")
        if "L2" in self.modules:
            if not self.price_news_correlation:
                raise ValueError("price_news_correlation is required when L2 is selected (use the event study from "
                                 "get_module_results)")
        else:
            self.price_news_correlation = None
        if self.review_type == "partner" and not self.relationship_assessment:
            raise ValueError("relationship_assessment is required for partner reviews "
                             "(state that no internal assessment is available when there is none)")
        self.key_changes = [k.strip() for k in self.key_changes if k and k.strip()]
        return self


# ---------------------------------------------------------------------------
# Decisions (D2.4, D2.11, D2.12)
# ---------------------------------------------------------------------------
class DecisionIn(BaseModel):
    review_id: Optional[UUID] = None
    ticker: Optional[str] = None
    final_decision: FinalDecision
    decision_notes: Optional[str] = Field(None, max_length=4000)

    @field_validator("ticker", "decision_notes", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        return _blank_to_none(v)

    @field_validator("final_decision", mode="before")
    @classmethod
    def _upper(cls, v: Any) -> str:
        return str(v or "").strip().upper()

    @model_validator(mode="after")
    def _target(self) -> "DecisionIn":
        if self.review_id is None and not self.ticker:
            raise ValueError("each decision needs a review_id or a ticker")
        return self


class DashboardDecisionsIn(BaseModel):
    """D4.19: decisions saved from the dashboard decision page; `decided_by` is DIGEST_RECIPIENT."""
    decisions: list[DecisionIn] = Field(..., min_length=1)


class DecisionsIn(BaseModel):
    decided_by: Optional[str] = Field(None, max_length=320)
    decisions: list[DecisionIn] = Field(..., min_length=1)

    @field_validator("decided_by", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        return _blank_to_none(v)


# ---------------------------------------------------------------------------
# Company comparison (implementation/comparison_design.md)
# ---------------------------------------------------------------------------
class ComparisonIn(BaseModel):
    tickers: list[str] = Field(..., min_length=2, max_length=4)
    business_need: str = Field(..., description="One sentence: what the analyst needs these companies for")

    @field_validator("business_need")
    @classmethod
    def _need(cls, value: str) -> str:
        value = value.strip()
        if not 10 <= len(value) <= 300:
            raise ValueError("business_need must be 10 to 300 characters")
        return value


class Claim(StrictModel):
    text: str = Field(..., min_length=1, max_length=600)
    fact_ids: list[str] = Field(..., min_length=1, description="Ids from the fact sheet that support the text")


class CompanyNarrative(StrictModel):
    ticker: str
    strengths: list[Claim]
    weaknesses: list[Claim] = Field(..., min_length=1, description="Cites every critical fact of the company")
    tradeoff: Claim
    need_fit: list[Claim] = Field(..., min_length=1)


class ComparisonNarrativeOut(StrictModel):
    companies: list[CompanyNarrative]
    key_differences: list[Claim] = Field(..., min_length=1)
    llm_usage: Optional[list[LlmUsageIn]] = None
