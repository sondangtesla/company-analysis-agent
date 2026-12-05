# Phase 2: Review Backend (Workflow 2, Python side) + First n8n Workflows

**Status:** **Complete 2026-12-05** (open item: observe one WF-D alert email). Decisions D2.1–D2.23 taken 2026-12-05 (D2.17 amended the same day after testing). Python steps 2.1–2.10 implemented and tested; WF-D, WF-B and WF-A built from the drafts, tested, published and exported by the author, reviewed in `docs/implementation-log.md`.
**Planned window:** 6–9 Dec 2026
**Sources:** `SPEC.md` §5, §7, §8 · `keputusan_awal_architecture.md` §4 and Change Log (2026-11-27 n8n-first entry, 2026-12-02 entries)

## 1. Goal

Everything Python must provide for an analyst-triggered review exists and is tested: batch creation with the hand-off to n8n, validated endpoints for each module output (with article storage and the event study), insight embeddings, the MCP server for the synthesis agent, the digest and the decision recording. In parallel the author builds the first three n8n workflows against the Phase 1 API.

## 2. In Scope

**Python (generated, reviewed by the author)**
- Pydantic schemas: L2 web-research output, L3 document-analysis output, final assessment (candidate/partner recommendation enums, conditions rule), failure, status, decisions.
- `POST /reviews` (+ webhook call to n8n), `GET /reviews`, `GET /reviews/{batch_id}` (with digest payload + HTML when complete), `POST /reviews/{batch_id}/status`, `GET /reviews/items/{review_id}`, `POST /reviews/items/{review_id}/web-research`, `POST /reviews/items/{review_id}/document-analysis`, `POST /reviews/items/{review_id}/assessment`, `POST /reviews/items/{review_id}/failure`, `POST /reviews/{batch_id}/decisions`.
- `news.py`: article storage (URL de-duplication), ticker mapping, event study into `rag.news_event_returns`, including abnormal returns (D1.24: AR = R − β·R_IHSG, β = `beta_1y` before the article; migration adds `abnormal_return_t1`, `abnormal_return_t5`, `beta_used`).
- `insights.py`: embeddings (`text-embedding-3-small` through `openai`) into `rag.insights`, similarity search.
- **Relationship assessment (approved 2026-12-05):** internal performance of active partners during the relationship. Sheet tab `relationship_assessment` → `POST /relationship-assessments` → new table `ops.relationship_assessments` (history, append-only); a poor assessment opens a new change event `relationship_concern`; the latest assessment is passed to the synthesis agent and shown in the report and on the company page. Not part of the 0–100 score.
- `mcp_server.py`: `get_review_context`, `get_module_results`, `search_past_insights`, `get_relationship_assessment` at `/mcp` (streamable HTTP).
- Digest HTML (Bahasa Indonesia) built by FastAPI.
- Shared-secret check on n8n-called endpoints.
- Removal of the old code: `/evaluate`, `/ingest`, `GET /documents/{ticker}`, `agent.py`, `ingestion.py`, `analytics.py` (logic already ported in Phase 1) and the removed libraries.
- `docker-compose.yml` / `.env.example`: remove leftovers (Tally comment, `NOTION_API_KEY`, `mcp-gateway`), add `DIGEST_RECIPIENT`, `DASHBOARD_BASE_URL`, `WEBHOOK_SHARED_SECRET`, `N8N_REVIEW_WEBHOOK_URL`, `GEMINI_API_KEY`.

**n8n (built by the author, with node-by-node guides from me)**
- **WF-B Daily pipeline**, **WF-A Intake** (also reads the `relationship_assessment` tab), **WF-D Errors**; exported to `n8n/workflows/` and reviewed.

## 3. Out of Scope

WF-C Review and its sub-workflows, the agent prompts (Phase 3); the dashboard (Phase 4).

## 4. Approved Items Used in This Phase

- Modules L1/L2/L3 as checkboxes; gold numbers always passed as context; insights (not scores) from L2; event study t−1→t+1 and t−1→t+5; L3 by Gemini with figure, auditor's-opinion and going-concern checks.
- Every AI output validated in Python; 422 with errors; n8n retries up to 3 times, then reports a failure.
- pgvector stores insights for `search_past_insights`.
- Recommendations: candidate → `PROCEED` | `PROCEED_WITH_CONDITIONS` | `DO_NOT_PROCEED`; partner → `CONTINUE` | `CONTINUE_WITH_CONDITIONS` | `TERMINATE`; conditions required only for `*_WITH_CONDITIONS`.
- `trigger_reason`: `new_candidate` | `change_detected` | `weak_fundamentals` | `quarterly` | `analyst_manual`; `terminated` tickers cannot be reviewed.
- Relationship assessment for active partners, with the `relationship_concern` event (approved 2026-12-05; details in D2.20–D2.23).
- Dashboard → FastAPI only; FastAPI → n8n webhook (`N8N_REVIEW_WEBHOOK_URL`, `http://n8n:5678/...` inside Docker).
- One digest email per batch in Bahasa Indonesia with total score + band; no notification emails.

## 5. Inputs Needed from the Author

`OPENAI_API_KEY` in `.env`; Google OAuth credentials connected in n8n for Sheets and Gmail (for WF-A and WF-D); the intake Google Sheet with the tabs `watchlist_intake` and `relationship_assessment` (2–3 example assessments for the demo, e.g. EXCL with late payments).

## 6. Decisions (all approved 2026-12-05)

| ID | Question | Decision |
|---|---|---|
| D2.1 | Hand-off between FastAPI and n8n | `POST /reviews` creates the batch (`queued`) and calls the n8n webhook with `batch_id`; n8n reads `GET /reviews/{batch_id}`, reports `collecting_evidence` / `running` through `POST /reviews/{batch_id}/status`; the batch becomes `awaiting_decision` automatically when every item is completed or failed |
| D2.2 | n8n webhook unreachable | The batch stays `queued` with `error_message`; `POST /reviews` still returns 201 with a warning; retry through a new `POST /reviews/{batch_id}/dispatch` |
| D2.3 | `review_type` derivation | `candidate` if `relationship_status = 'candidate'`, `partner` if `active_partner` |
| D2.4 | Watchlist status after a decision | `PROCEED*` → `active_partner`; `DO_NOT_PROCEED` → stays `candidate`; `CONTINUE*` → stays `active_partner`; `TERMINATE` → `terminated` (+ `terminated_at`) |
| D2.5 | `last_reviewed_at` / `next_quarterly_review_at` | Both set at decision time; next review = decided_at + 90 days for active partners, null otherwise |
| D2.6 | Change-event lifecycle | `open` → `in_review` when the ticker enters a batch (linked to the `review_id`) → `closed` at decision |
| D2.7 | Digest HTML | Built by FastAPI from one template (Bahasa Indonesia), returned in `GET /reviews/{batch_id}`; n8n only sends it |
| D2.8 | Report links in the email | `DASHBOARD_BASE_URL` (default `http://localhost:3000`) + `/reports/{review_id}` |
| D2.9 | `llm_usage` cost | n8n sends token counts when available; cost from env prices (`LLM_PRICE_INPUT_PER_1M`, `LLM_PRICE_OUTPUT_PER_1M`, `GEMINI_PRICE_INPUT_PER_1M`, `GEMINI_PRICE_OUTPUT_PER_1M`, `EMBEDDING_PRICE_PER_1M`) |
| D2.10 | Ticker already in an unfinished batch | `POST /reviews` rejects it (409, listing the tickers) |
| D2.11 | Partial decisions | Allowed; the batch becomes `decided` when every item has a final decision |
| D2.12 | `decided_by` | Sent by n8n from the form (responder's email when available, else `DIGEST_RECIPIENT`) |
| D2.13 | Security between FastAPI and n8n | Shared secret header `X-Webhook-Secret` (`WEBHOOK_SHARED_SECRET`): FastAPI sends it on the webhook call and requires it on every n8n-called write endpoint and on `/mcp` |
| D2.14 | Article without a publication date | Stored and mapped; event-study returns left empty and the insight marked "no date" |
| D2.15 | L2 output limits | 3–10 insights per review; each insight needs a source URL from the article list; relevance score 0–1 per article, articles below 0.5 excluded from insights |
| D2.16 | `search_past_insights` | Same ticker only, earlier reviews only, top 5 by cosine similarity, with review date and module |
| D2.17 | WF-A intake trigger and sheet layout | Google Sheets Trigger (row added/updated) + manual trigger; one spreadsheet, tab `watchlist_intake`, header exactly as `SPEC.md` §4.1; a row is unprocessed when `processed_at` is empty or older than its last edit. **Amended 2026-12-05 (author):** a row is unprocessed when `processed_at` is empty; the trigger only signals a change and WF-A re-reads the tab, because the trigger turns `0` into an empty cell; to resubmit, clear the write-back columns and use Manual run |
| D2.18 | WF-B polling | Poll every 30 s, timeout 30 min; a 409 waits for the running run |
| D2.19 | WF-D alert channel | Email to `DIGEST_RECIPIENT` with workflow name, failing node and execution URL; marks the batch `failed` when WF-C fails |
| D2.20 | Relationship assessment fields | Sheet tab `relationship_assessment`, user columns: `ticker`, `period` (`YYYYQn`, e.g. `2026Q4`), `payment_timeliness` (1–5), `delivery_quality` (1–5), `incident_count` (integer ≥ 0), `previous_conditions_met` (`yes` / `partial` / `no` / `n/a`), `notes` (free text, optional), `assessor`. Columns written back by n8n: `intake_status` (`added` / `error`), `intake_message`, `processed_at`. `ops.relationship_assessments` is append-only; a resubmitted ticker + period is stored as a new row and the newest row wins |
| D2.21 | Rule and severity of `relationship_concern` | HIGH when `previous_conditions_met = no` (view suggests `L1,L2,L3`); otherwise MEDIUM when `payment_timeliness ≤ 2`, `delivery_quality ≤ 2` or `incident_count ≥ 3` (view suggests `L1,L2`); one event per new poor assessment row, opened in the same transaction; the suggestion view itself is unchanged |
| D2.22 | Who may be assessed | Active partners only; rows for candidates, terminated or unknown tickers get `intake_status = error` with a message |
| D2.23 | Missing assessment in a partner review | The review runs; `get_relationship_assessment` returns `null` (not an error); the report states that no internal assessment is available |

## 7. Acceptance Criteria

1. Schema validation rejects partner enums on candidate reviews (and vice versa), missing conditions on `*_WITH_CONDITIONS`, L2 insights without a listed source, and L3 output without page numbers or "not found".
2. With n8n replaced by test calls, a batch with L1/L2/L3 items reaches `awaiting_decision`, stores module outputs, articles, event-study returns, insights with embeddings, `gold_snapshot` and the assessment; the digest HTML is returned.
3. The four MCP tools work through an MCP client test (including the shared secret) and `search_past_insights` returns earlier insights only.
4. Decisions update watchlist status, events and review dates per D2.4–D2.6.
5. The old code and removed libraries are gone; `pytest` and `pytest -m integration` pass.
6. The author's WF-A, WF-B and WF-D run against the local stack and are exported to `n8n/workflows/`; review notes are recorded.

## 8. Phase Report

`docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses), including the review notes on the author's workflows.
