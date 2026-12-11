# L3 Analyst Approval Implementation Plan

> Progress is tracked with the checkboxes below and summarised in `implementation/roadmap_18dec.md`.

**Goal:** A file the page selection cannot handle goes to Gemini whole only after the analyst approves it.

**Architecture:** Python decides the route of a file and holds the approval rules; n8n asks before sending; the report page records the answer; a small follow-up workflow adds the document to a finished review.

**Spec:** `implementation/l3_approval_design.md`

## Global constraints
- `L3_MAX_FILE_MB` = 25 (1 MB = 1,000,000 bytes), `L3_WHOLE_FILE_QUOTA` = 3 per calendar month at UTC+7.
- Gemini accepts at most 1,000 pages; page cap `L3_PAGE_CAP` = 120.
- Nothing leaves for Gemini (notebook included) while approval is missing.
- Migration 010 is this feature; the comparison migration becomes 011.
- Repository content in English; dashboard text in Bahasa Indonesia; n8n native nodes only.
- Commit only after the author approves; add files by name.

## Review focus
1. A follow-up that dies half way: the first conclusion stays and the ticker can be decided (Task 2).
2. A decision recorded while a request is open or running (Task 2).
3. The Drive folder holds a newer file at approval time (Task 3).
4. Two requests racing for the last quota slot: the count is taken under a lock (Task 2).
5. A cut file that is still over 25 MB (Task 1).

---

### Task 1: Route of a file (with `plan_l3_upgrade.md` Task 2)

**Files:** modify `backend/page_selection.py`, `backend/config.py`, `backend/tests/test_page_selection.py`.

**Interfaces:**
- `unhandled_reason(pages, outline) -> Optional[str]`: `"no_statements"`, `"no_notes"`, `"notes_truncated"` or `None`. Truncated: after the last accepted note's page, a heading numbered last+3 to last+10 exists.
- `route_for(total_pages: int, reason: Optional[str], file_bytes: int, cap: int, max_bytes: int) -> str`: `"cut"` (handled and longer than the cap), otherwise the file goes whole: `"too_big"` (over `max_bytes` or 1,000 pages), `"whole"` (within the cap), `"needs_approval"`.
- `POST /documents/outline` also returns `route`, `reason`, `file_bytes`. `POST /documents/select-pages` returns `too_big: true` when the cut file is over `max_bytes`.

- [x] **Step 1:** Failing tests:

```python
def test_reason_for_a_truncated_note_list():
    pages = report()
    pages[269] += "\n7. SEGMEN OPERASI"            # 5 and 6 unreadable
    assert unhandled_reason(pages, read_outline(pages)) == "notes_truncated"
    assert unhandled_reason(report(), read_outline(report())) is None

@pytest.mark.parametrize("pages,reason,size,expected", [
    (300, None, 40_000_000, "cut"),                # only what is sent counts
    (82, "no_statements", 5_800_000, "whole"),
    (340, "no_statements", 7_200_000, "needs_approval"),
    (340, "no_statements", 25_000_001, "too_big"),
    (1001, "no_notes", 1_000_000, "too_big"),
])
def test_route(pages, reason, size, expected):
    assert route_for(pages, reason, size, 120, 25_000_000) == expected
```

- [x] **Step 2:** Run → fail on import.
- [x] **Step 3:** Implement both functions; `select_pages` does not trim when `unhandled_reason` is set.
- [x] **Step 4:** Run → pass; the eight readable real reports still give reason `None`.

### Task 2: Approval rules, storage and API

**Files:** create `backend/document_approvals.py`, `backend/migrations/010_document_approvals.sql`, `backend/tests/test_document_approvals.py`; modify `backend/reviews.py`, `backend/schemas.py`, `backend/api_models.py`, `backend/main.py`, `backend/config.py`, `.env.example`.

**Interfaces:**
- Table `review.document_approvals`: `review_id` (primary key, references `review.items`), `file_name`, `file_md5`, `page_count`, `size_bytes`, `reason`, `status` (`pending|running|done|failed|declined|closed`), `requested_at`, `approved_at`, `previous_risk_level`, `previous_recommendation`.
- Pure: `month_start(now) -> datetime`; `quota_left(approved: set[str], quota: int) -> int` (distinct md5 approved this month); `refusal(status, batch_status, decided, approved, file_md5, quota) -> Optional[str]`.
- `POST /reviews/items/{review_id}/document-approval-request` (n8n secret) → `{approved: bool}`; `true` while the row is `running` for the same md5.
- `POST /reviews/items/{review_id}/document-approval` `{approve: bool}` (dashboard, like `/decide`): decline updates the diligence gap; approve takes an advisory lock, counts, sets `running`, calls `N8N_FOLLOWUP_WEBHOOK_URL`; a failed call sets `failed`.
- `GET /reviews/items/{review_id}` gains `document_approval` (the row plus `estimated_tokens` = pages × 560 and `quota_left`).
- While the row is `running`: `document-analysis`, `assessment` and `failure` accept the completed item and keep its status `completed`; `assessment` sets `done`; `failure` sets `failed`.
- `record_decisions` refuses a ticker whose row is `running` and closes `pending` rows. A row `running` for 15 minutes is set to `failed` where overdue batches are already expired.
- `store_assessment` writes a gap, not a 409, when a request is `pending` or `declined`.

- [ ] **Step 1:** Failing tests, pure rules:

```python
def test_month_starts_at_utc_plus_7():
    assert month_start(datetime(2026, 12, 31, 18, 0, tzinfo=timezone.utc)).month == 1

def test_same_file_counts_once():
    assert quota_left({"a", "b", "c"}, 3) == 0
    assert refusal("failed", "awaiting_decision", False, {"a", "b", "c"}, "a", 3) is None

@pytest.mark.parametrize("status,batch,decided,approved", [
    ("pending", "awaiting_decision", False, {"a", "b", "c"}),   # allowance used up
    ("pending", "running", False, set()),                       # batch still running
    ("pending", "awaiting_decision", True, set()),              # already decided
    ("declined", "awaiting_decision", False, set()),            # final for this review
])
def test_refused(status, batch, decided, approved):
    assert refusal(status, batch, decided, approved, "new", 3)
```

- [ ] **Step 2:** Run → fail on import.
- [ ] **Step 3:** Migration, pure rules, then the database functions and endpoints.
- [ ] **Step 4:** Pure tests pass. Integration tests for the write rules and the decision interplay (need a working `TEST_DATABASE_URL`).

### Task 3: n8n (with `plan_l3_upgrade.md` Task 4)

**Files:** modify `n8n/workflows/c2_document_analysis.json`; create `n8n/workflows/wf_f_document_followup.json`; extend `docs/n8n-guide-l3-upgrade.md`.

- [ ] **Step 1:** C2: new optional input `approved_file_md5`. Order: reuse → `Download PDF` → `Outline` → `Route` (Switch) → notebook creation only on routes that send. `needs_approval`: request approval; `approved` false → return `awaiting_approval`; the file's md5 differs from `approved_file_md5` → new request. `too_big` → input error asking for a cut file.
- [ ] **Step 2:** WF-F: Webhook (header auth) → review context → Run C2 with the approved md5 → Run C3; C2 or C3 failure → `POST .../failure`.
- [ ] **Step 3 (author):** Import, connect credentials, set `N8N_FOLLOWUP_WEBHOOK_URL`.
- [ ] **Step 4 (author):** With the 340-page sustainability report: one run declined, one approved.

### Task 4: Approval card (with `plan_l3_upgrade.md` Task 5)

**Files:** create `frontend/src/components/report/approval-card.tsx`; modify `report-view.tsx`, `frontend/src/lib/i18n/id.ts`, `api-types.ts` (generated).

- [ ] **Step 1:** `npm run gen:api`.
- [ ] **Step 2:** Card when `document_approval` is present: file, reason, pages, MB, estimated tokens, allowance left, buttons **Setujui kirim utuh** and **Tidak, pakai L1 dan L2 saja**; approve disabled with the renewal month when the allowance is used up; `running` shows progress and refetches; `done` shows the previous risk level and recommendation.
- [ ] **Step 3:** `npm run lint` and `npm run build` → no errors; check pending, declined and done in the browser.
