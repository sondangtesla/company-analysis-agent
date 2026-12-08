"""Remove a ticker that was deleted from the intake sheet (decision H1-a, 2026-12-08).

    python -m remove_ticker BBCA            # show what would be deleted
    python -m remove_ticker BBCA --apply    # delete it

WF-A only adds and updates watchlist rows; deleting a row from the sheet does not delete anything in the
database. This one-off tool removes the ticker and its market and financial data. It refuses a ticker
that has review history (review items or relationship assessments): those records are kept.
Shared fetch logs (bronze.price_fetches, one row per run for many tickers) are not touched.
"""
from __future__ import annotations

import argparse
import sys

import db
from watchlist import normalize_symbol

# Children first, so foreign keys never block a delete.
TABLES = (
    "silver.data_quality_issues",
    "silver.financial_line_items",
    "silver.price_history",
    "silver.company_profiles",
    "gold.market_signals",
    "gold.financial_ratios",
    "gold.quant_scores",
    "gold.evaluation_baselines",
    "gold.risk_change_events",
    "bronze.statement_fetches",
    "ops.watchlist",
)
HISTORY = ("review.items", "ops.relationship_assessments")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ticker")
    parser.add_argument("--apply", action="store_true", help="delete; without it only counts are shown")
    args = parser.parse_args(argv)
    ticker = normalize_symbol(args.ticker)

    with db.transaction() as conn:
        for table in HISTORY:
            n = conn.execute(f"select count(*) as n from {table} where ticker = %s", (ticker,)).fetchone()["n"]
            if n:
                print(f"{ticker} has {n} row(s) in {table}; review history is kept, nothing deleted.")
                return 1
        for table in TABLES:
            if args.apply:
                n = conn.execute(f"delete from {table} where ticker = %s", (ticker,)).rowcount
            else:
                n = conn.execute(f"select count(*) as n from {table} where ticker = %s", (ticker,)).fetchone()["n"]
            print(f"{table}: {n}")
    print("deleted" if args.apply else "dry run: add --apply to delete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
