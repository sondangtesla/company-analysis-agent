# Phase 3 Steps: n8n Review Workflow

Decisions are listed in `fase3.md` §6 (approved 2026-12-05). Steps marked **(author)** are built by the author in n8n.

Work is split into parts, each ending with a check before the next starts: A decisions · B backend (3.0) · C prompts (3.1) · D C1 · E C2 · F C3 · G WF-C + WF-D branch · H usage/tracing, export review, phase report.

## 3.0 Backend adjustments
- D3.9: `price_news_correlation` moves from `WebResearchOut` to `AssessmentOut`; required when L2 is selected.
- D3.10: `POST /reviews/{batch_id}/email-sent` (shared secret; batch must be `awaiting_decision`).
- D3.11: `POST /reviews/executions/{execution_id}/failed` (shared secret; no change when the batch is no longer processing).
- D3.8: migration `006_review_timeout.sql` (`review.batches.processing_started_at`); overdue processing batches (`REVIEW_TIMEOUT_MINUTES`, default 60) are marked `failed` on batch reads, on batch creation and on `POST /pipeline/run`.
- D3.13: surrounding Markdown code fences stripped from the bodies of the three module-output endpoints.
- **Verify:** unit and integration tests; migration applied to the test branch and Neon main.

## 3.1 Prompts
- `n8n/prompts/web_research.md`, `document_analysis.md`, `synthesis.md`: role, inputs, required checks, output JSON matching the Phase 2 schemas, citation format, "never invent" rules, Bahasa Indonesia output.
- **Verify:** each prompt's example output passes the Phase 2 validation endpoint (dry run with recorded data).

## 3.2 Node guides and credential checklist
- One guide per workflow (C1, C2, C3, WF-C): nodes in order, key settings, expressions, error branches; credential list with where each one is used.

## 3.3 C1 Web research (author)
- Execute Workflow Trigger → AI Agent (OpenAI + Tavily Search tool) → HTTP `web-research` → IF 422 → back to the agent with the errors (max 3) → output.
- **Verify:** run for GOTO; stored articles, insights and event-study returns.
- **Depends on:** D3.2, D3.6, D3.12, D3.13, D3.14.

## 3.4 C2 Document analysis (author)
- Execute Workflow Trigger → IF no `report_location` → gap; file vs folder (D3.5) → Drive download → Gemini (PDF + prompt) → HTTP `document-analysis` (retry on 422) → Gemini Notebook: create notebook, upload PDF, add insights (D3.7) → HTTP update with `notebook_url` (failure tolerated).
- **Verify:** run for WIKA with a real annual report; page numbers spot-checked.
- **Depends on:** D3.1, D3.5, D3.7, D3.14.

## 3.5 C3 Synthesis (author)
- Execute Workflow Trigger → AI Agent (OpenAI + MCP Client Tool, `http://api:8000/mcp`, secret header) → HTTP `assessment` → IF 422 → retry (max 3) → else `failure`.
- **Verify:** run for AKRA (L1 only) and WIKA (all modules).
- **Depends on:** D3.2, D3.9, D3.13.

## 3.6 WF-C Review (author)
- Webhook (secret check) → `GET /reviews/{batch_id}` → status `collecting_evidence` → loop items sequentially (D3.3): C1 / C2 by modules → status `running` → C3 → after the loop `GET /reviews/{batch_id}` (digest) → Gmail send-and-wait form (D3.4) → map answers → `POST /reviews/{batch_id}/decisions`; WF-D as error workflow; timeout (D3.8).
- **Verify:** acceptance criteria 2–4 in `fase3.md` §7.
- **Depends on:** D3.3, D3.4, D3.8, D3.10, D3.11, D3.15.

## 3.7 Token usage and tracing
- Check whether the AI Agent exposes token usage (per run) and whether LangSmith tracing works through n8n environment variables; send `llm_usage` with each output, or document the limitation.
- **Verify:** `llm_usage` present on a stored item, or a documented limitation.

## 3.8 Export and review
- Export every workflow to `n8n/workflows/` (credentials referenced by name only); I review the JSON and record findings.

## 3.9 Phase report
- `docs/implementation-log.md` and `notes/learning-log.md`; stop and wait for the author before Phase 4.
