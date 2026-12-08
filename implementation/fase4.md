# Phase 4: Analyst Dashboard (Next.js)

**Status:** Done 2026-12-08. Decisions D4.1–D4.26 approved 2026-12-07 (§6).
**Planned window:** 9–13 Dec 2026 (pages 1–2 may start once the Phase 1 APIs exist; overlaps with Phase 3)
**Sources:** `SPEC.md` §6, §8 · `keputusan_awal_architecture.md` §6 and Change Log (2026-12-02 entries)

## 1. Goal

The analyst's single screen, in Bahasa Indonesia: monitor the IDX watchlist with scores, inspect a ticker against IHSG, start reviews with module checkboxes, follow batches, and read reports with their final decisions.

## 2. In Scope

Four pages only (MVP guardrail):

| Page | Content |
|---|---|
| 1. Watchlist | Status, total score + band, latest signals, open events, suggested modules, last decision; select tickers + module checkboxes → **Run review** |
| 2. Ticker detail | Price chart with the IHSG comparison line, aspect scores, ratio trends, flags, data-quality issues, review history |
| 3. Review batches | Batch status and per-ticker results |
| 4. Report | Module outputs with citations, L3 checks, event-study results, Gemini Notebook link, recommendation, final decision (the digest email links here) |

## 3. Out of Scope

Authentication, deployment, editing the watchlist from the UI (intake is the spreadsheet only), recording decisions in the UI (the decision maker uses the n8n form), running Next.js in Docker.

## 4. Approved Items Used in This Phase

| Library | Purpose |
|---|---|
| `next` (App Router, TypeScript) | Framework |
| `tailwindcss` + `shadcn/ui` | Styling and components |
| `openapi-typescript` + `openapi-fetch` | Types and client generated from the FastAPI OpenAPI schema |
| `recharts` | Price chart, IHSG line, ratio trends, aspect scores |

- The dashboard calls **FastAPI only** (`http://localhost:8000`, the Docker `api` service).
- Report URL: `/reports/{review_id}` (matches the digest link).
- UI text in Bahasa Indonesia, switchable by configuration for the US version.
- Local demo on port 3000 (`npm run dev`).

## 5. Inputs Needed from the Author

Node.js installed (v26.14.0, npm 11.21.3, checked 2026-12-07); AKRA and WIKA added through the sheet; the guard nodes in C1/C2/C3 (D4.12); the acceptance batch and the forced validation error (D4.13); end-to-end test of dashboard → webhook → WF-C.

## 6. Decisions (approved 2026-12-07)

| ID | Question | Decision |
|---|---|---|
| D4.1 | Node.js version and package manager | Node 26 (installed v26.14.0, LTS line since October 2026), `npm`. Version pinned in `package.json` `engines` and `.nvmrc`. Next.js: latest stable from `create-next-app`, versions pinned in `package.json` |
| D4.2 | Watchlist table columns and filters | Columns: ticker, company, status, score + band, risk signal, market flags, open events, suggested modules, last decision, last reviewed. Filters: status, has suggestion, Altman zone, beta range, relative-drawdown range (D1.25). Sort: suggestions with L3 first, then lowest score |
| D4.3 | Default checkboxes when the analyst selects a ticker | Pre-select the suggested modules; tickers without a suggestion default to L1; at least one module per selected ticker |
| D4.4 | Status refresh for running batches | Poll every 10 s while a batch is not finished |
| D4.5 | Charts on the ticker page | One year of daily closes rebased to 100 with the IHSG line and flag markers; aspect scores as a bar chart; annual + quarterly ratio trends |
| D4.6 | CORS | `CORS_ORIGINS=http://localhost:3000` (replaces `*` in `.env.example`) |
| D4.7 | Visual style | shadcn/ui defaults, light and dark mode; colours: HIGH / weak red, MEDIUM / needs attention amber, LOW / healthy green |
| D4.8 | UI text and number formatting | One dictionary file for UI strings (`id` now, `en` later); Rupiah and percentages formatted with the `id-ID` locale |
| D4.9 | API types | Pydantic response models on the GET endpoints the dashboard uses (`/watchlist`, `/companies/{ticker}`, `/reviews`, `/reviews/{batch_id}`, `/reviews/items/{review_id}`), so `openapi-typescript` produces real types. JSON shape unchanged. Hand-written TypeScript types rejected (against the generated-types guardrail) |
| D4.10 | Quant filters (D1.25) | Client-side filtering of the `GET /watchlist` result (13 tickers); no API change. Altman zone: safe / grey / distress; beta and relative drawdown: min–max inputs |
| D4.11 | Public address for the demo | Stay on `localhost` (`SPEC.md` §10): the demo runs on one machine and the digest email is opened there. No tunnel service. Fallback if the email must open on a phone: ngrok static domain or Cloudflare quick tunnel (not set up) |
| D4.12 | Batch stuck in `running` when a sub-workflow gets no `review_id` | Guard in C1, C2 and C3: an If node "review_id is empty" → Stop and Error node. The error fails the WF-C execution and WF-D fails the batch by execution ID. Native nodes only, no backend change; the D3.8 timeout stays as the safety net |
| D4.13 | Phase 3 acceptance criteria 2 and 3 | The AKRA + GOTO + WIKA batch is started from the dashboard (also covers criteria 3 and 4 of this phase); AKRA and WIKA are added through the sheet first. Forced validation error: a temporary line in the C1 prompt makes the first answer return an empty `main_themes` list (applied in part G: `overall_tone` is free text, so an invalid tone cannot be forced); the 422 → attempt 2 → `stored` path is observed in n8n, then the prompt is restored and C1 exported again |
| D4.14 | Report page for an unfinished item | Shows the item status and the module outputs stored so far; recommendation and final decision appear once present; no error page |
| D4.15 | Gemini overloaded or connection closed in C2 (seen in the acceptance batch, approved 2026-12-07) | Option A: the error output of `Analyze report` goes to `Transient Gemini error?` (If: message matches 503 / overloaded / connection / timeout / 429 too many requests, and round < 3; 429 added after the second acceptance batch) → `Wait 60 s` → `Next Gemini round` → `Build prompt`; other errors (e.g. 400 bad request) and the third round fail the item as before. The node's own Retry On Fail stays (5 tries, 5 s; n8n caps the wait at 5 s, so the 30 s in the Phase 3 guide was not possible) |
| D4.16 | Dashboard in Docker (asked by the author, approved 2026-12-07) | Option A: service `dashboard` in `docker-compose.yml` (`restart: unless-stopped`, port 3000), `frontend/Dockerfile` with a two-stage production build (`node:26-alpine`, `output: "standalone"`, `node server.js`); `NEXT_PUBLIC_*` as build args; rebuild with `docker compose up -d --build dashboard`; `npm run dev` stays for development |
| D4.17 | Gemini model for L3 (author's decision, 2026-12-07; deviation from D3.1) | `gemini-2.5-flash` instead of `gemini-3.5-flash`: the 3.5 model hit its request limit (429) during the acceptance batches. **Reverted 2026-12-08:** `gemini-2.5-flash` answered 404 (model no longer served for this key), so C2 is back on `gemini-3.5-flash` (D3.1); its 429 limit had reset and D4.15 now retries 429 |
| D4.18 | Visual redesign (author's request 2026-12-08, approved) | Concept "decision slip": each ticker as a slip with a condensed bold ticker code (Instrument Sans, `wdth` axis) and a thick left rule in its risk colour; one type family with tabular figures; palette ink `#1B2633`, paper `#EEF1F5`, sheet `#FFFFFF`, rule `#D3DAE3`, action `#2C4A8C`, risk `#B42318` / `#B54708` / `#067647` (always with a text label); sentence-case labels; same system in dashboard, email and decision page; dark mode keeps following the OS (D4.7) |
| D4.19 | Digest email and decision form (approved 2026-12-08) | Option B: the backend renders the full HTML email; WF-C sends it with Gmail *Send* (no Send and Wait) and ends; the email button opens the dashboard page `/batches/{batch_id}/decide`, which saves through a new endpoint without the n8n secret (`POST /reviews/{batch_id}/decide`, like `POST /reviews`); `decided_by` = `DIGEST_RECIPIENT`; SPEC §5.7 changes |
| D4.20 | Cancel a running batch (approved 2026-12-08) | Option A: button on the batch page → `POST /reviews/{batch_id}/cancel`; the backend stops the WF-C execution through the n8n public API (`POST /api/v1/executions/{id}/stop`, sub-workflows stop with it) using `N8N_API_KEY`, then sets the batch and its unfinished items to the new status `cancelled` (migration 007) |
| D4.21 | L1 shown and review kept when L3 fails (approved 2026-12-08) | A: the report API returns `gold` (L1 numbers from the stored gold snapshot) so the report page shows L1 even when the synthesis did not run. B: a C2 failure (`step = document_analysis`) is stored in the new column `review.items.document_analysis_error` (migration 008) and the item stays running; WF-C sends both outputs of `C2 failed?` to C3, which writes the verdict with the diligence gap "Annual report analysis failed: …" |
| D4.22 | Reuse the stored L3 result for an unchanged PDF (approved 2026-12-08) | 1a + 2a: C2 reads the Drive `md5Checksum` of the chosen PDF and calls `POST /reviews/items/{review_id}/document-analysis/reuse`; when the same ticker has a stored analysis of a PDF with the same checksum, it is copied (with its notebook link) and neither Gemini Notebook nor Gemini is called. Migration 009 adds `review.items.report_file_md5` and `document_analysis_reused_from`; findings are not copied into `rag.insights` (the source review's ones stay searchable); the report shows where the result came from |
| D4.23 | Ticker deleted from the sheet stays in the database (approved 2026-12-08) | H1-a: one-off cleanup, no delete endpoint and no automatic sync. `backend/remove_ticker.py` (`python -m remove_ticker <TICKER> [--apply]`) deletes a ticker with its market and financial data and refuses one with review history; BBCA removed on 2026-12-08. README states that deleting a sheet row does not delete database data |
| D4.24 | WF-C stopped quietly when a sub-workflow returned nothing (approved 2026-12-08) | H2-b: `Run C1/C2/C3` set to Always Output Data; an If per call checks `status`; an empty C1 or C3 result posts a failure for the item and the loop goes on; an empty C2 result is posted as an L3 failure (`step = document_analysis`, D4.21) and the item continues to C3 |
| D4.25 | Temporary model deviation for the part 5 tests (approved 2026-12-08) | C2 `Analyze report` runs `models/gemini-3.5-flash-lite` while the free quota of `gemini-3.5-flash` returns 429. Option a: when C2 goes back to `gemini-3.5-flash`, the `report_file_md5` of every L3 result produced by Flash-Lite is cleared, so those results stay readable but are never reused (D4.22); no code change |
| D4.26 | Risk flags in the UI language (part H, 2026-12-08) | The stored flag messages stay English (pipeline output, also read by the agents); the dashboard shows an Indonesian label per flag code and an Indonesian sentence with the numbers read from the stored message (`frontend/src/lib/flags.ts`, dictionary `t.flag`); an unknown code or message falls back to the stored text |

## 7. Acceptance Criteria

1. `npm run build` and `npm run lint` succeed with no type errors; the API types are generated from the live OpenAPI schema.
2. The four pages render with real data from the local backend.
3. Running a review from page 1 creates a batch and page 3 shows its progress until `awaiting_decision` / `decided`.
4. A digest email link opens the matching report page.

## 8. Phase Report

`docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses).
