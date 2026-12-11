"""Rules for sending a file whole to Gemini (implementation/l3_approval_design.md)."""
from datetime import datetime, timezone

import pytest

from document_approvals import month_start, quota_left, refusal


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def test_month_starts_at_utc_plus_7():
    # 18:00 UTC on 31 December is already 1 January in Jakarta
    assert month_start(utc(2026, 12, 31, 18, 0)) == utc(2026, 12, 31, 17, 0)
    assert month_start(utc(2026, 12, 31, 16, 59)) == utc(2026, 11, 30, 17, 0)


def test_quota_counts_distinct_files_and_never_goes_below_zero():
    assert quota_left(set(), 3) == 3
    assert quota_left({"a", "b"}, 3) == 1
    assert quota_left({"a", "b", "c", "d"}, 3) == 0


def test_a_file_already_approved_this_month_does_not_count_again():
    assert refusal("failed", "awaiting_decision", False, {"a", "b", "c"}, "a", 3) is None


def test_a_pending_request_can_be_approved():
    assert refusal("pending", "awaiting_decision", False, {"a"}, "new", 3) is None


@pytest.mark.parametrize("status,batch,decided,approved,message", [
    ("pending", "awaiting_decision", False, {"a", "b", "c"}, "used up"),
    ("pending", "running", False, set(), "batch is running"),
    ("pending", "awaiting_decision", True, set(), "already decided"),
    ("declined", "awaiting_decision", False, set(), "request is declined"),
    ("running", "awaiting_decision", False, set(), "request is running"),
    ("done", "awaiting_decision", False, set(), "request is done"),
    ("closed", "awaiting_decision", False, set(), "request is closed"),
])
def test_refused(status, batch, decided, approved, message):
    assert message in refusal(status, batch, decided, approved, "new", 3)
