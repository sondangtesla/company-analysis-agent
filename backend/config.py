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
CALC_VERSION_MKT: str = "mkt-v2"          # v2: beta and relative signals (D1.22, D1.23)
CALC_VERSION_SCORE: str = "score-v1"

# ---------------------------------------------------------------------------
# OpenAI, news, legacy settings (old code is removed in Phase 2)
# ---------------------------------------------------------------------------
OPENAI_API_KEY: str = _env("OPENAI_API_KEY")
OPENAI_MODEL: str = _env("OPENAI_MODEL", "gpt-4.1-mini")
OPENAI_EMBEDDING_MODEL: str = _env("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
OPENAI_TEMPERATURE: Optional[float] = _optional_float(os.getenv("OPENAI_TEMPERATURE", "0"))
OPENAI_TIMEOUT: float = float(_env("OPENAI_TIMEOUT", "90"))

TAVILY_API_KEY: str = _env("TAVILY_API_KEY")
NEWS_LOOKBACK_DAYS: int = int(_env("NEWS_LOOKBACK_DAYS", "60"))

CHROMA_PERSIST_DIR: Path = _resolve_path(_env("CHROMA_PERSIST_DIR", "./chroma_db"))
CHROMA_COLLECTION: str = _env("CHROMA_COLLECTION", "financial_reports")

AGENT_MAX_ITERATIONS: int = int(_env("AGENT_MAX_ITERATIONS", "8"))

CORS_ORIGINS: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
LOG_LEVEL: str = _env("LOG_LEVEL", "INFO").upper()


def openai_configured() -> bool:
    return bool(OPENAI_API_KEY)


def tavily_configured() -> bool:
    return bool(TAVILY_API_KEY)
