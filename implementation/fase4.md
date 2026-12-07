# Phase 4: Analyst Dashboard (Next.js)

**Status:** In progress. Decisions D4.1–D4.14 approved 2026-12-07 (§6).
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
| D4.13 | Phase 3 acceptance criteria 2 and 3 | The AKRA + GOTO + WIKA batch is started from the dashboard (also covers criteria 3 and 4 of this phase); AKRA and WIKA are added through the sheet first. Forced validation error: a temporary line in the C1 prompt makes the first answer use an invalid `tone`; the 422 → attempt 2 → `stored` path is observed in n8n, then the prompt is restored and C1 exported again |
| D4.14 | Report page for an unfinished item | Shows the item status and the module outputs stored so far; recommendation and final decision appear once present; no error page |

## 7. Acceptance Criteria

1. `npm run build` and `npm run lint` succeed with no type errors; the API types are generated from the live OpenAPI schema.
2. The four pages render with real data from the local backend.
3. Running a review from page 1 creates a batch and page 3 shows its progress until `awaiting_decision` / `decided`.
4. A digest email link opens the matching report page.

## 8. Phase Report

`docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses).
