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
