# Phase 4: Analyst Dashboard (Next.js)

**Status:** Planned. The open decisions in §6 are asked at the start of the phase.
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

Node.js installed (version per D4.1); end-to-end test of dashboard → webhook → WF-C.

## 6. Open Decisions

| ID | Question | Recommendation |
|---|---|---|
| D4.1 | Node.js version and package manager | Node 22 LTS, `npm` |
| D4.2 | Watchlist table columns and filters | Columns: ticker, company, status, score + band, risk signal, market flags, open events, suggested modules, last decision, last reviewed. Filters: status, has suggestion, Altman zone, beta range, relative-drawdown range (D1.25). Sort: suggestions with L3 first, then lowest score |
| D4.3 | Default checkboxes when the analyst selects a ticker | Pre-select the suggested modules; tickers without a suggestion default to L1 |
| D4.4 | Status refresh for running batches | Poll every 10 s while a batch is not finished |
| D4.5 | Charts on the ticker page | One year of daily closes rebased to 100 with the IHSG line and flag markers; aspect scores as a bar chart; annual + quarterly ratio trends |
| D4.6 | CORS | FastAPI `CORS_ORIGINS=http://localhost:3000` |
| D4.7 | Visual style | shadcn/ui defaults, light and dark mode; colours: HIGH / weak red, MEDIUM / needs attention amber, LOW / healthy green |
| D4.8 | UI text and number formatting | One dictionary file for UI strings (`id` now, `en` later); Rupiah and percentages formatted with the `id-ID` locale |

## 7. Acceptance Criteria

1. `npm run build` and `npm run lint` succeed with no type errors; the API types are generated from the live OpenAPI schema.
2. The four pages render with real data from the local backend.
3. Running a review from page 1 creates a batch and page 3 shows its progress until `awaiting_decision` / `decided`.
4. A digest email link opens the matching report page.

## 8. Phase Report

`docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses).
