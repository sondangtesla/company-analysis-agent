# Phase 2 Steps: Review Backend + First n8n Workflows

Decisions are listed in `fase2.md` §6 (all approved 2026-12-05). Steps marked **(author)** are configured and tested by the author in n8n; I provide the node guide and an importable draft JSON (`n8n/workflows/`, since 2026-12-05) and review the exported JSON afterwards.

## 2.1 Cleanup of the old design
- Remove `/evaluate`, `/ingest`, `GET /documents/{ticker}`, `/analytics/{ticker}`, `agent.py`, `ingestion.py`, `analytics.py`, the ChromaDB folder and the removed libraries (`fase1.md` §5).
- `docker-compose.yml` / `.env.example`: remove the Tally comment, `NOTION_API_KEY` and the `mcp-gateway` block; add `DIGEST_RECIPIENT`, `DASHBOARD_BASE_URL`, `WEBHOOK_SHARED_SECRET`, `N8N_REVIEW_WEBHOOK_URL`, `GEMINI_API_KEY`, LLM price variables.
- **Verify:** `pytest` passes; `docker compose config` is valid; no import of a removed library remains.

## 2.2 Shared-secret check
- FastAPI dependency that requires `X-Webhook-Secret` on n8n-called write endpoints and on `/mcp`; `httpx` client that sends it on the webhook call.
- **Verify:** unit tests: missing or wrong secret → 401.
- **Depends on:** D2.13.

## 2.3 Output schemas
- `backend/schemas.py`: `WebResearchOut` (articles with relevance, insights, themes, tone, price–news correlation), `DocumentAnalysisOut` ((a)/(b)/(c), figure checks, auditor's opinion, going concern, page citations, "not found"), `AssessmentOut` (fields in `SPEC.md` §5.6), `FailureIn`, `StatusIn`, `DecisionsIn`.
- **Verify:** unit tests for every acceptance-criterion-1 case.
- **Depends on:** D2.15.

## 2.4 Batch creation and hand-off
- `backend/reviews.py`: `POST /reviews` (tickers + modules; `review_type`, `trigger_reason`, `suggested_modules` from the view; events → `in_review`); webhook call; `GET /reviews`, `GET /reviews/{batch_id}`, `POST /reviews/{batch_id}/status`, `GET /reviews/items/{review_id}`.
- **Verify:** integration tests: 409 for a ticker in an unfinished batch; unreachable webhook path; terminated ticker rejected.
- **Depends on:** D2.1, D2.2, D2.3, D2.6, D2.10.

## 2.4b Relationship assessment
- Sheet template: `n8n/templates/relationship_assessment_template.csv` and import guide `docs/guide-relationship-assessment-sheet.md`.
- Migration: `ops.relationship_assessments` (fields per D2.20, `created_at`, `source_sheet_row`); `gold.risk_change_events.event_type` gains `relationship_concern`.
- `POST /relationship-assessments` (1..N sheet rows, per-row result like `POST /watchlist`); the rule of D2.21 opens the event in the same transaction; `GET /companies/{ticker}` returns the assessment history.
- MCP tool `get_relationship_assessment(ticker)` (latest + previous row); the synthesis prompt in Phase 3 must cover it in its own report section.
- **Verify:** unit tests for the event rule (each threshold edge, conditions `no` → HIGH); integration tests for a candidate row rejected (D2.22), a poor row opening one event, the suggestion view picking the event up.
- **Depends on:** D2.20–D2.23.

## 2.5 L2 endpoint, article storage and event study
- `backend/news.py`: store articles (URL unique), map to the ticker, compute t−1→t+1 and t−1→t+5 returns from `silver.price_history` (IDX calendar) plus market-model abnormal returns (D1.24: AR = R − β·R_IHSG, β = `gold.market_signals.beta_1y` of the last session before the article; a migration adds `abnormal_return_t1`, `abnormal_return_t5`, `beta_used` to `rag.news_event_returns`); `POST /reviews/items/{review_id}/web-research` validates, stores, links `review.evidence` and returns the event-study returns.
- **Verify:** unit tests for the event study (publication on a holiday, after the close, no date, missing prices, abnormal return with a known beta, no beta available → abnormal return empty); integration test for a duplicate URL across two tickers (one article, two mappings).
- **Depends on:** D2.14, D2.15.

## 2.6 L3 endpoint
- `POST /reviews/items/{review_id}/document-analysis`: validates, stores `document_analysis`, `notebook_url`, `report_file_name`.
- **Verify:** integration test with a recorded Gemini-style payload; missing notebook URL accepted.

## 2.7 Insights and embeddings
- `backend/insights.py`: embed `finding + why_it_matters` for every L2/L3 insight on storage; similarity search for `search_past_insights`.
- **Verify:** unit test with a mocked embedding client; integration test for "earlier reviews only, same ticker".
- **Depends on:** D2.16.

## 2.8 Assessment, failure and batch completion
- `POST /reviews/items/{review_id}/assessment` (gold numbers injected from the snapshot, module outputs attached, `llm_usage` + cost), `POST /reviews/items/{review_id}/failure`; batch → `awaiting_decision` when every item is finished.
- **Verify:** integration test for a mixed batch (one item failed, others completed).
- **Depends on:** D2.9.

## 2.9 MCP server
- `backend/mcp_server.py` (official `mcp` SDK, streamable HTTP mounted at `/mcp`): `get_review_context` (stores `gold_snapshot`), `get_module_results`, `search_past_insights`, `get_relationship_assessment` (latest + previous row, `null` when none; D2.23).
- **Verify:** test with an MCP client session: tool list, each tool's output shape, secret required.

## 2.10 Digest and decisions
- Digest payload + HTML (Bahasa Indonesia; Needs decision HIGH → LOW, then FYI; score + band, recommendation, headline, key changes, report links, automation note).
- `POST /reviews/{batch_id}/decisions`: final decisions, watchlist status, review dates, events closed, batch `decided` when complete.
- **Verify:** snapshot test of the HTML; integration tests for D2.4–D2.6 and partial submissions.
- **Depends on:** D2.4, D2.5, D2.7, D2.8, D2.11, D2.12.

## 2.11 WF-B Daily pipeline (author)
- Guide: Schedule Trigger (time per D1.15) → HTTP Request `POST /pipeline/run` → Wait → `GET /pipeline/runs/{run_id}` loop → IF failed → Stop and Error.
- **Verify:** manual execution against the local stack; export to `n8n/workflows/wf_b_daily_pipeline.json`; review notes.
- **Depends on:** D2.18.

## 2.12 WF-A Intake (author)
- Guide: Google Sheets Trigger + Manual Trigger → read unprocessed rows → `POST /watchlist` → write `intake_status` / `intake_message` / `processed_at` → `POST /pipeline/run` for new tickers.
- **Verify:** a new row and a bad ticker in the sheet; export to `n8n/workflows/wf_a_intake.json`; review notes.
- **Depends on:** D2.17.

## 2.13 WF-D Errors (author)
- Guide: Error Trigger → Gmail alert; for WF-C failures also `POST /reviews/{batch_id}/status` = `failed`; set as error workflow of WF-A/B (WF-C in Phase 3).
- **Verify:** a deliberately failing execution sends the alert; export to `n8n/workflows/wf_d_errors.json`.
- **Depends on:** D2.19.

## 2.14 Phase report
- `docs/implementation-log.md` and `notes/learning-log.md`, including review notes on WF-A/B/D; stop and wait for the author before Phase 3.
