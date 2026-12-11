"""Analyst approval for a report the page selection cannot handle (implementation/l3_approval_design.md).

Such a file goes to Gemini whole only after the analyst approves it, at most `L3_WHOLE_FILE_QUOTA` different files per
calendar month. The table holds one row per review and requested file; the newest request is the current one.
The rules are pure functions; the rest reads and writes the table inside the caller's transaction.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import config
from db import Jsonb

TOKENS_PER_PAGE = 560     # estimate shown to the analyst before approving
GAP_PENDING = "Document analysis is waiting for analyst approval; this conclusion does not use the document."
GAP_RUNNING = "The approved document is being analysed; this conclusion does not use it yet."
GAP_DECLINED = "The analyst declined to send the document to the model; this review does not use it."
GAP_FAILED = "The document analysis after approval failed; this conclusion does not use the document."
GAPS = (GAP_PENDING, GAP_RUNNING, GAP_DECLINED, GAP_FAILED)
UNRESOLVED = ("pending", "running", "failed")    # the decision and its email wait for these

JAKARTA = timezone(timedelta(hours=7))   # the month of the allowance; Indonesia has no daylight saving time


def month_start(now: datetime) -> datetime:
    """First moment of the calendar month of `now` (timezone-aware), in Jakarta time."""
    return now.astimezone(JAKARTA).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def quota_left(approved: set[str], quota: int) -> int:
    """`approved` holds the md5 of every file approved this month."""
    return max(quota - len(approved), 0)


def refusal(status: str, batch_status: str, decided: bool, approved: set[str], file_md5: str,
            quota: int) -> Optional[str]:
    """Why a request cannot be approved now, or None when it can."""
    if decided:
        return "This ticker is already decided"
    if batch_status != "awaiting_decision":
        return f"Approval needs a batch awaiting a decision; the batch is {batch_status}"
    if status not in ("pending", "failed"):          # failed: the same file may be tried again
        return f"The request is {status}"
    if file_md5 not in approved and not quota_left(approved, quota):
        return f"The monthly allowance of {quota} whole files is used up"
    return None


# ---------------------------------------------------------------------------
# Stored requests
# ---------------------------------------------------------------------------
def current(conn, review_id) -> Optional[dict[str, Any]]:
    return conn.execute("select * from review.document_approvals where review_id = %s "
                        "order by requested_at desc limit 1", (review_id,)).fetchone()


def open_documents(conn, batch_id) -> dict[Any, str]:
    """review_id -> status of every completed, undecided item whose current request is still unresolved."""
    rows = conn.execute(
        """select i.review_id, c.status from review.items i
           cross join lateral (select status from review.document_approvals a where a.review_id = i.review_id
                               order by a.requested_at desc limit 1) c
           where i.batch_id = %s and i.status = 'completed' and i.final_decision is null and c.status = any(%s)""",
        (batch_id, list(UNRESOLVED))).fetchall()
    return {row["review_id"]: row["status"] for row in rows}


def approved_this_month(conn) -> set[str]:
    rows = conn.execute("select distinct file_md5 from review.document_approvals where approved_at >= %s",
                        (month_start(datetime.now(timezone.utc)),)).fetchall()
    return {row["file_md5"] for row in rows}


def set_status(conn, review_id, file_md5: str, status: str) -> None:
    conn.execute("update review.document_approvals set status = %s where review_id = %s and file_md5 = %s",
                 (status, review_id, file_md5))


def set_gap(conn, review_id, text: Optional[str]) -> None:
    """Replace the approval gap of the stored report (None removes it); nothing happens before there is a report."""
    row = conn.execute("select report from review.items where review_id = %s", (review_id,)).fetchone()
    if row is None or row["report"] is None:
        return
    gaps = [gap for gap in row["report"].get("diligence_gaps", []) if gap not in GAPS]
    conn.execute("update review.items set report = %s where review_id = %s",
                 (Jsonb({**row["report"], "diligence_gaps": gaps + ([text] if text else [])}), review_id))


def expire_stuck(conn) -> None:
    """A follow-up still running after the timeout counts as failed, so the ticker can be decided."""
    rows = conn.execute(
        """update review.document_approvals set status = 'failed'
           where status = 'running' and approved_at < now() - make_interval(mins => %s)
           returning review_id""", (config.DOCUMENT_FOLLOWUP_TIMEOUT_MINUTES,)).fetchall()
    for row in rows:
        set_gap(conn, row["review_id"], GAP_FAILED)


def view(conn, item: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The current request as the report page shows it; `item` carries status, batch_status and final_decision."""
    row = current(conn, item["review_id"])
    if row is None:
        return None
    approved = approved_this_month(conn)
    decided = item["final_decision"] is not None

    def possible(used: set[str]) -> bool:
        return item["status"] == "completed" and refusal(
            row["status"], item["batch_status"], decided, used, row["file_md5"], config.L3_WHOLE_FILE_QUOTA) is None

    return {**{key: row[key] for key in ("file_name", "page_count", "size_bytes", "reason", "status", "requested_at",
                                         "approved_at", "previous_risk_level", "previous_recommendation")},
            "estimated_tokens": row["page_count"] * TOKENS_PER_PAGE,
            "quota_left": quota_left(approved, config.L3_WHOLE_FILE_QUOTA),
            "can_approve": possible(approved), "can_decline": possible(set())}
