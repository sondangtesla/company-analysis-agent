"""Shared fixtures. Integration tests use TEST_DATABASE_URL and are skipped when it is missing."""
from __future__ import annotations

import os

import pytest

import config

TABLES = [
    "review.comparisons", "review.document_approvals", "review.evidence", "rag.insights", "review.items", "review.batches", "rag.news_event_returns",
    "rag.news_article_tickers", "rag.news_articles", "gold.risk_change_events", "gold.evaluation_baselines",
    "gold.quant_scores", "gold.market_signals", "gold.financial_ratios", "silver.data_quality_issues",
    "silver.price_history", "silver.company_profiles", "silver.financial_line_items", "bronze.price_fetches",
    "bronze.statement_fetches", "ops.pipeline_runs", "ops.relationship_assessments", "ops.watchlist",
]


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = config.TEST_DATABASE_URL or os.getenv("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    if config.DATABASE_URL and url == config.DATABASE_URL:
        pytest.fail("TEST_DATABASE_URL must point to a separate Neon branch, not DATABASE_URL")
    return url


@pytest.fixture(scope="session")
def migrated_db(test_database_url):
    import db
    import migrate

    migrate.migrate(test_database_url)
    db.init_pool(test_database_url)
    yield test_database_url
    db.close_pool()


@pytest.fixture()
def clean_db(migrated_db):
    import db

    with db.transaction() as conn:
        conn.execute(f"truncate {', '.join(TABLES)} restart identity cascade")
    yield migrated_db
