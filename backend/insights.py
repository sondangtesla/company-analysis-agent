"""Insight embeddings in `rag.insights` and the similarity search behind `search_past_insights` (D2.16).

Each L2/L3 insight is embedded as "finding + why it matters" with text-embedding-3-small. The OpenAI call
happens before the database transaction, so a slow API never holds a connection open.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from tenacity import retry, stop_after_attempt, wait_exponential

import config

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    """OpenAI embeddings are not configured or failed after retries."""


def insight_text(finding: str, why_it_matters: Optional[str]) -> str:
    return f"{finding.strip()}\n{why_it_matters.strip()}" if why_it_matters else finding.strip()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20), reraise=True)
def _call_openai(texts: list[str]) -> tuple[list[list[float]], int]:
    from openai import OpenAI

    client = OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.OPENAI_TIMEOUT)
    response = client.embeddings.create(model=config.OPENAI_EMBEDDING_MODEL, input=texts)
    vectors = [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
    tokens = getattr(response.usage, "total_tokens", 0) or 0
    return vectors, tokens


def embed(texts: list[str]) -> tuple[list[list[float]], int]:
    """(vectors, total tokens). Tests replace this function."""
    if not texts:
        return [], 0
    if not config.openai_configured():
        raise EmbeddingError("OPENAI_API_KEY is not configured in .env; insights cannot be embedded")
    try:
        return _call_openai(texts)
    except Exception as exc:
        raise EmbeddingError(f"OpenAI embedding failed: {exc}") from exc


def store(conn, review_id, ticker: str, module: str, items: list[dict[str, Any]],
          vectors: list[list[float]]) -> int:
    """items: finding, why_it_matters, source_url, article_id, page_number, published_at."""
    conn.execute("delete from rag.insights where review_id = %s and module = %s", (review_id, module))
    for item, vector in zip(items, vectors):
        conn.execute(
            """insert into rag.insights (review_id, ticker, module, finding, why_it_matters, source_url,
                   article_id, page_number, published_at, embedding)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)""",
            (review_id, ticker, module, item["finding"], item.get("why_it_matters"), item.get("source_url"),
             item.get("article_id"), item.get("page_number"), item.get("published_at"), vector),
        )
    return len(items)


def search_past(ticker: str, query: str, review_id: Optional[str] = None,
                top_k: int = config.PAST_INSIGHTS_TOP_K) -> list[dict[str, Any]]:
    """Same ticker, earlier reviews only (created before `review_id`'s review; all when no review_id)."""
    import db

    vectors, _ = embed([query])
    with db.connection() as conn:
        return conn.execute(
            """select s.insight_id, s.review_id, s.module, s.finding, s.why_it_matters, s.source_url,
                      s.page_number, s.published_at, i.created_at as review_date,
                      1 - (s.embedding <=> %s::vector) as similarity
               from rag.insights s
               join review.items i on i.review_id = s.review_id
               where s.ticker = %s
                 and (%s::uuid is null or (s.review_id <> %s::uuid and i.created_at <
                      (select created_at from review.items where review_id = %s::uuid)))
               order by s.embedding <=> %s::vector
               limit %s""",
            (vectors[0], ticker, review_id, review_id, review_id, vectors[0], top_k),
        ).fetchall()
