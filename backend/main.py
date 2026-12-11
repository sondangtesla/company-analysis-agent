"""FastAPI entry point: Workflow 1 (watchlist, pipeline, companies) and the Workflow 2 review backend.

Run from the backend/ folder:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
Swagger UI: http://localhost:8000/docs
"""
from __future__ import annotations

import contextlib
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import BackgroundTasks, Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route

import config  # loads .env before anything else reads environment variables

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("counterparty_risk_api")

import companies  # noqa: E402
from api_models import (  # noqa: E402
    BatchCreated, BatchDetail, BatchSummary, CompanyDetail, ComparisonCandidate, ComparisonCreated, ComparisonDetail,
    ReviewItemReport, WatchlistRow)
import comparisons  # noqa: E402
import db  # noqa: E402
import insights  # noqa: E402
import mcp_server  # noqa: E402
import page_selection  # noqa: E402
import relationship  # noqa: E402
import reviews  # noqa: E402
import watchlist  # noqa: E402
from pipeline import runner  # noqa: E402
from schemas import (  # noqa: E402
    AssessmentOut,
    BatchStatusIn,
    ComparisonIn,
    ComparisonNarrativeOut,
    DashboardDecisionsIn,
    DecisionsIn,
    DocumentApprovalIn,
    DocumentApprovalRequestIn,
    DocumentAnalysisOut,
    DocumentReuseIn,
    ErrorResponse,
    ExecutionFailedIn,
    FailureIn,
    HealthResponse,
    PipelineRunRequest,
    PipelineRunStarted,
    RelationshipAssessmentRequest,
    RelationshipAssessmentResult,
    ReviewCreateIn,
    WatchlistUpsertRequest,
    WatchlistUpsertResult,
    WebResearchOut,
)
from json_fence import StripJsonFenceASGI  # noqa: E402
from security import SecretRequiredASGI, require_webhook_secret  # noqa: E402

_mcp_app = mcp_server.http_app()


@asynccontextmanager
async def lifespan(_: FastAPI):
    owns_pool = not db.pool_ready()    # a pool opened elsewhere (tests) is left open on shutdown
    if not owns_pool:
        logger.info("Database pool already initialised; keeping it")
    elif config.DATABASE_URL:
        try:
            db.init_pool()
            stale = runner.fail_stale_runs()
            if stale:
                logger.warning("Marked %d stale pipeline run(s) as failed", stale)
        except Exception as exc:  # the API still starts; /health reports the database as down
            logger.error("Database initialisation failed: %s", exc)
    else:
        logger.warning("DATABASE_URL is not set; database endpoints will fail")
    async with contextlib.AsyncExitStack() as stack:
        await stack.enter_async_context(mcp_server.server.session_manager.run())
        yield
    if owns_pool:
        db.close_pool()

app = FastAPI(
    title="Counterparty Risk Monitoring & Due Diligence API",
    version="2.0.0",
    lifespan=lifespan,
    description=(
        "Deterministic IDX data pipeline (bronze/silver/gold, quantitative score, change events) and the backend "
        "of the analyst-triggered review: batches handed to n8n, validated module outputs, event study, insight "
        "embeddings, MCP tools for the synthesis agent, digest and decisions."
    ),
)

app.add_middleware(StripJsonFenceASGI)   # D3.13: agent output wrapped in a Markdown code fence
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials="*" not in config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# MCP endpoint (streamable HTTP), guarded by the shared secret (D2.13)
app.router.routes.append(Route("/mcp", endpoint=SecretRequiredASGI(_mcp_app.routes[0].endpoint)))

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (400, 401, 404, 409, 422, 500, 502, 503)
}
N8N = [Depends(require_webhook_secret)]


# ---------------------------------------------------------------------------
# Middleware & error handling
# ---------------------------------------------------------------------------
@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("[%s] Unhandled error on %s %s", request_id, request.method, request.url.path)
        response = JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request_id})
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info("[%s] %s %s -> %d (%.0f ms)", request_id, request.method, request.url.path, response.status_code, elapsed_ms)
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "request_id": getattr(request.state, "request_id", None)},
    )


@app.exception_handler(reviews.ReviewError)
async def review_error_handler(request: Request, exc: reviews.ReviewError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, **exc.extra, "request_id": getattr(request.state, "request_id", None)},
    )


@app.exception_handler(insights.EmbeddingError)
async def embedding_error_handler(request: Request, exc: insights.EmbeddingError):
    return JSONResponse(status_code=503, content={"detail": str(exc),
                                                  "request_id": getattr(request.state, "request_id", None)})


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    database = db.ping() if (config.DATABASE_URL or db.pool_ready()) else False
    return HealthResponse(
        status="ok" if database else "degraded",
        database=database,
        market=f"{config.MARKET_CALENDAR} ({config.MARKET_SUFFIX}, benchmark {config.MARKET_BENCHMARK})",
        openai_configured=config.openai_configured(),
        embedding_model=config.OPENAI_EMBEDDING_MODEL,
        n8n_webhook_configured=bool(config.N8N_REVIEW_WEBHOOK_URL),
        webhook_secret_configured=bool(config.WEBHOOK_SHARED_SECRET),
    )


# ---------------------------------------------------------------------------
# Workflow 1: watchlist, relationship assessments, pipeline, companies
# ---------------------------------------------------------------------------
@app.post("/watchlist", response_model=WatchlistUpsertResult, responses=ERROR_RESPONSES, tags=["Watchlist"],
          dependencies=N8N)
def upsert_watchlist(request: WatchlistUpsertRequest) -> WatchlistUpsertResult:
    """Upsert 1..N sheet rows; each row gets its own result for the sheet write-back."""
    results = watchlist.upsert_rows(request.rows, added_via="spreadsheet")
    count = lambda status: sum(r.intake_status == status for r in results)  # noqa: E731
    return WatchlistUpsertResult(results=results, added=count("added"), updated=count("updated"),
                                 invalid=count("invalid_ticker"), errors=count("error"))


@app.get("/watchlist", response_model=list[WatchlistRow], responses=ERROR_RESPONSES, tags=["Watchlist"])
def get_watchlist(include_terminated: bool = False) -> list[dict[str, Any]]:
    return watchlist.list_watchlist(include_terminated)


@app.post("/relationship-assessments", response_model=RelationshipAssessmentResult, responses=ERROR_RESPONSES,
          tags=["Watchlist"], dependencies=N8N)
def add_relationship_assessments(request: RelationshipAssessmentRequest) -> RelationshipAssessmentResult:
    """Store 1..N rows of the `relationship_assessment` tab; a poor row opens a `relationship_concern` event."""
    results = relationship.insert_rows(request.rows)
    return RelationshipAssessmentResult(
        results=results, added=sum(r.intake_status == "added" for r in results),
        errors=sum(r.intake_status == "error" for r in results),
        events_opened=sum(r.event_severity is not None for r in results))


@app.post("/pipeline/run", status_code=202, response_model=PipelineRunStarted, responses=ERROR_RESPONSES,
          tags=["Pipeline"], dependencies=N8N)
def start_pipeline(background: BackgroundTasks, request: Optional[PipelineRunRequest] = None) -> PipelineRunStarted:
    """Start Workflow 1 in the background. 409 (with the active run_id) when a run is already active."""
    request = request or PipelineRunRequest()
    try:
        reviews.expire_overdue_batches()   # D3.8: the daily run also closes overdue review batches
    except Exception as exc:  # never block the pipeline on this
        logger.warning("Review timeout check failed: %s", exc)
    tickers = [watchlist.normalize_symbol(t) for t in request.tickers] if request.tickers else None
    try:
        run_id = runner.create_run(request.trigger, tickers, request.force_refresh)
    except runner.RunAlreadyActive as exc:
        return JSONResponse(status_code=409, content={"detail": str(exc), "run_id": str(exc.run_id)})
    background.add_task(runner.execute_run, run_id)
    return PipelineRunStarted(run_id=str(run_id), status="queued")


@app.get("/pipeline/runs/{run_id}", responses=ERROR_RESPONSES, tags=["Pipeline"])
def pipeline_run(run_id: uuid.UUID) -> dict[str, Any]:
    run = runner.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Pipeline run {run_id} not found")
    return run


@app.get("/companies/{ticker}", response_model=CompanyDetail, responses=ERROR_RESPONSES, tags=["Companies"])
def company(ticker: str) -> dict[str, Any]:
    detail = companies.company_detail(watchlist.normalize_symbol(ticker))
    if detail is None:
        raise HTTPException(status_code=404, detail=f"{ticker} is not on the watchlist")
    return detail


# ---------------------------------------------------------------------------
# Workflow 2: reviews
# ---------------------------------------------------------------------------
# L3 page selection. n8n sends the PDF as the raw request body. Plain `def`: reading a long report is CPU work.
@app.post("/documents/outline", tags=["Documents (n8n)"], dependencies=N8N)
def document_outline(pdf: bytes = Body(..., media_type="application/pdf")):
    try:
        return page_selection.outline_report(pdf, config.L3_PAGE_CAP, config.L3_MAX_FILE_BYTES)
    except page_selection.UnreadablePdf as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/documents/select-pages", tags=["Documents (n8n)"], dependencies=N8N)
def document_select_pages(choices: str = "{}", pdf: bytes = Body(..., media_type="application/pdf")):
    try:
        return page_selection.cut_report(pdf, choices, config.L3_PAGE_CAP, config.L3_MAX_FILE_BYTES,
                                         config.L3_CUT_PAGE_CAP)
    except page_selection.UnreadablePdf as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/reviews", status_code=201, response_model=BatchCreated, responses=ERROR_RESPONSES, tags=["Reviews"])
def create_review(request: ReviewCreateIn) -> dict[str, Any]:
    """Create one batch and hand it to n8n. 409 when a ticker is already in an unfinished batch; when n8n is
    unreachable the batch stays queued and the response carries a warning (D2.2)."""
    return reviews.create_batch(request.items)


@app.get("/reviews", response_model=list[BatchSummary], responses=ERROR_RESPONSES, tags=["Reviews"])
def list_reviews(limit: int = 50) -> list[dict[str, Any]]:
    return reviews.list_batches(limit)


@app.get("/reviews/items/{review_id}", response_model=ReviewItemReport, responses=ERROR_RESPONSES,
         tags=["Reviews"])
def review_item(review_id: uuid.UUID) -> dict[str, Any]:
    return reviews.get_item(review_id)


@app.post("/reviews/items/{review_id}/web-research", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_web_research(review_id: uuid.UUID, body: WebResearchOut) -> dict[str, Any]:
    """L2 output: stores the articles, computes the event study, embeds the insights; returns the returns."""
    return reviews.store_web_research(review_id, body)


@app.post("/reviews/items/{review_id}/document-analysis", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_document_analysis(review_id: uuid.UUID, body: DocumentAnalysisOut) -> dict[str, Any]:
    return reviews.store_document_analysis(review_id, body)


@app.post("/reviews/items/{review_id}/document-analysis/reuse", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_document_reuse(review_id: uuid.UUID, body: DocumentReuseIn) -> dict[str, Any]:
    """Reuse the stored L3 result when the same PDF was analysed before (D4.22); `reused` false otherwise."""
    return reviews.reuse_document_analysis(review_id, body)


@app.post("/reviews/items/{review_id}/document-approval-request", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_document_approval_request(review_id: uuid.UUID, body: DocumentApprovalRequestIn) -> dict[str, Any]:
    """C2 records a file that needs approval; `approved` true means it may be sent whole now."""
    return reviews.request_document_approval(review_id, body)


@app.post("/reviews/items/{review_id}/document-approval", responses=ERROR_RESPONSES, tags=["Reviews"])
def post_document_approval(review_id: uuid.UUID, body: DocumentApprovalIn) -> dict[str, Any]:
    """Report page: approve (starts the follow-up workflow) or decline."""
    return reviews.answer_document_approval(review_id, body)


@app.post("/reviews/items/{review_id}/assessment", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_assessment(review_id: uuid.UUID, body: AssessmentOut) -> dict[str, Any]:
    return reviews.store_assessment(review_id, body)


@app.post("/reviews/items/{review_id}/failure", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_failure(review_id: uuid.UUID, body: FailureIn) -> dict[str, Any]:
    return reviews.store_failure(review_id, body)


@app.get("/reviews/{batch_id}", response_model=BatchDetail, responses=ERROR_RESPONSES, tags=["Reviews"])
def review_batch(batch_id: uuid.UUID) -> dict[str, Any]:
    """Batch status and items; digest payload + HTML once the batch awaits a decision."""
    return reviews.get_batch(batch_id)


@app.post("/reviews/{batch_id}/dispatch", responses=ERROR_RESPONSES, tags=["Reviews"])
def dispatch_review(batch_id: uuid.UUID) -> dict[str, Any]:
    """Re-send a queued batch to the n8n webhook (D2.2)."""
    return reviews.redispatch(batch_id)


@app.post("/reviews/{batch_id}/cancel", responses=ERROR_RESPONSES, tags=["Reviews"])
def cancel_review(batch_id: uuid.UUID) -> dict[str, Any]:
    """Dashboard: stop a batch that is still processing (D4.20). Stops the WF-C execution through the n8n API,
    then sets the batch and its unfinished items to `cancelled`. 409 when the batch already finished."""
    return reviews.cancel_batch(batch_id)


@app.post("/reviews/{batch_id}/status", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"], dependencies=N8N)
def post_status(batch_id: uuid.UUID, body: BatchStatusIn) -> dict[str, Any]:
    return reviews.set_status(batch_id, body)


@app.post("/reviews/{batch_id}/email-sent", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"], dependencies=N8N)
def post_email_sent(batch_id: uuid.UUID) -> dict[str, Any]:
    """WF-C calls this right before sending the digest email (D3.10); sets `email_sent_at`."""
    return reviews.mark_email_sent(batch_id)


@app.post("/reviews/executions/{execution_id}/failed", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"],
          dependencies=N8N)
def post_execution_failed(execution_id: str, body: Optional[ExecutionFailedIn] = None) -> dict[str, Any]:
    """WF-D: the WF-C execution failed; marks its batch failed while still processing (D3.11)."""
    return reviews.fail_execution(execution_id, body or ExecutionFailedIn())


@app.post("/reviews/{batch_id}/decide", responses=ERROR_RESPONSES, tags=["Reviews"])
def decide_review(batch_id: uuid.UUID, body: DashboardDecisionsIn) -> dict[str, Any]:
    """Dashboard decision page (D4.19): same rules as `/decisions`; `decided_by` is `DIGEST_RECIPIENT`."""
    return reviews.record_decisions(batch_id, DecisionsIn(decisions=body.decisions))


@app.post("/reviews/{batch_id}/decisions", responses=ERROR_RESPONSES, tags=["Reviews (n8n)"], dependencies=N8N)
def post_decisions(batch_id: uuid.UUID, body: DecisionsIn) -> dict[str, Any]:
    return reviews.record_decisions(batch_id, body)


# ---------------------------------------------------------------------------
# Company comparison
# ---------------------------------------------------------------------------
@app.get("/comparisons/candidates", response_model=list[ComparisonCandidate], responses=ERROR_RESPONSES,
         tags=["Comparisons"])
def comparison_candidates() -> list[dict[str, Any]]:
    return comparisons.candidates()


@app.post("/comparisons", status_code=201, response_model=ComparisonCreated, responses=ERROR_RESPONSES,
          tags=["Comparisons"])
def create_comparison(request: ComparisonIn) -> dict[str, Any]:
    """Store the fact sheet of 2-4 companies and ask n8n for the narrative. When n8n is unreachable the facts are
    still stored and the response carries a warning."""
    return comparisons.create(request)


@app.get("/comparisons/{comparison_id}", response_model=ComparisonDetail, responses=ERROR_RESPONSES,
         tags=["Comparisons"])
def comparison(comparison_id: uuid.UUID) -> dict[str, Any]:
    return comparisons.get(comparison_id)


@app.post("/comparisons/{comparison_id}/narrative", responses=ERROR_RESPONSES, tags=["Comparisons (n8n)"],
          dependencies=N8N)
def post_comparison_narrative(comparison_id: uuid.UUID, body: ComparisonNarrativeOut) -> dict[str, Any]:
    return comparisons.store_narrative(comparison_id, body)


@app.post("/comparisons/{comparison_id}/failure", responses=ERROR_RESPONSES, tags=["Comparisons (n8n)"],
          dependencies=N8N)
def post_comparison_failure(comparison_id: uuid.UUID, body: FailureIn) -> dict[str, Any]:
    return comparisons.store_failure(comparison_id, body)

