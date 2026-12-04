"""Load the seed watchlist (D1.3) through the same upsert used by POST /watchlist.

    python -m seed.load_seed                 # SEED_FILE from configuration
    python -m seed.load_seed path/to/file.csv
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

import config
import watchlist


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(handle)]


def load(path: Optional[Path] = None) -> Counter:
    rows = read_rows(path or config.SEED_FILE)
    results = watchlist.upsert_rows(rows, added_via="api")
    for r in results:
        print(f"{r.ticker or '?':10} {r.intake_status:15} {r.intake_message}")
    return Counter(r.intake_status for r in results)


def main(argv: list[str]) -> int:
    counts = load(Path(argv[0]) if argv else None)
    print(", ".join(f"{count} {status}" for status, count in sorted(counts.items())))
    return 0 if counts.get("error", 0) == 0 and counts.get("invalid_ticker", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
