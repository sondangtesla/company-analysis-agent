"""Database access layer: one psycopg connection pool per process.

Usage:
    with db.connection() as conn:          # autocommit-free connection, committed on exit
        conn.execute(...)
    with db.transaction() as conn:         # explicit transaction block
        ...
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb, set_json_dumps
from psycopg_pool import ConnectionPool

import config

logger = logging.getLogger(__name__)

_pool: Optional[ConnectionPool] = None
_pool_url: Optional[str] = None
_lock = threading.Lock()


def _json_default(value):
    """JSON fallback for dates, Decimals and numpy scalars stored in jsonb columns."""
    import datetime as dt
    from decimal import Decimal

    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _dumps(obj) -> str:
    import json

    return json.dumps(obj, default=_json_default, allow_nan=False)


set_json_dumps(_dumps)


def jsonable(obj):
    """Round-trip through the jsonb encoder: Decimals -> float, dates -> ISO strings, UUIDs -> str."""
    import json
    import uuid

    def default(value):
        if isinstance(value, uuid.UUID):
            return str(value)
        return _json_default(value)

    return json.loads(json.dumps(obj, default=default, allow_nan=False))


def _configure(conn: psycopg.Connection) -> None:
    """Register the pgvector adapter when the extension exists (it does after migration 001)."""
    try:
        from pgvector.psycopg import register_vector

        register_vector(conn)
    except psycopg.ProgrammingError:
        logger.debug("pgvector type not found yet; skipping registration")
    # register_vector may leave a transaction open; pool connections must be idle.
    conn.rollback()


def init_pool(url: Optional[str] = None) -> ConnectionPool:
    """Create the pool (idempotent). `url` defaults to DATABASE_URL."""
    global _pool, _pool_url
    url = url or config.database_url()
    with _lock:
        if _pool is not None and _pool_url == url:
            return _pool
        if _pool is not None:
            _pool.close()
        _pool = ConnectionPool(
            url,
            min_size=config.DB_POOL_MIN_SIZE,
            max_size=config.DB_POOL_MAX_SIZE,
            kwargs={"row_factory": dict_row},
            configure=_configure,
            # Neon closes idle connections; check before handing one out.
            check=ConnectionPool.check_connection,
            open=True,
        )
        _pool_url = url
        return _pool


def pool_ready() -> bool:
    return _pool is not None


def close_pool() -> None:
    global _pool, _pool_url
    with _lock:
        if _pool is not None:
            _pool.close()
        _pool, _pool_url = None, None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """A pooled connection; the pool commits on clean exit and rolls back on error."""
    pool = _pool or init_pool()
    with pool.connection() as conn:
        yield conn


@contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    """A pooled connection inside an explicit transaction block."""
    with connection() as conn:
        with conn.transaction():
            yield conn


def ping() -> bool:
    try:
        with connection() as conn:
            conn.execute("select 1")
        return True
    except Exception as exc:  # reported by /health, never raised
        logger.warning("Database ping failed: %s", exc)
        return False


__all__ = ["Jsonb", "jsonable", "connection", "transaction", "init_pool", "close_pool", "ping"]
