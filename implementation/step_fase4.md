# Phase 4 Steps: Analyst Dashboard (Next.js)

Open decisions are listed in `fase4.md` §6.

## 4.1 Scaffold
- `frontend/`: Next.js App Router + TypeScript + Tailwind; `shadcn/ui` init; base layout with navigation (Watchlist, Batches); UI string dictionary (`id`).
- Env: `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`).
- **Verify:** `npm run dev` serves the empty layout; `npm run build` passes.
- **Depends on:** D4.1, D4.7, D4.8.

## 4.2 API types and client
- Script `npm run gen:api` → `openapi-typescript` from `http://localhost:8000/openapi.json` into `frontend/src/lib/api-types.ts`; typed client with `openapi-fetch`.
- Backend CORS per D4.6.
- **Verify:** type generation succeeds against the running `api` container; `npm run build` type-checks.
- **Depends on:** D4.6.

## 4.3 Page 1: Watchlist
- Table (D4.2) with the quant filters (D1.25: Altman zone, beta range, relative-drawdown range, from `GET /watchlist`), row selection, module checkboxes per selected row (D4.3), "Run review" → `POST /reviews`, then navigate to the new batch; error display for 409 cases.
- **Verify:** manual check with the seeded data; build passes.
- **Depends on:** D4.2, D4.3, D1.25.

## 4.4 Page 2: Ticker detail
- Data from `GET /companies/{ticker}`: profile header, price vs IHSG chart, aspect scores, ratio trends (D4.5), flags, data-quality issues, review history (links to reports).
- **Verify:** manual check on TLKM, JSMR and WIKA.
- **Depends on:** D4.5.

## 4.5 Page 3: Review batches
- List from `GET /reviews`; batch detail from `GET /reviews/{batch_id}` with item statuses; polling while running (D4.4).
- **Verify:** start a batch and watch it progress.
- **Depends on:** D4.4.

## 4.6 Page 4: Report
- `/reports/{review_id}` from `GET /reviews/items/{review_id}`: headline, risk level, score, summary, key changes, quantitative analysis (L1), insights with sources and event-study returns (L2), L3 answers and checks with page numbers, Gemini Notebook link, recommendation + conditions, final decision and decider.
- **Verify:** open the links from a real digest email.

## 4.7 Finishing
- Loading, empty and error states on every page; README section on running the dashboard.
- **Verify:** acceptance criteria in `fase4.md` §7.

## 4.8 Phase report
- `docs/implementation-log.md` and `notes/learning-log.md`; stop and wait for the author before Phase 5.
