"""Response models for the endpoints the dashboard reads (D4.9), plus the POST /reviews result.

They document the existing JSON in the OpenAPI schema so the dashboard can generate its TypeScript types; they do
not change it. Conventions that keep the JSON identical to the untyped responses:
- SQL `numeric` columns are `Decimal` (serialized as strings, as before); jsonb numbers are `float`.
- SQL date/timestamp columns are `date`/`datetime`; dates inside jsonb stay `str` (stored ISO text is returned as is).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from schemas import EvaluationPurpose, FinalDecision, ModuleCode, ReviewType, RiskLevel, TriggerReason

Band = Literal["healthy", "needs_attention", "weak"]
AltmanZone = Literal["safe", "grey", "distress"]
WatchlistStatus = Literal["candidate", "active_partner", "terminated"]
BatchStatus = Literal["queued", "collecting_evidence", "running", "awaiting_decision", "decided", "failed", "cancelled"]
ItemStatus = Literal["pending", "running", "completed", "failed", "cancelled"]
EventStatus = Literal["open", "in_review", "closed"]


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------
class Flag(BaseModel):
    code: str
    message: str
    severity: RiskLevel


class WatchlistEntry(BaseModel):
    ticker: str
    company_name: str
    relationship_status: WatchlistStatus
    evaluation_purpose: EvaluationPurpose
    deal_value: Optional[Decimal] = None
    report_location: Optional[str] = None
    analysis_modules_override: Optional[list[ModuleCode]] = None
    added_via: Literal["spreadsheet", "api"]
    sheet_row: Optional[int] = None
    added_at: datetime
    updated_at: datetime
    terminated_at: Optional[datetime] = None
    last_reviewed_at: Optional[datetime] = None
    next_quarterly_review_at: Optional[datetime] = None


class RelationshipAssessment(BaseModel):
    id: int
    ticker: str
    period: str
    payment_timeliness: int
    delivery_quality: int
    incident_count: int
    previous_conditions_met: Literal["yes", "partial", "no", "n/a"]
    notes: Optional[str] = None
    assessor: str
    source_sheet_row: Optional[int] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# GET /watchlist
# ---------------------------------------------------------------------------
class WatchlistRow(WatchlistEntry):
    score_as_of: Optional[date] = None
    total_score: Optional[Decimal] = None
    band: Optional[Band] = None
    score_reliable: Optional[bool] = None
    data_coverage: Optional[Decimal] = None
    financial_period_end: Optional[date] = None
    risk_signal: Optional[RiskLevel] = None
    financial_flags: Optional[list[Flag]] = None
    altman_z: Optional[Decimal] = None
    altman_zone: Optional[AltmanZone] = None
    market_as_of: Optional[date] = None
    close: Optional[Decimal] = None
    market_flags: Optional[list[Flag]] = None
    beta_1y: Optional[Decimal] = None
    relative_volatility: Optional[Decimal] = None
    relative_drawdown_90d: Optional[Decimal] = None
    open_event_count: int
    suggested_modules: Optional[list[ModuleCode]] = None
    suggestion_reason: Optional[str] = None
    last_decision: Optional[FinalDecision] = None
    last_decision_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# GET /companies/{ticker}
# ---------------------------------------------------------------------------
class CompanyProfile(BaseModel):
    ticker: str
    long_name: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    country: Optional[str] = None
    currency: Optional[str] = None
    financial_currency: Optional[str] = None
    market_cap: Optional[Decimal] = None
    employees: Optional[int] = None
    exchange: Optional[str] = None
    exchange_timezone: Optional[str] = None
    source_fetch_id: Optional[int] = None
    updated_at: Optional[datetime] = None


class FinancialRatios(BaseModel):
    frequency: Literal["annual", "quarterly"]
    period_end: date
    current_ratio: Optional[Decimal] = None
    debt_to_equity: Optional[Decimal] = None
    operating_margin: Optional[Decimal] = None
    free_cash_flow: Optional[Decimal] = None
    fcf_margin: Optional[Decimal] = None
    roe: Optional[Decimal] = None
    revenue_growth: Optional[Decimal] = None
    inputs: Optional[dict[str, Any]] = None
    flags: list[Flag]
    risk_signal: RiskLevel
    calc_version: str
    computed_at: datetime


class CompanyRatios(BaseModel):
    annual: list[FinancialRatios]
    quarterly: list[FinancialRatios]


class MarketSignals(BaseModel):
    ticker: str
    as_of_date: date
    close: Optional[Decimal] = None
    return_1m: Optional[Decimal] = None
    return_3m: Optional[Decimal] = None
    return_1y: Optional[Decimal] = None
    benchmark_return_1m: Optional[Decimal] = None
    benchmark_return_3m: Optional[Decimal] = None
    benchmark_return_1y: Optional[Decimal] = None
    max_drawdown_90d: Optional[Decimal] = None
    volatility_30d: Optional[Decimal] = None
    volatility_30d_median_1y: Optional[Decimal] = None
    market_cap: Optional[Decimal] = None
    flags: list[Flag]
    calc_version: str
    computed_at: datetime
    beta_1y: Optional[Decimal] = None
    benchmark_volatility_30d: Optional[Decimal] = None
    benchmark_max_drawdown_90d: Optional[Decimal] = None
    relative_volatility: Optional[Decimal] = None
    relative_drawdown_90d: Optional[Decimal] = None


class PricePoint(BaseModel):
    trade_date: date
    close: Optional[Decimal] = None
    adj_close: Optional[Decimal] = None
    benchmark_close: Optional[Decimal] = None
    benchmark_adj_close: Optional[Decimal] = None


class QuantScore(BaseModel):
    as_of_date: date
    profile: Literal["partner", "investment"]
    price_score: Optional[Decimal] = None
    risk_score: Optional[Decimal] = None
    profitability_score: Optional[Decimal] = None
    leverage_score: Optional[Decimal] = None
    cash_flow_score: Optional[Decimal] = None
    total_score: Optional[Decimal] = None
    band: Optional[Band] = None
    data_coverage: Optional[Decimal] = None
    reliable: bool
    inputs: Optional[dict[str, Any]] = None
    calc_version: str


class ChangeEvent(BaseModel):
    id: int
    run_id: Optional[UUID] = None
    detected_at: datetime
    event_type: str
    severity: RiskLevel
    previous: Optional[dict[str, Any]] = None
    current: Optional[dict[str, Any]] = None
    status: EventStatus
    review_id: Optional[UUID] = None


class DataQualityIssue(BaseModel):
    id: int
    source: str
    source_fetch_id: Optional[int] = None
    check_name: str
    severity: Literal["info", "warning", "error"]
    detail: Optional[str] = None
    created_at: datetime


class Suggestion(BaseModel):
    suggested_modules: Optional[list[ModuleCode]] = None
    trigger_reason: Optional[str] = None
    events: Optional[list[str]] = None


class CompanyReview(BaseModel):
    review_id: UUID
    batch_id: UUID
    created_at: datetime
    review_type: ReviewType
    modules: list[ModuleCode]
    trigger_reason: TriggerReason
    status: ItemStatus
    ai_risk_level: Optional[RiskLevel] = None
    ai_recommendation: Optional[str] = None
    final_decision: Optional[FinalDecision] = None
    decided_at: Optional[datetime] = None


class CompanyDetail(BaseModel):
    ticker: str
    watchlist: WatchlistEntry
    profile: Optional[CompanyProfile] = None
    ratios: CompanyRatios
    market_signals: Optional[MarketSignals] = None
    benchmark: str
    price_history: list[PricePoint]
    scores: list[QuantScore]
    latest_score: Optional[QuantScore] = None
    events: list[ChangeEvent]
    data_quality_issues: list[DataQualityIssue]
    suggestion: Optional[Suggestion] = None
    relationship_assessments: list[RelationshipAssessment]
    reviews: list[CompanyReview]


# ---------------------------------------------------------------------------
# GET /reviews and GET /reviews/{batch_id}
# ---------------------------------------------------------------------------
class BatchBase(BaseModel):
    batch_id: UUID
    created_at: datetime
    status: BatchStatus
    ticker_count: int
    email_sent_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    n8n_execution_id: Optional[str] = None
    error_message: Optional[str] = None
    processing_started_at: Optional[datetime] = None


class BatchSummary(BatchBase):
    completed: int
    failed: int
    decided: int
    tickers: list[str]


class CreatedItem(BaseModel):
    review_id: UUID
    ticker: str
    review_type: ReviewType
    modules: list[ModuleCode]
    suggested_modules: Optional[list[ModuleCode]] = None
    trigger_reason: TriggerReason
    status: ItemStatus


class BatchCreated(BaseModel):
    """POST /reviews: the new batch; `dispatched` is false (with a warning) when n8n was not reachable (D2.2)."""
    batch_id: UUID
    status: BatchStatus
    items: list[CreatedItem]
    dispatched: bool
    warning: Optional[str] = None


class BatchItem(BaseModel):
    review_id: UUID
    ticker: str
    company_name: str
    evaluation_purpose: EvaluationPurpose
    deal_value: Optional[Decimal] = None
    report_location: Optional[str] = None
    review_type: ReviewType
    modules: list[ModuleCode]
    suggested_modules: Optional[list[ModuleCode]] = None
    trigger_reason: TriggerReason
    status: ItemStatus
    ai_risk_level: Optional[RiskLevel] = None
    ai_recommendation: Optional[str] = None
    final_decision: Optional[FinalDecision] = None
    decision_notes: Optional[str] = None
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    error_message: Optional[str] = None
    notebook_url: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    report_url: str
    document_approval_status: Optional[Literal["pending", "running", "done", "failed", "declined", "closed"]] = None


class BatchDetail(BatchBase):
    items: list[BatchItem]
    digest_recipient: Optional[str] = None
    digest: Optional[dict[str, Any]] = None
    digest_html: Optional[str] = None
    email_kind: Optional[Literal["decision_digest", "document_alert"]] = None


# ---------------------------------------------------------------------------
# GET /reviews/items/{review_id}: stored module outputs (jsonb)
# ---------------------------------------------------------------------------
class ReportGold(BaseModel):
    """`gold_numbers()` of the snapshot the synthesis used."""
    band: Optional[Band] = None
    flags: list[Flag] = []
    events: list[dict[str, Any]] = []
    risk_signal: Optional[RiskLevel] = None
    score_as_of: Optional[str] = None
    snapshot_at: Optional[str] = None
    total_score: Optional[float] = None
    aspect_scores: Optional[dict[str, Optional[float]]] = None
    data_coverage: Optional[float] = None
    score_reliable: Optional[bool] = None
    market_signals: Optional[dict[str, Any]] = None
    latest_annual_ratios: Optional[dict[str, Any]] = None


class AssessmentReport(BaseModel):
    ticker: str
    review_type: ReviewType
    modules: list[ModuleCode]
    trigger_reason: TriggerReason
    risk_level: RiskLevel
    headline: str
    risk_summary_reason: str
    key_changes: list[str] = []
    quant_analysis: Optional[str] = None
    relationship_assessment: Optional[str] = None
    price_news_correlation: Optional[str] = None
    recommendation: str
    recommended_conditions: list[str] = []
    gold: Optional[ReportGold] = None
    diligence_gaps: list[str] = []


class StoredArticle(BaseModel):
    url: str
    title: str
    source: Optional[str] = None
    published_at: Optional[str] = None
    content: Optional[str] = None
    relevance: float
    relevance_reason: Optional[str] = None
    query: Optional[str] = None


class StoredWebInsight(BaseModel):
    finding: str
    why_it_matters: str
    source_url: str
    published_at: Optional[str] = None


class WebResearchReport(BaseModel):
    articles: list[StoredArticle]
    insights: list[StoredWebInsight]
    main_themes: list[str]
    overall_tone: str


class DocumentFinding(BaseModel):
    finding: str
    why_it_matters: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None
    not_found: bool = False


class FigureCheck(BaseModel):
    metric: Literal["revenue", "net_income", "total_assets"]
    report_value: Optional[float] = None
    page_number: Optional[int] = None
    not_found: bool = False
    yfinance_value: Optional[float] = None
    matches: Optional[bool] = None
    difference_pct: Optional[float] = None


class AuditorOpinion(BaseModel):
    opinion: Literal["unqualified", "unqualified_with_emphasis", "qualified", "adverse", "disclaimer", "not_found"]
    auditor: Optional[str] = None
    page_number: Optional[int] = None


class GoingConcern(BaseModel):
    doubt: Literal["yes", "no", "not_found"]
    detail: Optional[str] = None
    page_number: Optional[int] = None


class ChecklistEntry(BaseModel):
    item: str
    status: Literal["found", "not_found"]
    summary: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None


class SectionCut(BaseModel):
    section: str
    included: int
    pages: int


class PageSelectionReport(BaseModel):
    page_map: list[int]
    total_pages: int
    sections_found: list[str]
    sections_missing: list[str]
    sections_cut: list[SectionCut] = []
    trimmed: bool
    method: Literal["rules", "title_search", "model_fallback"] = "rules"   # reports stored before it were found by rules


class DocumentAnalysisReport(BaseModel):
    fiscal_year: int
    disclosed_risks: list[DocumentFinding]
    narrative_vs_numbers: list[DocumentFinding]
    new_insights: list[DocumentFinding]
    figure_checks: list[FigureCheck]
    auditor_opinion: AuditorOpinion
    going_concern: GoingConcern
    analyst_checklist: list[ChecklistEntry] = []           # empty in reports stored before the checklist
    page_selection: Optional[PageSelectionReport] = None


class LlmUsageCall(BaseModel):
    step: str
    provider: str
    model: Optional[str] = None
    input_tokens: int
    output_tokens: int
    cost_usd: Optional[float] = None


class LlmUsage(BaseModel):
    calls: list[LlmUsageCall]
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: Optional[float] = None
    cost_complete: bool


class ReviewArticle(BaseModel):
    """An article the review used, with its event-study returns."""
    article_id: int
    url: str
    title: str
    source: Optional[str] = None
    published_at: Optional[datetime] = None
    relevance: Optional[Decimal] = None
    base_date: Optional[date] = None
    return_t1: Optional[Decimal] = None
    return_t5: Optional[Decimal] = None
    abnormal_return_t1: Optional[Decimal] = None
    abnormal_return_t5: Optional[Decimal] = None
    beta_used: Optional[Decimal] = None


class StoredInsight(BaseModel):
    insight_id: int
    module: Literal["L2", "L3"]
    finding: str
    why_it_matters: Optional[str] = None
    source_url: Optional[str] = None
    article_id: Optional[int] = None
    page_number: Optional[int] = None
    published_at: Optional[datetime] = None
    created_at: datetime


class ItemEvent(BaseModel):
    id: int
    detected_at: datetime
    event_type: str
    severity: RiskLevel
    status: EventStatus


class RelationshipContext(BaseModel):
    ticker: str
    latest: RelationshipAssessment
    previous: Optional[RelationshipAssessment] = None
    concern_severity: Optional[RiskLevel] = None
    concern_reasons: list[str] = []


class DocumentApproval(BaseModel):
    """A file the page selection cannot handle, waiting for or answered by the analyst."""
    file_name: str
    page_count: int
    size_bytes: int
    reason: Literal["no_statements", "no_notes", "notes_truncated"]
    status: Literal["pending", "running", "done", "failed", "declined", "closed"]
    requested_at: datetime
    approved_at: Optional[datetime] = None
    previous_risk_level: Optional[RiskLevel] = None
    previous_recommendation: Optional[str] = None
    estimated_tokens: int
    quota_left: int = Field(..., description="Approved whole files left this calendar month (UTC+7)")
    can_approve: bool
    can_decline: bool


class ReviewItemReport(BaseModel):
    review_id: UUID
    batch_id: UUID
    ticker: str
    review_type: ReviewType
    modules: list[ModuleCode]
    suggested_modules: Optional[list[ModuleCode]] = None
    trigger_reason: TriggerReason
    status: ItemStatus
    report: Optional[AssessmentReport] = None
    web_research: Optional[WebResearchReport] = None
    document_analysis: Optional[DocumentAnalysisReport] = None
    notebook_url: Optional[str] = None
    report_file_name: Optional[str] = None
    ai_risk_level: Optional[RiskLevel] = None
    ai_recommendation: Optional[str] = None
    final_decision: Optional[FinalDecision] = None
    decision_notes: Optional[str] = None
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    gold_snapshot: Optional[dict[str, Any]] = None
    document_analysis_error: Optional[str] = None
    document_analysis_reused_from: Optional[UUID] = None
    gold: Optional[ReportGold] = Field(
        None, description="L1 numbers from the stored gold snapshot, shown even when the synthesis did not run (D4.21).")
    llm_usage: Optional[LlmUsage] = None
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    company_name: str
    evaluation_purpose: EvaluationPurpose
    deal_value: Optional[Decimal] = None
    report_location: Optional[str] = None
    relationship_status: WatchlistStatus
    report_url: str
    articles: list[ReviewArticle]
    insights: list[StoredInsight]
    events: list[ItemEvent]
    relationship_assessment: Optional[RelationshipContext] = None
    document_approval: Optional[DocumentApproval] = None


# ---------------------------------------------------------------------------
# Company comparison (implementation/comparison_design.md)
# ---------------------------------------------------------------------------
class ComparisonCandidate(BaseModel):
    """A company with a completed review; the latest one is what a comparison uses."""
    ticker: str
    company_name: str
    sector: Optional[str] = None
    review_id: UUID
    reviewed_at: Optional[datetime] = None
    modules: list[ModuleCode]
    risk_level: Optional[RiskLevel] = None


class ComparisonCreated(BaseModel):
    comparison_id: UUID
    dispatched: bool
    warning: Optional[str] = None


class ComparedCompany(BaseModel):
    ticker: str
    company_name: Optional[str] = None
    sector: Optional[str] = None
    review_id: UUID
    modules: list[ModuleCode]
    reviewed_at: Optional[str] = None


class ComparisonFact(BaseModel):
    id: str
    ticker: str
    key: str
    label: str
    value: str
    critical: bool


class AspectMark(BaseModel):
    stronger: list[str]
    weaker: list[str]


class ComparisonSheet(BaseModel):
    companies: list[ComparedCompany]
    facts: list[ComparisonFact]
    marks: dict[str, AspectMark]
    warnings: list[str]


class NarrativeClaim(BaseModel):
    text: str
    fact_ids: list[str]


class NarrativeCompany(BaseModel):
    ticker: str
    strengths: list[NarrativeClaim]
    weaknesses: list[NarrativeClaim]
    tradeoff: NarrativeClaim
    need_fit: list[NarrativeClaim]


class ComparisonNarrative(BaseModel):
    companies: list[NarrativeCompany]
    key_differences: list[NarrativeClaim]


class ComparisonDetail(BaseModel):
    comparison_id: UUID
    created_at: datetime
    business_need: str
    tickers: list[str]
    facts: ComparisonSheet
    narrative: Optional[ComparisonNarrative] = None
    status: Literal["queued", "completed", "failed"]
    error_message: Optional[str] = None
    llm_usage: Optional[dict[str, Any]] = None

