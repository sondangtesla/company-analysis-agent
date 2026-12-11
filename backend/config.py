"""Central configuration loaded from the project-level `.env` file.

Inside Docker the variables come from `env_file: .env`; locally `load_dotenv` reads the same file.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent

# `.env` lives next to docker-compose.yml so n8n and the backend share one file.
load_dotenv(PROJECT_ROOT / ".env")


class ConfigError(RuntimeError):
    """Raised when a required setting is missing or invalid."""


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (BACKEND_DIR / path).resolve()


def _optional_float(value: Optional[str]) -> Optional[float]:
    if value is None or value.strip() == "":
        return None
    return float(value)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# ---------------------------------------------------------------------------
# Database (Neon Postgres)
# ---------------------------------------------------------------------------
DATABASE_URL: str = _env("DATABASE_URL")
TEST_DATABASE_URL: str = _env("TEST_DATABASE_URL")
DB_POOL_MIN_SIZE: int = int(_env("DB_POOL_MIN_SIZE", "1"))
DB_POOL_MAX_SIZE: int = int(_env("DB_POOL_MAX_SIZE", "5"))


def database_url() -> str:
    """Return DATABASE_URL or fail with a clear message."""
    url = _env("DATABASE_URL")
    if not url:
        raise ConfigError("DATABASE_URL is not set. Add the Neon connection string to .env.")
    return url


# ---------------------------------------------------------------------------
# Market and language (capstone version: IDX)
# ---------------------------------------------------------------------------
MARKET_SUFFIX: str = _env("MARKET_SUFFIX", ".JK")
MARKET_BENCHMARK: str = _env("MARKET_BENCHMARK", "^JKSE")
MARKET_CALENDAR: str = _env("MARKET_CALENDAR", "XIDX")
MARKET_CURRENCY: str = _env("MARKET_CURRENCY", "IDR")
OUTPUT_LANGUAGE: str = _env("OUTPUT_LANGUAGE", "id")
SEED_FILE: Path = _resolve_path(_env("SEED_FILE", "seed/watchlist_seed_idx.csv"))

# ---------------------------------------------------------------------------
# Pipeline freshness and windows (SPEC §4.3, D1.5)
# ---------------------------------------------------------------------------
STATEMENT_FRESHNESS_HOURS: int = 24
PRICE_BACKFILL_DAYS: int = 730          # D1.19: two years so 252-session windows exist on the first run
WINDOW_1M: int = 21
WINDOW_3M: int = 63
WINDOW_90D: int = 63
WINDOW_1Y: int = 252
VOLATILITY_WINDOW: int = 21          # "30-day" volatility = 21 trading days
ANNUALISATION_DAYS: int = 252

# ---------------------------------------------------------------------------
# Financial flag thresholds (SPEC §4.5)
# ---------------------------------------------------------------------------
LIQUIDITY_MIN: float = 1.0           # current ratio below -> LOW_LIQUIDITY (MEDIUM)
LEVERAGE_MAX: float = 2.0            # DER above -> HIGH_LEVERAGE (HIGH)
THIN_MARGIN: float = 0.05            # operating margin below -> THIN_OPERATING_MARGIN (MEDIUM)

# Altman Z''-score, emerging-market version (D1.20, D1.21)
ALTMAN_CONSTANT: float = 3.25
ALTMAN_COEFFICIENTS: dict[str, float] = {"wc_ta": 6.56, "re_ta": 3.26, "ebit_ta": 6.72, "eq_tl": 1.05}
ALTMAN_SAFE_ABOVE: float = 5.85
ALTMAN_DISTRESS_BELOW: float = 4.15     # below -> DISTRESS_ZONE (HIGH)

# ---------------------------------------------------------------------------
# Market flag thresholds (D1.17, decided 2026-12-04)
# ---------------------------------------------------------------------------
PRICE_SHOCK_RETURN_1M: float = -0.20     # return_1m <= -> PRICE_SHOCK (HIGH)
DEEP_DRAWDOWN_90D: float = -0.40         # max_drawdown_90d <= -> DEEP_DRAWDOWN (MEDIUM)
VOLATILITY_SPIKE_RATIO: float = 2.5      # volatility_30d > ratio x one-year median -> VOLATILITY_SPIKE (MEDIUM)
TRADING_SUSPENDED_DAYS: int = 30         # calendar days without volume -> TRADING_SUSPENDED (HIGH), no price/risk score

# ---------------------------------------------------------------------------
# Quantitative score (D1.16, decided 2026-12-04). (good anchor -> 100, bad anchor -> 0)
# ---------------------------------------------------------------------------
SCORE_ANCHORS: dict[str, dict[str, tuple[float, float]]] = {
    "leverage": {
        "debt_to_equity": (0.5, 2.0),
        "current_ratio": (2.0, 0.8),
    },
    "cash_flow": {
        "ocf_margin": (0.15, 0.0),
        "fcf_margin": (0.10, -0.05),
        "earnings_quality": (1.0, 0.0),
    },
    "profitability": {
        "revenue_growth": (0.10, -0.10),
        "operating_margin": (0.20, 0.0),
        "roe": (0.15, 0.0),
        "consecutive_loss_years": (0.0, 2.0),
    },
    "risk": {
        "volatility_30d": (0.20, 0.60),
        "max_drawdown_90d": (-0.10, -0.40),
    },
    "price": {
        "return_1m": (0.05, -0.15),
        "return_3m": (0.10, -0.25),
        "return_1y": (0.20, -0.40),
        "relative_return_1m": (0.05, -0.05),
        "relative_return_3m": (0.10, -0.10),
        "relative_return_1y": (0.15, -0.15),
    },
}
SCORE_WEIGHTS: dict[str, dict[str, float]] = {
    "partner": {"leverage": 30, "cash_flow": 25, "profitability": 20, "risk": 15, "price": 10},
    "investment": {"leverage": 15, "cash_flow": 10, "profitability": 30, "risk": 20, "price": 25},
}
PURPOSE_PROFILE: dict[str, str] = {
    "Strategic Partnership": "partner",
    "Joint Venture": "partner",
    "Minority Investment": "investment",
}
SCORE_MIN_COVERAGE: float = 0.60
BAND_HEALTHY_MIN: float = 70.0
BAND_NEEDS_ATTENTION_MIN: float = 50.0

# ---------------------------------------------------------------------------
# Calculation versions stored on every gold row
# ---------------------------------------------------------------------------
CALC_VERSION_FIN: str = "fin-v2"          # v2: Altman Z'' (D1.20)
CALC_VERSION_MKT: str = "mkt-v3"          # v3: TRADING_SUSPENDED flag
CALC_VERSION_SCORE: str = "score-v2"      # v2: no price/risk score while suspended

# ---------------------------------------------------------------------------
# OpenAI (insight embeddings only; the agents run in n8n)
# ---------------------------------------------------------------------------
OPENAI_API_KEY: str = _env("OPENAI_API_KEY")
OPENAI_EMBEDDING_MODEL: str = _env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
OPENAI_TIMEOUT: float = float(_env("OPENAI_TIMEOUT", "90"))
EMBEDDING_DIMENSIONS: int = 1536

# ---------------------------------------------------------------------------
# n8n hand-off, digest and security (D2.1, D2.7, D2.8, D2.13)
# ---------------------------------------------------------------------------
N8N_REVIEW_WEBHOOK_URL: str = _env("N8N_REVIEW_WEBHOOK_URL")
N8N_WEBHOOK_TIMEOUT: float = float(_env("N8N_WEBHOOK_TIMEOUT", "10"))
N8N_FOLLOWUP_WEBHOOK_URL: str = _env("N8N_FOLLOWUP_WEBHOOK_URL")  # adds an approved document to a review
N8N_COMPARISON_WEBHOOK_URL: str = _env("N8N_COMPARISON_WEBHOOK_URL")  # writes the comparison narrative
# n8n public API, used to stop the WF-C execution of a cancelled batch (D4.20).
N8N_API_BASE_URL: str = _env("N8N_API_BASE_URL", "http://n8n:5678/api/v1").rstrip("/")
N8N_API_KEY: str = _env("N8N_API_KEY")
WEBHOOK_SHARED_SECRET: str = _env("WEBHOOK_SHARED_SECRET")
WEBHOOK_SECRET_HEADER: str = "X-Webhook-Secret"
DIGEST_RECIPIENT: str = _env("DIGEST_RECIPIENT")
ANALYST_RECIPIENT: str = _env("ANALYST_RECIPIENT")          # empty: the digest recipient
DASHBOARD_BASE_URL: str = _env("DASHBOARD_BASE_URL", "http://localhost:3000").rstrip("/")

# ---------------------------------------------------------------------------
# LLM prices in USD per one million tokens (D2.9); empty -> cost not computed
# ---------------------------------------------------------------------------
LLM_PRICE_INPUT_PER_1M: Optional[float] = _optional_float(os.getenv("LLM_PRICE_INPUT_PER_1M"))
LLM_PRICE_OUTPUT_PER_1M: Optional[float] = _optional_float(os.getenv("LLM_PRICE_OUTPUT_PER_1M"))
GEMINI_PRICE_INPUT_PER_1M: Optional[float] = _optional_float(os.getenv("GEMINI_PRICE_INPUT_PER_1M"))
GEMINI_PRICE_OUTPUT_PER_1M: Optional[float] = _optional_float(os.getenv("GEMINI_PRICE_OUTPUT_PER_1M"))
EMBEDDING_PRICE_PER_1M: Optional[float] = _optional_float(os.getenv("EMBEDDING_PRICE_PER_1M"))

# ---------------------------------------------------------------------------
# Review rules (D2.5, D2.15, D2.16, D2.21)
# ---------------------------------------------------------------------------
QUARTERLY_REVIEW_DAYS: int = 90
L2_MIN_INSIGHTS: int = 3
L2_MAX_INSIGHTS: int = 10
L2_MIN_RELEVANCE: float = 0.5
PAST_INSIGHTS_TOP_K: int = 5
RELATIONSHIP_POOR_SCORE_MAX: int = 2       # payment timeliness / delivery quality at or below -> MEDIUM
RELATIONSHIP_INCIDENTS_MIN: int = 3        # incident count at or above -> MEDIUM
FIGURE_MATCH_TOLERANCE: float = 0.01       # L3 report figure vs yfinance: |difference| <= 1% counts as a match
REVIEW_TIMEOUT_MINUTES: int = int(_env("REVIEW_TIMEOUT_MINUTES") or "60")  # processing part of a batch (D3.8)
L3_PAGE_CAP: int = int(_env("L3_PAGE_CAP") or "120")  # reports of at most this many pages are not cut
L3_CUT_PAGE_CAP: int = int(_env("L3_CUT_PAGE_CAP") or "300")  # most pages of a cut report sent to Gemini
L3_MAX_FILE_BYTES: int = int(_env("L3_MAX_FILE_MB") or "25") * 1_000_000  # largest file sent to Gemini
L3_WHOLE_FILE_QUOTA: int = int(_env("L3_WHOLE_FILE_QUOTA") or "3")  # approved whole files per month
DOCUMENT_FOLLOWUP_TIMEOUT_MINUTES: int = 15  # after this a running follow-up counts as failed

# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
CORS_ORIGINS: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
LOG_LEVEL: str = _env("LOG_LEVEL", "INFO").upper()


def openai_configured() -> bool:
    return bool(OPENAI_API_KEY)
