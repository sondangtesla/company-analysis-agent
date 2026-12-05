"""Pydantic models: API inputs/outputs and the strict structured output of the agent."""
from __future__ import annotations

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

EvaluationPurpose = Literal["Strategic Partnership", "Minority Investment", "Joint Venture"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
Recommendation = Literal["PROCEED", "PROCEED_WITH_CONDITIONS", "DO_NOT_PROCEED"]

SUMMARY_MAX_CHARS = 1000
_PURPOSES: tuple[str, ...] = ("Strategic Partnership", "Minority Investment", "Joint Venture")
_MULTIPLIERS = {
    "k": 1e3, "thousand": 1e3,
    "m": 1e6, "mm": 1e6, "mn": 1e6, "million": 1e6,
    "b": 1e9, "bn": 1e9, "billion": 1e9,
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def normalize_ticker(value: Any) -> str:
    ticker = str(value or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-^=]{0,14}", ticker):
        raise ValueError(f"Invalid ticker format: '{value}'. Use an exchange symbol such as WMT, TGT or NVDA.")
    return ticker


def parse_deal_value(value: Any) -> float:
    """Accept 500000, "500000", "$500,000", "500k", "1.5M", "2 billion USD"."""
    if isinstance(value, bool):
        raise ValueError("deal_value must be a number")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().lower()
    text = text.replace(",", "").replace("$", "").replace("usd", "").strip()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([a-z]+)?", text)
    if not match:
        raise ValueError(f"Cannot parse deal_value '{value}'. Use a number such as 500000 or '$500,000'.")
    number, suffix = float(match.group(1)), match.group(2)
    if suffix:
        if suffix not in _MULTIPLIERS:
            raise ValueError(f"Unknown deal_value unit '{suffix}'")
        number *= _MULTIPLIERS[suffix]
    return number


def _truncate_summary(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= SUMMARY_MAX_CHARS:
        return text
    return text[: SUMMARY_MAX_CHARS - 3].rstrip() + "..."


def _enforce_conditions(recommendation: str, conditions: list[str]) -> list[str]:
    cleaned = [c.strip() for c in conditions if c and c.strip()]
    if recommendation == "PROCEED_WITH_CONDITIONS":
        if not cleaned:
            raise ValueError(
                "recommended_conditions must contain at least one mitigation clause "
                "when recommendation is PROCEED_WITH_CONDITIONS"
            )
        return cleaned
    return []


# ---------------------------------------------------------------------------
# API inputs
# ---------------------------------------------------------------------------
class EvaluateRequest(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=200, examples=["Walmart Inc."])
    ticker: str = Field(..., examples=["WMT"])
    evaluation_purpose: EvaluationPurpose = Field(..., examples=["Strategic Partnership"])
    deal_value: float = Field(
        ..., gt=0, examples=[500000],
        description="Deal value in USD. Accepts numbers or strings such as '$500,000' or '1.5M'.",
    )

    @field_validator("company_name", mode="before")
    @classmethod
    def _strip_name(cls, v: Any) -> str:
        return str(v or "").strip()

    @field_validator("ticker", mode="before")
    @classmethod
    def _validate_ticker(cls, v: Any) -> str:
        return normalize_ticker(v)

    @field_validator("evaluation_purpose", mode="before")
    @classmethod
    def _normalize_purpose(cls, v: Any) -> str:
        key = str(v or "").strip().lower().replace("_", " ").replace("-", " ")
        key = " ".join(key.split())
        for purpose in _PURPOSES:
            if purpose.lower() == key:
                return purpose
        return str(v)  # let the Literal validation produce the error message

    @field_validator("deal_value", mode="before")
    @classmethod
    def _parse_deal(cls, v: Any) -> float:
        return parse_deal_value(v)


# ---------------------------------------------------------------------------
# API outputs
# ---------------------------------------------------------------------------
class IngestResponse(BaseModel):
    status: Literal["indexed", "skipped_duplicate"]
    ticker: str
    file_name: str
    file_hash: str
    chunk_count: int = Field(..., description="Number of chunks stored for this ticker after the operation")
    parent_count: int = 0
    page_count: int = 0
    sections: dict[str, int] = Field(default_factory=dict, description="Chunk count per detected section")
    replaced_chunks: int = Field(0, description="Chunks from the previous document version that were deleted")
    message: str


class HealthResponse(BaseModel):
    status: str
    database: bool
    market: str
    openai_configured: bool
    tavily_configured: bool
    llm_model: str
    embedding_model: str
    chroma_persist_dir: str
    indexed_chunks: int


# ---------------------------------------------------------------------------
# Agent structured output
# ---------------------------------------------------------------------------
class AgentAssessment(BaseModel):
    """Final due-diligence assessment. Every statement must be backed by the evidence gathered."""

    risk_level: RiskLevel = Field(..., description="Overall counterparty risk level: LOW, MEDIUM or HIGH.")
    risk_summary_reason: str = Field(
        ...,
        description=(
            "Concise executive summary (plain text, under 900 characters) explaining the main reasons "
            "for the risk level and recommendation. Suitable for a Notion row or Gmail approval email."
        ),
    )
    risk_breakdown: list[str] = Field(
        ...,
        description=(
            "4-8 evidence items. Each starts with a pillar tag: [Pillar 1 - Financials], "
            "[Pillar 2 - Official Report], [Pillar 3 - News] or [Triangulation], and cites sources such as "
            "'(Report p.23, Risk Factors)' or '(News: Reuters, 2026-11-02)'."
        ),
    )
    recommendation: Recommendation = Field(
        ..., description="PROCEED, PROCEED_WITH_CONDITIONS or DO_NOT_PROCEED."
    )
    recommended_conditions: list[str] = Field(
        default_factory=list,
        description=(
            "Mandatory, specific contract/investment mitigation clauses when recommendation is "
            "PROCEED_WITH_CONDITIONS (3-6 items, each tied to an identified risk). Empty list otherwise."
        ),
    )

    @field_validator("risk_summary_reason")
    @classmethod
    def _limit_summary(cls, v: str) -> str:
        return _truncate_summary(v)

    @model_validator(mode="after")
    def _check_conditions(self) -> "AgentAssessment":
        self.recommended_conditions = _enforce_conditions(self.recommendation, self.recommended_conditions)
        if not [item for item in self.risk_breakdown if item.strip()]:
            raise ValueError("risk_breakdown must contain at least one evidence item")
        return self


class DueDiligenceReport(BaseModel):
    """Validated report returned by POST /evaluate and consumed by n8n."""

    company_name: str
    ticker: str
    risk_level: RiskLevel
    risk_summary_reason: str = Field(..., max_length=SUMMARY_MAX_CHARS)
    financial_metrics: dict[str, Any] = Field(
        ..., description="Exact Pillar 1 output computed deterministically in Python (never produced by the LLM)."
    )
    risk_breakdown: list[str]
    recommendation: Recommendation
    recommended_conditions: list[str] = Field(default_factory=list)
    evaluation_purpose: EvaluationPurpose
    deal_value: float
    generated_at: str
    model: str
    tools_used: list[str] = Field(default_factory=list, description="Agent tool calls, for auditability")

    @field_validator("risk_summary_reason", mode="before")
    @classmethod
    def _limit_summary(cls, v: Any) -> str:
        return _truncate_summary(str(v or ""))

    @model_validator(mode="after")
    def _check_conditions(self) -> "DueDiligenceReport":
        self.recommended_conditions = _enforce_conditions(self.recommendation, self.recommended_conditions)
        return self


class ErrorResponse(BaseModel):
    detail: str
    request_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Phase 1: watchlist, pipeline runs, health
# ---------------------------------------------------------------------------
RelationshipStatus = Literal["candidate", "active_partner"]
ModuleCode = Literal["L1", "L2", "L3"]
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

