# Phase 1 Steps: Foundation & Data Pipeline (IDX)

Each step lists its files, what it does, how it is verified, and which decisions (see `fase1.md` §8) it depends on. A step that depends on an open decision is **blocked** until that decision is made.

## 1.1 Repository initialisation
- `git init`; extend `.gitignore` (`.env`, `.venv/`, `__pycache__/`; `notes/` stays tracked unless the author decides otherwise).
- No commit without the author's approval.
- **Verify:** `git status` shows the tree without `.env`.

## 1.2 Dependencies
- `backend/requirements.txt`: add `psycopg[binary,pool]`, `pgvector`, `tenacity`, `pandas-market-calendars`, `httpx`, `pytest`, `mcp`. The libraries marked "Remove" in `fase1.md` §5 stay until Phase 2 deletes the old code that imports them.
- Reinstall into `.venv`.
- Verify that `pandas-market-calendars` provides the IDX calendar (`XIDX`) with 2026 holidays; if not, report it before continuing (fallback options are presented to the author, not chosen silently).
- **Verify:** all packages import; the IDX calendar returns the expected sessions for a known week.

## 1.3 Docker setup for FastAPI
- `backend/Dockerfile`: `python:3.11-slim`, install `requirements.txt`, `uvicorn main:app --host 0.0.0.0 --port 8000`.
- `docker-compose.yml`: new service `api` (port 8000, `env_file: .env`, `./backend` mounted, `--reload`, `WATCHFILES_FORCE_POLLING=true`); n8n's `FASTAPI_BASE_URL` becomes `http://api:8000`.
- `backend/.dockerignore` (`.venv`, `__pycache__`, test caches).
- **Verify:** `docker compose up -d` starts both services; `curl http://localhost:8000/health` works; from the n8n container `wget -qO- http://api:8000/health` works; editing a file reloads the server.

## 1.4 Configuration
- `backend/config.py`: `DATABASE_URL`, `TEST_DATABASE_URL`, pool sizes, statement freshness (24 h), price backfill (1 year), market settings (`MARKET_SUFFIX`, `MARKET_BENCHMARK`, `MARKET_CALENDAR`, `MARKET_CURRENCY`, `SEED_FILE`), `OUTPUT_LANGUAGE`, flag thresholds, score anchors and weights, `calc_version` constants.
- `.env.example`: database section (`DATABASE_URL`, `TEST_DATABASE_URL`) and market/language section.
- **Verify:** unit test for config parsing (missing `DATABASE_URL` → clear error; defaults for the IDX market).
- **Depends on:** D1.16, D1.17 (decided 2026-12-04; values in `fase1.md` §8 and §8.1).

## 1.5 Database access layer
- `backend/db.py`: `psycopg_pool.ConnectionPool`, `connection()` / `transaction()` context managers, pgvector type registration, JSON adapters.
- **Verify:** integration test opens a connection and runs `select 1`.

## 1.6 Migrations
- `backend/migrations/001_init.sql`: the DDL from `fase1.md` §4, verbatim.
- `backend/migrate.py`: applies `migrations/*.sql` in order, each file in one transaction, records versions in `ops.schema_migrations`, skips applied files. Run with `docker compose run --rm api python -m migrate` (target DB from `--database-url` or `DATABASE_URL`).
- **Verify:** integration test applies migrations on the test branch twice (second run = no-op) and checks the table and view list.

## 1.7 Test harness
- `backend/pytest.ini` (marker `integration`, deselected by default), `backend/tests/conftest.py` (test DB fixture that migrates `TEST_DATABASE_URL` and truncates tables between tests; integration tests are skipped when the variable is missing).
- **Verify:** `pytest` runs locally and through `docker compose run --rm api pytest` with 0 failures.

## 1.8 Watchlist API
- `backend/schemas.py`: `WatchlistRowIn`, `WatchlistUpsertResult` (per-row `added` / `updated` / `invalid_ticker` / `error` + message), `WatchlistEntry`.
- `backend/watchlist.py`: suffix normalisation (`TLKM` → `TLKM.JK`), validation (D1.4), upsert that sets `updated_at`; `analysis_modules` parsed from `L1,L3` into an array.
- `main.py`: `POST /watchlist` (1..N rows; one bad row never fails the others), `GET /watchlist` (watchlist columns + latest score and band + risk signal + market flags + open event count + suggested modules from the view).
- **Verify:** unit tests for row validation and suffix normalisation; integration tests for insert/update/invalid mixes.
- **Depends on:** D1.4.

## 1.9 Seed watchlist
- `backend/seed/watchlist_seed_idx.csv` (D1.1, D1.2) and `backend/seed/load_seed.py` using the same upsert as 1.8 (D1.3).
- **Verify:** the loader reports 10 added; running it again reports 10 updated.
- **Depends on:** D1.1, D1.2, D1.3.

## 1.10 Bronze: statements
- `backend/pipeline/fetch_statements.py`: freshness check (last successful fetch < 24 h and not `force_refresh` → skip), fetch annual + quarterly statements and `info`, serialise to JSON, `payload_hash` (MD5 of canonical JSON), store `yfinance_version`, status `success` / `partial` / `failed`, retries via `tenacity`.
- **Verify:** unit tests for serialisation, stable hashing (same data → same hash) and the freshness decision.

## 1.11 Silver: statements, profile and data quality
- `backend/pipeline/silver_statements.py`: skip when `payload_hash` equals the previous successful fetch; otherwise flatten to long format (NaN dropped, original label + snake_case key) and upsert `silver.financial_line_items`; upsert `silver.company_profiles` (including `exchange_timezone` and `financial_currency`).
- Operating cash flow mapping for direct-method statements (Finding F1.2).
- Data-quality checks into `silver.data_quality_issues`: `missing_required_item`, `partial_period`, `capex_sign`, `unrecoverable_gap` (D1.11), `fetch_failed`, `currency_mismatch` (Finding F1.3).
- **Verify:** unit tests on recorded IDX payloads (TLKM for the direct-method mapping, a USD reporter for `currency_mismatch`): row counts, NaN dropped, partial latest quarter detected.
- **Depends on:** D1.11.

## 1.12 Gold: financial ratios and flags
- `backend/pipeline/gold_ratios.py`: current ratio, DER, operating margin, FCF, FCF margin, ROE, revenue growth; flags from `SPEC.md` §4.5 including `LOSS_TWO_YEARS` and `PROFIT_WITHOUT_CASH`; computed per (frequency, period) only where required items exist; `risk_signal` rule (D1.8); `calc_version = 'fin-v1'`; `inputs` holds the exact values used. Formula and flag logic ported from the current `analytics.py`.
- **Verify:** table-driven unit tests: zero denominators, negative equity, missing items, each flag threshold edge, each `risk_signal` combination.
- **Depends on:** D1.8.

## 1.13 Bronze + silver: prices
- `backend/pipeline/prices.py`: last completed IDX session from `pandas-market-calendars`; per-ticker watermark (`max(trade_date)`, or one-year backfill for new tickers); one batched `yf.download` with the tickers and `^JKSE` (D1.14); bronze `price_fetches` row with payload hash; upsert `silver.price_history` with completed sessions only.
- **Verify:** unit tests for the session cut-off (before close, after close, weekend, IDX holiday) and the watermark calculation.
- **Depends on:** D1.14.

## 1.14 Gold: market signals
- `backend/pipeline/gold_market.py`: for every new `as_of_date`: `return_1m`, `return_3m`, `return_1y` and the matching benchmark returns, `max_drawdown_90d`, `volatility_30d`, `volatility_30d_median_1y`, `market_cap` (D1.6); flags `PRICE_SHOCK` / `DEEP_DRAWDOWN` / `VOLATILITY_SPIKE`; `calc_version = 'mkt-v1'`.
- **Verify:** unit tests on synthetic price series with known answers (a −25% month triggers `PRICE_SHOCK`; a flat series has zero volatility; benchmark returns align by date).
- **Depends on:** D1.5, D1.6, D1.17.

## 1.15 Gold: quantitative scores
- `backend/pipeline/gold_scores.py`: metric scores by linear interpolation between anchors, aspect means, weighted total per profile (`partner` for Strategic Partnership / Joint Venture, `investment` for Minority Investment), renormalisation for missing metrics, `data_coverage`, `reliable` (< 60% coverage or `currency_mismatch` → false), band; `calc_version = 'score-v1'`; `inputs` holds every metric value, anchor and metric score.
- **Verify:** table-driven unit tests: metric at, between and beyond the anchors; missing metrics; both profiles; band edges (49.99 / 50 / 70); UNVR-like extreme ROE stays capped at 100.
- **Depends on:** D1.16.

## 1.16 Change detection
- `backend/pipeline/change_detection.py`: compare the new state with `gold.evaluation_baselines` (D1.7, D1.9); emit `risk_signal_worsened`, `new_high_financial_flag`, `new_high_market_flag`, `new_fiscal_period` with severities (D1.10); update the baseline in the same transaction.
- **Verify:** unit tests per event type, including "first evaluation → no events" and "a long gap → one consolidated event".
- **Depends on:** D1.7, D1.9, D1.10.

## 1.17 Review suggestions view
- The view from `fase1.md` §4 in `001_init.sql`; `002_weak_fundamentals.sql` replaces the view with the D1.18 precedence (weak band, no open event, not reviewed in 30 days → `L1`, reason `weak_fundamentals`) and adds `weak_fundamentals` to the `review.items.trigger_reason` check.
- **Verify:** integration test seeds watchlist rows + events + scores and asserts `gold.v_review_suggestions` (new candidate → `L1,L2,L3`, HIGH event → `L1,L2,L3`, other event → `L1,L2`, quarterly due → `L1`, weak score with no event → `L1` / `weak_fundamentals`, weak score reviewed within 30 days → no suggestion, weak score with an event → event rule wins, override wins, terminated excluded).
- **Depends on:** D1.18.

## 1.18 Pipeline orchestration and API
- `backend/pipeline/runner.py`: create `ops.pipeline_runs`, prices for all tickers + benchmark once, statements + silver + gold ratios + market signals + scores + change detection per ticker with isolated failures, final status `succeeded` / `partial` / `failed` plus summary.
- Background execution (D1.13) and the single-run rule (D1.12).
- `main.py`: `POST /pipeline/run` (`tickers`, `force_refresh` optional → `run_id`), `GET /pipeline/runs/{run_id}`.
- **Verify:** integration test with yfinance mocked: run → succeeded; immediate second run → no-ops; a failing ticker → `partial`.
- **Depends on:** D1.12, D1.13.

## 1.19 Company endpoint and health
- `GET /companies/{ticker}`: profile, ratio history (annual + quarterly), latest market signals with benchmark returns, price history (ticker + IHSG), score history, change events, data-quality issues. Review fields are added in Phase 2.
- `GET /health`: adds a DB connectivity check.
- **Verify:** integration tests for the response shape and for an unknown ticker → 404.

## 1.20 Real-data run
- Load the seed, run the pipeline on Neon main, run it again (idempotency), simulate a price gap on the test branch, add AKRA/WIKA/GOTO as candidates through the API and check their scores and flags.
- **Verify:** acceptance criteria 4–8 in `fase1.md` §9; numbers recorded in the phase report.

## 1.21 Phase report
- `docs/implementation-log.md`: Done, Deviations from plan (English).
- `notes/learning-log.md`: learning hints and weaknesses (Bahasa Indonesia).
- Stop and wait for the author before starting Phase 2.

## 1.22 Quantitative additions (D1.20–D1.23, added 2026-12-05)
- `migrations/004_quant_metrics.sql`: `gold.financial_ratios` + `altman_z`, `altman_zone`; `gold.market_signals` + `beta_1y`, `benchmark_volatility_30d`, `benchmark_max_drawdown_90d`, `relative_volatility`, `relative_drawdown_90d`.
- `gold_ratios.py`: Altman Z'' per period and the `DISTRESS_ZONE` flag (`fin-v2`). `gold_market.py`: beta and relative signals (`mkt-v2`).
- `runner.py`: rows with an older `calc_version` are recomputed from silver (no yfinance call).
- **Verify:** unit tests for the formula, zone edges, beta of a synthetic series, relative signals; real-data run shows `DISTRESS_ZONE` for GOTO, WIKA, EXCL.
- **Depends on:** D1.20–D1.23.
