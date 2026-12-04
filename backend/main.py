"""FastAPI entry point for the Autonomous Company Due Diligence & Risk Intelligence Agent.

Run from the backend/ folder:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
Swagger UI: http://localhost:8000/docs
"""
from __future__ import annotations

import logging
import os
import shutil
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import openai
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import config  # loads .env before anything else reads environment variables

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("due_diligence_api")

import agent  # noqa: E402
import analytics  # noqa: E402
import companies  # noqa: E402
import db  # noqa: E402
import ingestion  # noqa: E402
import watchlist  # noqa: E402
from pipeline import runner  # noqa: E402
from schemas import (  # noqa: E402
    DueDiligenceReport,
    ErrorResponse,
    EvaluateRequest,
    HealthResponse,
    IngestResponse,
    PipelineRunRequest,
    PipelineRunStarted,
    WatchlistUpsertRequest,
    WatchlistUpsertResult,
    normalize_ticker,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if config.DATABASE_URL:
        try:
            db.init_pool()
            stale = runner.fail_stale_runs()
            if stale:
                logger.warning("Marked %d stale pipeline run(s) as failed", stale)
        except Exception as exc:  # the API still starts; /health reports the database as down
            logger.error("Database initialisation failed: %s", exc)
    else:
        logger.warning("DATABASE_URL is not set; database endpoints will fail")
    yield
    db.close_pool()

app = FastAPI(
    title="Autonomous Company Due Diligence & Risk Intelligence Agent",
    version="1.1.0",
    lifespan=lifespan,
    description=(
        "Three-pillar risk triangulation: deterministic financial ratios (yfinance), "
        "official report RAG (ChromaDB) and recent news (Tavily / yfinance), combined by a "
        "LangChain tool-calling agent into a validated Pydantic report."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials="*" not in config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (400, 404, 409, 413, 415, 422, 500, 502, 503)
}
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB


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


def _require_openai() -> None:
    if not config.openai_configured():
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured in .env")


def _openai_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, openai.AuthenticationError):
        return HTTPException(status_code=502, detail="OpenAI authentication failed: check OPENAI_API_KEY")
    if isinstance(exc, openai.RateLimitError):
        return HTTPException(status_code=503, detail="OpenAI rate limit or quota exceeded; retry later")
    if isinstance(exc, openai.APITimeoutError):
        return HTTPException(status_code=503, detail="OpenAI request timed out; retry later")
    return HTTPException(status_code=502, detail=f"OpenAI API error: {exc}")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    chunks = ingestion.collection_count()
    database = db.ping() if config.DATABASE_URL else False
    return HealthResponse(
        status="ok" if database else "degraded",
        database=database,
        market=f"{config.MARKET_CALENDAR} ({config.MARKET_SUFFIX}, benchmark {config.MARKET_BENCHMARK})",
        openai_configured=config.openai_configured(),
        tavily_configured=config.tavily_configured(),
        llm_model=config.OPENAI_MODEL,
        embedding_model=config.OPENAI_EMBEDDING_MODEL,
        chroma_persist_dir=str(config.CHROMA_PERSIST_DIR),
        indexed_chunks=max(chunks, 0),
    )


@app.post("/ingest", response_model=IngestResponse, responses=ERROR_RESPONSES, tags=["Pillar 2 - Documents"])
def ingest(
    file: UploadFile = File(..., description="Annual / quarterly report PDF (e.g. 10-K, 10-Q)"),
    ticker: str = Form(..., description="Stock ticker, e.g. WMT"),
    company_name: Optional[str] = Form(None, description="Optional company name stored as metadata"),
) -> IngestResponse:
    try:
        ticker = normalize_ticker(ticker)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _require_openai()

    file_name = Path(file.filename or f"{ticker}_report.pdf").name
    fd, tmp_name = tempfile.mkstemp(suffix=".pdf", prefix=f"{ticker}_")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as tmp_file:
            shutil.copyfileobj(file.file, tmp_file)

        size = tmp_path.stat().st_size
        if size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        if size > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (max 100 MB)")
        with open(tmp_path, "rb") as handle:
            if handle.read(5) != b"%PDF-":
                raise HTTPException(status_code=415, detail="Uploaded file is not a PDF")

        logger.info("Ingesting %s (%d bytes) for %s", file_name, size, ticker)
        result = ingestion.ingest_pdf(tmp_path, ticker=ticker, file_name=file_name, company_name=company_name)
        return IngestResponse(**result)
    except HTTPException:
        raise
    except ingestion.DocumentParsingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except openai.OpenAIError as exc:
        raise _openai_http_error(exc) from exc
    finally:
        file.file.close()
        tmp_path.unlink(missing_ok=True)


@app.post("/evaluate", response_model=DueDiligenceReport, responses=ERROR_RESPONSES, tags=["Due Diligence"])
def evaluate(request: EvaluateRequest) -> DueDiligenceReport:
    _require_openai()
    logger.info(
        "Evaluating %s (%s) purpose=%s deal_value=%.0f",
        request.company_name, request.ticker, request.evaluation_purpose, request.deal_value,
    )

    try:
        metrics = analytics.compute_financial_health(request.ticker)
    except analytics.TickerDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        report = agent.run_due_diligence(request, metrics)
    except agent.AgentError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except openai.OpenAIError as exc:
        raise _openai_http_error(exc) from exc

    logger.info("Verdict %s: risk=%s recommendation=%s", request.ticker, report.risk_level, report.recommendation)
    return report


@app.get("/analytics/{ticker}", responses=ERROR_RESPONSES, tags=["Pillar 1 - Financials"])
def financial_analytics(ticker: str) -> dict[str, Any]:
    """Run only Pillar 1 (no OpenAI key needed). Handy for checking a ticker before /evaluate."""
    try:
        ticker = normalize_ticker(ticker)
        return analytics.compute_financial_health(ticker)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except analytics.TickerDataError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/documents/{ticker}", responses=ERROR_RESPONSES, tags=["Pillar 2 - Documents"])
def document_info(ticker: str) -> dict[str, Any]:
    """Show which report version is currently indexed for a ticker."""
    try:
        return ingestion.document_status(normalize_ticker(ticker))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Workflow 1: watchlist, pipeline, companies
# ---------------------------------------------------------------------------
@app.post("/watchlist", response_model=WatchlistUpsertResult, responses=ERROR_RESPONSES, tags=["Watchlist"])
def upsert_watchlist(request: WatchlistUpsertRequest) -> WatchlistUpsertResult:
    """Upsert 1..N sheet rows; each row gets its own result for the sheet write-back."""
    results = watchlist.upsert_rows(request.rows, added_via="spreadsheet")
    count = lambda status: sum(r.intake_status == status for r in results)  # noqa: E731
    return WatchlistUpsertResult(results=results, added=count("added"), updated=count("updated"),
                                 invalid=count("invalid_ticker"), errors=count("error"))


@app.get("/watchlist", responses=ERROR_RESPONSES, tags=["Watchlist"])
def get_watchlist(include_terminated: bool = False) -> list[dict[str, Any]]:
    return watchlist.list_watchlist(include_terminated)


@app.post("/pipeline/run", status_code=202, response_model=PipelineRunStarted, responses=ERROR_RESPONSES,
          tags=["Pipeline"])
def start_pipeline(background: BackgroundTasks, request: Optional[PipelineRunRequest] = None) -> PipelineRunStarted:
    """Start Workflow 1 in the background. 409 (with the active run_id) when a run is already active."""
    request = request or PipelineRunRequest()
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


@app.get("/companies/{ticker}", responses=ERROR_RESPONSES, tags=["Companies"])
def company(ticker: str) -> dict[str, Any]:
    detail = companies.company_detail(watchlist.normalize_symbol(ticker))
    if detail is None:
        raise HTTPException(status_code=404, detail=f"{ticker} is not on the watchlist")
    return detail
