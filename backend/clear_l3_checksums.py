"""Clear the L3 checksums of results made with Gemini Flash-Lite (decision D5.6, 2026-12-08).

    python -m clear_l3_checksums            # show the rows that would be cleared
    python -m clear_l3_checksums --apply    # clear them

A stored L3 result is reused when the same ticker and PDF checksum come back (D4.22). Results made with
`gemini-3.5-flash-lite` during the Phase 4 tests (D4.25) must not be reused once C2 runs `gemini-3.5-flash`
again. This tool sets `report_file_md5` to null on those rows and on rows reused from them, so the next
review of that PDF calls Gemini again. The analysis results themselves are kept for history.
"""
from __future__ import annotations

import argparse
import sys
from typing import Iterable, Optional

import db

MODEL_MARKER = "flash-lite"


def gemini_models(llm_usage: Optional[dict]) -> list[str]:
    """Gemini model names recorded in an item's llm_usage (None when n8n sent no model)."""
    return [c.get("model") for c in (llm_usage or {}).get("calls", []) if c.get("provider") == "gemini"]


def pick(rows: Iterable[dict], marker: str = MODEL_MARKER) -> list[dict]:
    """Rows to clear: a Gemini model containing `marker`, or reused (directly or in a chain) from such a row."""
    rows = list(rows)
    chosen = {r["review_id"] for r in rows
              if any(marker in (m or "") for m in gemini_models(r["llm_usage"]))}
    added = True
    while added:                                  # follow reuse chains to a fixed point
        added = False
        for r in rows:
            if r["review_id"] not in chosen and r["document_analysis_reused_from"] in chosen:
                chosen.add(r["review_id"])
                added = True
    return [r for r in rows if r["review_id"] in chosen]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="clear; without it the rows are only listed")
    args = parser.parse_args(argv)

    with db.transaction() as conn:
        rows = conn.execute(
            """select review_id, ticker, report_file_name, report_file_md5, document_analysis_reused_from, llm_usage
               from review.items where report_file_md5 is not null order by created_at""").fetchall()
        targets = pick(rows)
        kept = [r for r in rows if r not in targets]

        for label, group in (("clear", targets), ("keep", kept)):
            for r in group:
                models = ", ".join(m or "unknown" for m in gemini_models(r["llm_usage"])) or "none (reused)"
                origin = r["document_analysis_reused_from"] or "-"
                print(f"{label}  {r['ticker']:<6} {r['review_id']}  file={r['report_file_name']}  "
                      f"gemini={models}  reused_from={origin}")

        if args.apply and targets:
            conn.execute("update review.items set report_file_md5 = null where review_id = any(%s)",
                         ([r["review_id"] for r in targets],))
    print(f"{len(targets)} to clear, {len(kept)} kept")
    print("cleared" if args.apply else "dry run: add --apply to clear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
