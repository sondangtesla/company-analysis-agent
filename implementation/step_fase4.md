# Phase 4 Steps: Analyst Dashboard (Next.js)

Decisions D4.1–D4.14 are in `fase4.md` §6 (approved 2026-12-07). Work is done part by part: A decisions, B backend preparation (4.2 backend half), C scaffold + API client (4.1, 4.2), D page 1 (4.3), E page 2 (4.4), F pages 3 and 4 (4.5, 4.6), G Phase 3 carry-overs (4.7), H finishing and report (4.8, 4.9).

## 4.1 Scaffold
- `frontend/`: Next.js App Router + TypeScript + Tailwind; `shadcn/ui` init; base layout with navigation (Watchlist, Batches); UI string dictionary (`id`).
- Env: `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`).
- **Verify:** `npm run dev` serves the empty layout; `npm run build` passes.
- **Depends on:** D4.1, D4.7, D4.8.
- **Done 2026-12-07:** Next.js 16.5.0 (Cache Components on by default), shadcn/ui default style `base-nova` (Base UI primitives, `cn` package). Dark mode follows the OS setting through a `prefers-color-scheme` variant, so no theme-toggle dependency is added. Data is loaded in the browser (CORS per D4.6) with `src/hooks/use-api.ts`.

## 4.2 API types and client
- Backend first (D4.9): Pydantic response models on `GET /watchlist`, `/companies/{ticker}`, `/reviews`, `/reviews/{batch_id}`, `/reviews/items/{review_id}`; JSON shape unchanged (tests confirm).
- Script `npm run gen:api` → `openapi-typescript` from `http://localhost:8000/openapi.json` into `frontend/src/lib/api-types.ts`; typed client with `openapi-fetch`.
- Backend CORS per D4.6 (`.env.example`: `CORS_ORIGINS=http://localhost:3000`).
- **Verify:** type generation succeeds against the running `api` container; `npm run build` type-checks.
- **Depends on:** D4.6, D4.9.

## 4.3 Page 1: Watchlist
- Table (D4.2) with the quant filters (D1.25: Altman zone, beta range, relative-drawdown range, from `GET /watchlist`), row selection, module checkboxes per selected row (D4.3), "Run review" → `POST /reviews`, then navigate to the new batch; error display for 409 cases.
- **Verify:** manual check with the seeded data; build passes.
- **Depends on:** D4.2, D4.3, D4.10, D1.25.
- **Done 2026-12-07:** `GET /watchlist` returns `last_decision` / `last_decision_at` (latest item with a final decision); `POST /reviews` response typed as `BatchCreated` (same JSON). Selected tickers are listed above the table with their L1/L2/L3 checkboxes; the last checked module cannot be unchecked. Dynamic routes read their params inside `<Suspense>` (Next.js 16 Cache Components).

## 4.4 Page 2: Ticker detail
- Data from `GET /companies/{ticker}`: profile header, price vs IHSG chart, aspect scores, ratio trends (D4.5), flags, data-quality issues, review history (links to reports).
- **Verify:** manual check on TLKM, JSMR and WIKA.
- **Depends on:** D4.5.
- **Done 2026-12-07:** chart colours from the validated dataviz reference palette (ticker blue `#257de0` / dark `#338ced`; IHSG a gray reference line), one axis per chart, ratio trends as small multiples, legend plus direct end labels, tooltips on every chart. Flag markers are the change events (detected date → last trading day at or before it), coloured by severity; current market flags are listed in the flag card. WIKA shows a flat price line (suspended stock, known limitation).

## 4.5 Page 3: Review batches
- List from `GET /reviews`; batch detail from `GET /reviews/{batch_id}` with item statuses; polling while running (D4.4).
- **Verify:** start a batch and watch it progress.
- **Depends on:** D4.4.

## 4.6 Page 4: Report
- `/reports/{review_id}` from `GET /reviews/items/{review_id}`: headline, risk level, score, summary, key changes, quantitative analysis (L1), insights with sources and event-study returns (L2), L3 answers and checks with page numbers, Gemini Notebook link, recommendation + conditions, final decision and decider.
- Unfinished items show their status and the outputs stored so far (D4.14).
- **Verify:** open the links from a real digest email.
- **Depends on:** D4.14.
- **Done 2026-12-07 (with 4.5):** the batch list polls while any batch is unfinished; the batch page offers `POST /reviews/{batch_id}/dispatch` when a batch is still `queued` with an error. The report page shows the L1/L2/L3 sections only for the selected modules; the gold snapshot is always shown. Digest-link check is part of the acceptance batch (4.7).

## 4.7 Phase 3 carry-overs
- Guard nodes in C1, C2 and C3 (D4.12): If "review_id is empty" → Stop and Error; draft JSON changes and guide section by the assistant, applied and exported by the author.
- Acceptance batch AKRA + GOTO + WIKA started from the dashboard; forced validation error in C1 (D4.13).
- **Drafted 2026-12-07:** guard nodes `Has review_id?` (If, string is not empty) → `no review_id` (Stop and Error) in the three drafts; guide `docs/n8n-guide-phase4.md` (guard by hand, preparation incl. `report_location` for AKRA and WIKA, forced `main_themes` error on attempt 1 only, acceptance batch, export).
- Public address: stays `localhost` (D4.11); the demo opens the email on the demo machine.
- **Verify:** batch reaches `decided`; digest links open the report pages; the retry path is seen in the C1 execution; a call without `review_id` fails the batch through WF-D.

## 4.8 Finishing
- Loading, empty and error states on every page; README section on running the dashboard.
- **Verify:** acceptance criteria in `fase4.md` §7.

## 4.9 Phase report
- `docs/implementation-log.md` and `notes/learning-log.md`; stop and wait for the author before Phase 5.
