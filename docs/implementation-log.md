# Implementation Log

## Phase 1: Foundation & Data Pipeline (IDX), 2026-12-04

### Done

- **Decisions:** D1.15–D1.18 decided at phase start; D1.19 (price backfill length) raised during the build and decided. All recorded in `implementation/fase1.md` §8 and §8.1; Finding F1.5 records the measured IDX market-signal distributions.
- **Repository:** `git init` (nothing committed); `.gitignore` extended.
- **Dependencies:** `psycopg[binary,pool]`, `pgvector`, `tenacity`, `pandas-market-calendars`, `httpx`, `pytest`, `mcp` added; the libraries marked "Remove" stay until Phase 2. The `XIDX` calendar is available, with the 2026 holidays (24–25 and 31 Dec closed) and a 15:50 WIB close.
- **Docker:** `backend/Dockerfile` (`python:3.11-slim`), `backend/.dockerignore`, service `api` in `docker-compose.yml` (port 8000, `env_file: .env`, `./backend` mounted, `--reload`, `WATCHFILES_FORCE_POLLING=true`). n8n's `FASTAPI_BASE_URL` now defaults to `http://api:8000`; the value in `.env` was changed to match.
- **Configuration:** `backend/config.py` holds the database, market and language settings, windows, flag thresholds (D1.17), score anchors and weights (D1.16), and the calc versions `fin-v1`, `mkt-v1`, `score-v1`. `.env.example` has the new database and market sections.
- **Database:** `backend/db.py` (pool, `connection()` / `transaction()`, pgvector registration, JSON adapter). `backend/migrate.py` plus `migrations/001_init.sql` (the approved DDL, verbatim) and `002_weak_fundamentals.sql` (D1.18 view and `trigger_reason` value).
- **Pipeline (`backend/pipeline/`):** `fetch_statements` (bronze, freshness, hash), `silver_statements` (long format, profiles, data-quality checks), `gold_ratios`, `prices` (IDX session cut-off, watermarks, one batched download), `gold_market`, `gold_scores`, `change_detection`, `runner` (per-ticker isolation, single-run rule, stale-run cleanup).
- **API:** `POST /watchlist`, `GET /watchlist`, `POST /pipeline/run` (202 or 409 with the active `run_id`), `GET /pipeline/runs/{run_id}`, `GET /companies/{ticker}`, and `GET /health` with a database check. The old endpoints are untouched.
- **Seed:** `backend/seed/watchlist_seed_idx.csv` (10 tickers, all `active_partner`, purposes spread, deal values Rp5–500 billion) and `python -m seed.load_seed`.
- **Tests:** 93 unit tests pass. 10 integration tests are written (migrations, watchlist mix, seed loader, suggestion view, pipeline with mocked yfinance, gap closing, single-run rule, API shape); they are skipped until `TEST_DATABASE_URL` is set.

### Real-data run (Neon main, 2026-12-04 after the IDX close)

| Check | Result |
|---|---|
| Migrations | 2 applied; the second run applied none |
| Seed loader | 10 added; the second run 10 updated |
| First pipeline run | `succeeded`, 22 s, 476 price rows per ticker and IHSG, 1 score per ticker, no events (baseline only) |
| Second run | `succeeded`, 4 s, no yfinance call (statements fresh, no new session) |
| Intake through the API | AKRA, WIKA, GOTO `added`; `XXXX` → `invalid_ticker`; run `succeeded` |
| `GET /companies/ZZZZ` | 404 |

Flags compared with `fase1.md` §7: every expected flag is present. JSMR and EXCL also get `LOW_LIQUIDITY` (CR 0.58 and 0.47, in line with the §7 profile values).

| Ticker | Financial flags | Signal | Score | Band |
|---|---|---|---|---|
| ICBP | none | LOW | 88.1 | healthy |
| ASII | none | LOW | 78.7 | healthy |
| KLBF | none | LOW | 78.6 | healthy |
| ANTM | none | LOW | 75.9 | healthy |
| UNVR | LOW_LIQUIDITY | LOW | 74.0 | healthy |
| AKRA (candidate) | none | LOW | 72.9 | healthy |
| TLKM | LOW_LIQUIDITY | LOW | 66.4 | needs_attention |
| AMRT | THIN_OPERATING_MARGIN | LOW | 58.4 | needs_attention |
| SMGR | THIN_OPERATING_MARGIN | LOW | 54.5 | needs_attention |
| JSMR | LOW_LIQUIDITY, HIGH_LEVERAGE, NEGATIVE_FCF | HIGH | 43.5 | weak |
| GOTO (candidate) | OPERATING_LOSS, NEGATIVE_FCF, LOSS_TWO_YEARS; market DEEP_DRAWDOWN | HIGH | 37.7 | weak |
| EXCL | LOW_LIQUIDITY, HIGH_LEVERAGE, OPERATING_LOSS; market DEEP_DRAWDOWN | HIGH | 35.0 | weak |
| WIKA (candidate) | NEGATIVE_EQUITY, OPERATING_LOSS, NEGATIVE_FCF, LOSS_TWO_YEARS | HIGH | 29.6 | weak |

Suggestions: AKRA/WIKA/GOTO → `L1,L2,L3` (`new_candidate`); JSMR and EXCL → `L1` (`weak_fundamentals`); the other seed tickers have no suggestion yet (no events, no quarterly date).

Mismatch worth noting: WIKA's risk aspect scores 100 and its price aspect 68.9, because the stock is suspended (flat price, zero volatility, 0% one-year return); see Finding F1.5.

### Author checks (2026-12-05)

- Acceptance 1: `docker compose up` runs `api` and `n8n`; `GET /health` returns `status: ok, database: true` from the host and from the n8n container (`http://api:8000/health`).
- Acceptance 3 and 6: `pytest -m integration` against the Neon test branch: 10 passed (includes the simulated price gap).

### Deviations and interpretations

1. **D1.19:** price backfill is 2 years instead of 1 (decided by the author during the build).
2. **Scores on the first run:** only the latest date is scored. Older dates would combine today's fundamentals with old prices. Later runs score every new session.
3. **Market signals** are stored for every backfilled session; values stay null until their window is filled.
4. **Negative equity in the score:** DER is scored as the worst case (0), like ROE (approved by the author 2026-12-04).
5. **Earnings quality** (OCF / net income) is excluded when net income ≤ 0, because the ratio has no meaning then.
6. **`data_coverage`** = share of the 17 metrics that have a value.
7. **`unrecoverable_gap` (D1.11):** raised only when more than 100 days lie between the newest stored quarter and the oldest re-fetched quarter. Read literally, the rule would also fire for two consecutive quarters.
8. **Float tolerance (1e-9)** in the "at or below" market thresholds, so that exactly −20% triggers `PRICE_SHOCK`.
9. **API details:** the `POST /watchlist` body is `{"rows": [...]}` (each row validated separately); `deal_value` accepts plain IDR amounts such as `Rp50.000.000.000`; `POST /pipeline/run` takes an optional `trigger` (`schedule` / `manual` / `intake`, default `manual`); a price-download failure marks the ticker as failed.
10. **The old `MISSING_DATA` flag** from `analytics.py` was not ported; missing items go to `silver.data_quality_issues` as `missing_required_item`.
11. **`weak_fundamentals`** uses the band even when the score is marked unreliable.
12. **`SPEC.md`** updated for D1.15–D1.19 (§4.2, §4.3, §4.6, §4.7, §4.8; approved 2026-12-04). The `README.md` still lists the old −35% threshold; the README is rewritten in Phase 5.

### Change after the phase (2026-12-05)

- `deal_value` made optional (author decision): migration `003_optional_deal_value.sql` (applied to Neon main; the test branch migrates itself), `WatchlistRowIn.deal_value` optional (empty cell → null, otherwise > 0), 4 new unit tests and 1 integration test. Tests: 97 unit and 11 integration passed.
- `docs/cheatsheet.md` added (common commands).

### Quantitative additions (2026-12-05, D1.20–D1.25)

- Migration `004_quant_metrics.sql`; Altman Z''-score per period with the `DISTRESS_ZONE` flag (`fin-v2`); beta, IHSG volatility and drawdown, relative volatility and relative drawdown per session (`mkt-v2`). Stored gold rows with an older `calc_version` are recomputed from silver on the next run, without calling yfinance.
- `GET /watchlist` returns `altman_z`, `altman_zone`, `beta_1y`, `relative_volatility`, `relative_drawdown_90d` for the Phase 4 filters. Abnormal returns (D1.24) are planned in `fase2.md`, dashboard filters (D1.25) in `fase4.md`.
- Tests: 112 unit tests (formula, zone edges, missing inputs, beta of a levered copy, relative drawdown, flat benchmark) and 12 integration tests (including a recompute after a `calc_version` change) pass.
- Real-data run (Neon main): 13 tickers `succeeded`. Zones: distress GOTO (−7.58), WIKA (1.52), EXCL (2.61); grey JSMR (4.20), UNVR (4.64); the rest safe. `new_high_financial_flag` events opened for GOTO, WIKA and EXCL, as announced when the decision was taken. EXCL's suggestion moved from `weak_fundamentals` to `L1,L2,L3` (`change_detected`).
- Interpretations: working capital falls back to current assets − current liabilities and EBIT to operating income when yfinance has no such row; the beta window follows the stock's own trading dates.
- Limitation: WIKA (suspended) shows beta 0 and a relative drawdown of +27 points ("better than IHSG"); same cause as Finding F1.5.

## Phase 2: Review Backend + First n8n Workflows, 2026-12-05

### Done

- **Decisions:** D2.1–D2.23 approved 2026-12-05 (`implementation/fase2.md` §6). `SPEC.md` updated after approval: §4.1 (assessment tab), §4.8 (`relationship_concern`), §5.1, §5.5, §5.7, §5.8, §7, §8, §9, §11.
- **Relationship assessment (2.4b):** template `n8n/templates/relationship_assessment_template.csv` (fictitious EXCL/JSMR/TLKM rows) and import guide `docs/guide-relationship-assessment-sheet.md`; `backend/relationship.py` (concern rule, per-row validation, event in the same transaction); `POST /relationship-assessments`; history on `GET /companies/{ticker}`.
- **Migration `005_review_backend.sql`:** `ops.relationship_assessments`, `relationship_concern` in the event-type check, `abnormal_return_t1`, `abnormal_return_t5`, `beta_used` in `rag.news_event_returns`. Applied to the test branch and to Neon main.
- **Review backend:** `schemas.py` rewritten (strict AI-output models, `extra="forbid"`); `news.py` (article storage, XIDX after-close rule, event study with market-model abnormal returns, D1.24); `insights.py` (OpenAI `text-embedding-3-small`, 1536 dims, earlier-reviews-only search); `reviews.py` (batches, dispatch and redispatch, status, module outputs, figure checks, assessment, failure, decisions); `digest.py` (Indonesian HTML, FYI group); `security.py` (`X-Webhook-Secret`, constant-time compare, 503 when unset, 401 when wrong).
- **MCP server:** `mcp_server.py` with four tools (`get_review_context`, `get_module_results`, `search_past_insights`, `get_relationship_assessment`) at `/mcp`, streamable HTTP (stateless, JSON responses), behind the shared secret.
- **Clean-up:** `agent.py`, `analytics.py`, `ingestion.py`, `backend/chroma_db` and the old libraries removed; `docker-compose.yml` and `.env.example` updated (Tally comment and `mcp-gateway` removed; n8n gets `TAVILY_API_KEY`, `GEMINI_API_KEY`, `DIGEST_RECIPIENT`).
- **Tests:** 169 unit tests (also inside Docker) and 20 integration tests pass (relationship assessments, batch rules and dispatch, failed batch, full flow, terminate / do-not-proceed, L3 gap, earlier-only insight search, MCP over HTTP).
- **n8n:** importable drafts for WF-D, WF-B and WF-A (native nodes only), node guide `docs/n8n-guide-phase2.md`; the author imported, configured, tested, published and exported them back to `n8n/workflows/`.
- **Docs:** `docs/cheatsheet.md` gained the secret set-up (read from `.env`), the assessment and review commands and a commit routine.

### Author checks (n8n, 2026-12-05)

| Check | Result |
|---|---|
| WF-B Manual run | Ended in `Done` after one 30 s wait (execution 31 s) |
| WF-A assessment template rows | EXCL `added` + HIGH event, JSMR `added` + MEDIUM event, TLKM `added` (after the routing fix below) |
| WF-A `BBCA` (candidate) by trigger | `added`, pipeline run started; score 83.75 `healthy`, suggestion `L1,L2,L3` |
| WF-A `XXXX` by trigger | `invalid_ticker` ("no price history for the last month") |
| WF-A `AKRA` assessment | `error` ("AKRA.JK is candidate; only active partners can be assessed") |
| `GET /watchlist` | EXCL `L1,L2,L3`, JSMR `L1,L2` |
| WF-D alert | Workflow published and set as error workflow of WF-A and WF-B; **no WF-D execution was recorded at review time**, so the alert email is not yet observed (open item) |

### Review notes on the exported workflows

1. **Native nodes only** (Schedule/Manual/Sheets triggers, HTTP Request, IF, Switch, Filter, Set, Aggregate, Split Out, Wait, Stop and Error, Gmail); no Code node. Structure matches the guide.
2. **No secrets:** no `.env` value and no email address in the files. They contain credential names and IDs, the instance ID and the intake spreadsheet ID; none grants access, but another n8n instance must select its own credentials and sheet.
3. **WF-A routing changed after testing:** both Google Sheets Triggers now feed the Read node (Execute Once) and the Filter instead of the Set node. Reason: the n8n 3.4.4 trigger builds rows with `cell || ''`, so `0` arrives as an empty string, and TLKM's `incident_count = 0` was rejected. *Get Row(s)* returns `0` correctly. The trigger is now only a change signal.
4. **Write back nodes:** choosing the spreadsheet and tab switched *Mapping Column Mode* away from *Map Automatically* and caused "The 'Column to Match On' parameter is required". Fixed by the author; tip added to the guide.
5. **Defaults dropped by the export:** `Wait 30 s` has no `unit`, `Send alert` no `emailType`, the Read nodes no `operation`, the triggers no `event`. n8n omits values equal to the node default; checked against the node source (Wait v1.1 defaults to seconds, Gmail to HTML, trigger to *Row Added or Updated*), and WF-B's 31 s execution confirms the wait.
6. **Settings:** WF-A and WF-B point to WF-D as error workflow, timezone `Asia/Jakarta`; `availableInMCP` is off.
7. **Repeated `updated` results for BBCA** came from edits under the old routing; harmless, because the watchlist upsert is idempotent.
8. **`partial` pipeline runs** end in `Done` without an alert, as documented.

### Deviations and interpretations

1. `POST /watchlist` and `POST /pipeline/run` now require the shared secret (they are n8n-called write endpoints, D2.13); the cheatsheet reads the secret from `.env`.
2. The secret reaches n8n through a Header Auth credential (`FastAPI secret`), not an environment variable.
3. L3 figure checks against silver use a 1% tolerance (`FIGURE_MATCH_TOLERANCE`).
4. Digest "FYI" group = partner review with `CONTINUE` and `LOW` risk; everything else needs a decision.
5. The assessment output carries a `relationship_assessment` field, required for partner reviews (D2.23: the report states when none exists).
6. `search_past_insights` takes an optional `review_id`, so only reviews before it are searched.
7. Failed items are excluded from decisions and their change events are reopened.
8. An L3 item without `report_location` is completed as a diligence gap instead of failing.
9. MCP SDK pinned to `mcp>=2.3,<3` (`MCPServer`; FastMCP no longer exists in v2).
10. **D2.17 amended (2026-12-05, author):** a row is unprocessed when `processed_at` is empty; an edited processed row is not resubmitted automatically. To resubmit: clear the three write-back columns and use Manual run. Reason: review note 3.
11. Division of work: the assistant also drafts importable n8n JSON (author's request, 2026-12-05).

### Open items for Phase 3

- WF-D: observe one alert email (throw-away workflow as in the guide §1 Verify); add the WF-C branch (`POST /reviews/{batch_id}/status` failed).
- `OPENAI_API_KEY` is empty; needed for embeddings before the first L2/L3 review.
- Who writes `price_news_correlation`; `email_sent_at` on the batch.
- Google OAuth app in *Testing*: refresh tokens expire after about 7 days. Publish it as *In production* or sign in again before the demo.

## Phase 3: Review Workflows (WF-C, C1–C3) and Agent Prompts, 2026-12-05 to 2026-12-07

### Done

- **Decisions:** D3.1–D3.17 approved 2026-12-05, D3.18–D3.35 approved 2026-12-07 (`implementation/fase3.md` §6). `SPEC.md` updated after approval: §2 (L3 flow with the Gemini notebook; digest as a send-and-wait form), §5.4 (notebook), §5.7 (decision form).
- **Backend:** review timeout and failure endpoints (`POST /reviews/items/{review_id}/failure`, `POST /reviews/executions/{execution_id}/failed`), migration 006 (test branch, then Neon main). Digest HTML changed to one stacked card per ticker (D3.28); snapshot fixture regenerated.
- **Prompts:** `n8n/prompts/` (web research, document analysis, synthesis) with validated examples.
- **n8n (drafted by the assistant, configured, tested and exported by the author):**
  - `c1_web_research.json`: Tavily search, AI agent (`gpt-6.1-sol`), POST web research with up to 3 attempts on 422.
  - `c2_document_analysis.json`: Drive lookup (newest PDF), Gemini notebook (create, upload PDF, add findings source after storage), Gemini analysis with retries, POST document analysis.
  - `c3_synthesis.json`: AI agent with the Python MCP tools (MCP Client Tool, all tools), POST assessment with up to 3 attempts on 422.
  - `wf_c_review.json`: webhook, per-item loop over open items, C1/C2/C3 sub-workflows, digest email with a Gmail send-and-wait form (dropdown per ticker, approve-all, notes), POST decisions.
  - `wf_d_errors.json`: WF-C branch that fails the batch by execution ID.
- **Google:** OAuth app published *In production* (home page and privacy policy on GitHub Pages); `GOOGLE_CLOUD_PROJECT` added to n8n for the notebook API.
- **Guide:** `docs/n8n-guide-phase3.md` (credentials, C1–C3, WF-C, WF-D branch, end-to-end test).
- **Tests:** 178 unit tests pass in Docker (4 skipped, integration tests deselected).

### Author checks (2026-12-06/07)

| Check | Result |
|---|---|
| C1 on GOTO | `stored` on the first attempt (insights and articles stored) |
| C2 on the GOTO 2025 annual report | `stored`; figure checks matched; auditor's opinion and going-concern answers with pages, pages 339 and 350 checked by hand; notebook link opens |
| C3 on GOTO | `stored` on the first attempt (28 s, 3 tool calls); HIGH / DO_NOT_PROCEED with report-page citations |
| WF-C end-to-end (batch `46bd384d`: GOTO L2+L3, TLKM L2) | Both items `completed`, digest email received, form opened, decisions saved (GOTO DO_NOT_PROCEED, TLKM CONTINUE_WITH_CONDITIONS, notes kept), batch `decided`; about 7 minutes |
| Form and email display after D3.28–D3.31 | Accepted by the author ("okay for basic") |

### Acceptance criteria (`implementation/fase3.md` §7)

| # | Status |
|---|---|
| 1 Import from `n8n/workflows/` | Met: all five workflows imported and run |
| 2 Batch with the three case studies (AKRA, GOTO, WIKA) | **Partly met:** the end-to-end batch used GOTO (L2+L3) and TLKM (L2); AKRA and WIKA were not run through WF-C |
| 3 Forced validation error retried | **Not observed:** every C1/C3 run passed on the first attempt; the retry path is built (422 back to the agent, max 3) but untested |
| 4 L3 report content | Met on GOTO (figure check, auditor, going concern with pages, notebook link) |
| 5 `llm_usage` and LangSmith | Limitation documented (D3.32, D3.33): Gemini usage recorded; OpenAI agent tokens not recorded; LangSmith off |

### Review notes on the exported workflows

1. **Native nodes only;** no Code node. No pin data and no secrets in the exports (checked for API-key patterns and the shared secret).
2. **Header Auth slots are auto-filled on import** with the first Header Auth credential. It put the Tavily credential on the `Review webhook`, which made every dispatch fail with 403. All slots were checked again in the final exports.
3. **Execute Workflow input mappings are emptied** when the sub-workflow is picked from the list. C1 and C2 still worked, but C3 received `review_id: null`, could not report its failure (404), and the batch stayed `running` with no email. Mappings filled again; the guide now says to check them.
4. **Gmail send-and-wait form:** the form sanitizer drops `style` and `class` and allows only basic tags, so the digest is plain HTML with layout from the form's Custom Form CSS (D3.28–D3.29). The form description defaults to the email message (D3.30).
5. **Retry from a failed node reuses the stored data:** after `DIGEST_RECIPIENT` was fixed in `.env`, the retry still used the old value, so a new batch was needed.
6. **Production webhook runs the published version:** every change needs Save and Publish.

### Deviations and interpretations

1. Chat model for C1 and C3 is `gpt-6.1-sol` without temperature (D3.2 deviation): the API key only offers the gpt-6 family, which rejects `temperature`.
2. Gemini model: node set to `gemini-3.5-flash`; Google reports `gemini-3.6-flash` for every run (D3.1). `gemini-3.8-flash` answered 503 to every request.
3. Tavily credential is Header Auth with name `Authorization` and value `Bearer <key>`.
4. OpenAI token usage of the agents is not recorded (D3.32); LangSmith tracing off (D3.33).
5. `DIGEST_RECIPIENT` held a non-email value; found by the Gmail node ("invalid email address"), fixed in `.env`.

### Open items for Phase 4

- Dashboard (Next.js): the digest and form link to `DASHBOARD_BASE_URL/reports/{review_id}`, which does not exist yet.
- Public address for the demo: the form (`WEBHOOK_URL`) and report links use `localhost`, so they only open on the host machine.
- Run the acceptance batch with AKRA, GOTO and WIKA, and force one validation error to observe the retry path (criteria 2 and 3).
- A sub-workflow called without a `review_id` cannot report its failure, so the batch stays `running` until the D3.8 timeout closes it (seen once; the mapping fix removed the cause).
- Gemini prices in `.env` (D3.34).

## Phase 4: Dashboard, 2026-12-07 to 2026-12-08

### Done

- **Decisions:** D4.1–D4.14 approved 2026-12-07, D4.15–D4.26 approved during the phase (`implementation/fase4.md` §6). `SPEC.md` changed after approval each time: §1/§2 (decision page), §5 (cancel, empty sub-workflow result, L3 failure as a diligence gap, reuse of the stored L3 result), §5.7 (HTML digest and decision page), §7 (new `review.items` columns), §8 (new endpoints), §9 (Docker, `N8N_API_KEY`), intake (deleting a sheet row).
- **Dashboard (`frontend/`, Next.js 16, Tailwind 4, shadcn):**
  - Pages: watchlist with filters and review start (`/`), company (`/companies/{ticker}`, charts, flags, review history), batches (`/batches`, `/batches/{batch_id}` with 10 s polling, cancel button, decision link), report (`/reports/{review_id}`), decision page (`/batches/{batch_id}/decide`).
  - API types generated from the live OpenAPI schema (`npm run gen:api`); Pydantic response models on the dashboard GET endpoints (D4.9).
  - Visual redesign "decision slip" (D4.18): one type family (Instrument Sans with the width axis), risk colour as a left rule plus a text label, the same system in dashboard, email and decision page; dark mode follows the OS.
  - Risk flags shown in Indonesian (D4.26).
  - Runs as Docker service `dashboard` (production standalone build, D4.16).
- **Backend:**
  - Endpoints: `POST /reviews/{batch_id}/decide` (decision page, no secret), `POST /reviews/{batch_id}/cancel` (stops the WF-C execution through the n8n public API, D4.20), `POST /reviews/items/{review_id}/document-analysis/reuse` (D4.22).
  - Digest rendered as a full HTML email with a button to the decision page (D4.19); WF-C sends it with Gmail *Send* and ends (no 7-day wait).
  - A C2 failure keeps the item alive as an L3 diligence gap (D4.21); the report API returns the L1 numbers from the stored snapshot.
  - Migrations 007 (`cancelled` status), 008 (`document_analysis_error`), 009 (`report_file_md5`, `document_analysis_reused_from`), applied to the test branch and Neon main.
  - `remove_ticker.py` for a ticker deleted from the sheet (D4.23); BBCA removed.
- **n8n (drafted by the assistant, applied by the author, checked against the live exports):** guards for a missing `review_id` in C1–C3 (D4.12); Gemini retry loop for transient errors and 429 in C2 (D4.15); WF-D skips the alert for a cancelled execution (D4.20); Gmail *Send* with the HTML digest (D4.19); `C2 failed?` → C3 (D4.21); checksum lookup and reuse branch in C2 (D4.22); empty-result guards in WF-C (D4.24). Live C1, C2, C3, WF-C and WF-D exported to `n8n/workflows/` on 2026-12-08.
- **Docs:** `docs/n8n-guide-phase4.md` (§1–§11), `docs/llm-usage-and-cost.md`, interim `README.md` (full README in Phase 5).
- **Tests:** 186 unit tests pass (4 skipped); 28 integration tests pass on the Neon test branch (new: L3 failure as a gap, other failures still fail the item, reuse of the stored L3 result, no insight copies).

### Author checks (2026-12-07/08)

| Check | Result |
|---|---|
| Acceptance batch from the dashboard (`ed665457`: AKRA, GOTO, WIKA) | Started from page 1; AKRA and GOTO hit transient Gemini errors in C2, which led to D4.15 |
| Forced validation error in C1 (batch `a0e5fea6`) | 422 → attempt 2 → `stored` observed; prompt restored (Phase 3 criterion 3 now met) |
| Cancel (batch `75342639`) | n8n execution stopped, batch and item `cancelled`, no alert email |
| HTML digest and decision page (batch `ba01a13f`: GOTO, WIKA) | Email received; both decisions saved from the decision page; batch `decided` |
| L3 failure as a gap (batches `ba01a13f`, `b9551d92`, `f3976c0d`) | Items completed with a recommendation and the gap "Annual report analysis failed: …" (403, 429 and 400 from Gemini) |
| L3 reuse (AKRA batches `3b308dec` then `57c7ab75`) | First run analysed the PDF (245,152 input tokens); second run ended at `Return reused` with no notebook and no Gemini call |
| Live workflows against the drafts | C2, C3, WF-C checked node by node after each guide section; two HTTP nodes left on GET and one missing field were found and fixed |

### Acceptance criteria (`implementation/fase4.md` §7)

| # | Status |
|---|---|
| 1 Build, lint, generated API types | Met: `npm run lint` clean, production build passes in the Docker image, `tsc` clean, types regenerated after the last API change |
| 2 Four pages with real data | Met: watchlist, company, batches and report pages (and the decision page) answer with backend data |
| 3 Review from page 1, progress on page 3 | Met: batch `ed665457` started from the dashboard; later batches followed to `decided` |
| 4 Digest link opens the matching report | Met: the AKRA digest links to `/reports/8bc2a12a…`, the review of that batch |

### Deviations and interpretations

1. **Gemini model.** `gemini-2.5-flash` was tried for the quota (D4.17) and answered 404; back to `gemini-3.5-flash`. For the part 5 tests C2 runs `gemini-3.5-flash-lite` (D4.25): one annual report (about 245k input tokens) does not fit the free tier of `gemini-3.5-flash`. Billing is needed before the demo; when C2 goes back to 3.5 Flash, the checksums of the Flash-Lite results are cleared so they are not reused.
2. **Digest form replaced** by the HTML email and the decision page (D4.19): n8n's send-and-wait form could not carry the design and kept an execution waiting for 7 days. `decided_by` is `DIGEST_RECIPIENT` (no login).
3. **README:** an interim README replaces the prototype README; the full one is Phase 5 work (fase5.md).
4. **OpenAI cost** is estimated, not measured (D3.32); see `docs/llm-usage-and-cost.md`.

### Open items for Phase 5

- Enable Gemini billing, switch C2 back to `gemini-3.5-flash`, clear the Flash-Lite checksums (D4.25 reminder in `STATUS.md`) and export C2 again.
- WIKA's PDF in Drive is 27.1 MB and was rejected (400); put a smaller file in its folder before the demo.
- GOTO is `terminated` after a test decision; set it back in the intake sheet if it is needed for the demo.
- Check the `*_PRICE_*` values in `.env` against the providers' current price lists.
- Backlog: L3 page selection (`STATUS.md`).

## Phase 5: Hardening and demo, 2026-12-08 to 2026-12-14

### Done

- L3 page selection: reports of at most 120 pages are sent unchanged, longer ones are cut to at most 300 (`backend/page_selection.py`, `POST /documents/outline` and `/documents/select-pages`).
- Seven-item analyst checklist in L3.
- Company comparison: facts table and narrative (`/compare`, WF-E), neutrality check passed.
- Approval of a whole file for a report that cannot be cut: built (WF-F, migration 010), then switched off on 14 Dec because no approved run completed.
- Page selection fallback (15 Dec): the XLSMART report (476 pages, English and Indonesian side by side) was not cut because the cash flow check missed a title split across two columns, and its contents page gives no page number for the statements. The check is looser now. When the rules cannot find the statements, Python searches the page tops for the statement titles (Indonesian or English) before any model is asked; only then the model points to them from the contents page, and Python accepts the chapter only when its title and two statements are on the expected pages. `page_selection.method` (`rules`, `title_search`, `model_fallback`) records which way was used. On the real file the old check alone made the title search find the same statements and notes as the rules; AKRA, GOTO and WIKA outlines did not change. Found with the UNVR report (482 pages): its note headings mix case on one bilingual line, so no note was read and the report would have been dropped or sent without notes; now the whole notes range follows the statements (106 pages), and the heading reader was left alone.
- Evaluation: selected pages against the full report, citation pre-check, page coverage, verdict consistency, cost and duration (`docs/evaluation.md`).
- README rewritten; demo script (`docs/demo-script.md`).

### Open items

- Manual check of the L3 page citations (`docs/l3_citation_check.md`).
- `SPEC.md` §10 for the public deployment.
- Public deployment: the dashboard and its API have no login.
- Gemini prices in `.env` are empty (free tier), so stored costs leave Gemini out.

