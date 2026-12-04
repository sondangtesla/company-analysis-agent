"""Apply numbered SQL migrations in order.

    python -m migrate                         # target DATABASE_URL
    python -m migrate --database-url <url>    # e.g. the Neon test branch

Each file runs in its own transaction and is recorded in ops.schema_migrations; applied files are skipped.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional

import psycopg

import config

logger = logging.getLogger("migrate")
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))


def applied_versions(conn: psycopg.Connection) -> set[str]:
    exists = conn.execute("select to_regclass('ops.schema_migrations') is not null").fetchone()[0]
    if not exists:
        return set()
    return {row[0] for row in conn.execute("select version from ops.schema_migrations")}


def migrate(database_url: Optional[str] = None) -> list[str]:
    """Apply pending migrations; return the versions applied in this call."""
    url = database_url or config.database_url()
    applied_now: list[str] = []
    with psycopg.connect(url) as conn:
        done = applied_versions(conn)
        conn.commit()
        for path in migration_files():
            version = path.stem
            if version in done:
                continue
            logger.info("Applying %s", path.name)
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute("insert into ops.schema_migrations (version) values (%s)", (version,))
            applied_now.append(version)
    return applied_now


def main(argv: Optional[list[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", help="Target database (default: DATABASE_URL)")
    args = parser.parse_args(argv)
    applied = migrate(args.database_url)
    print(f"Applied {len(applied)} migration(s): {', '.join(applied) or 'none (up to date)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
