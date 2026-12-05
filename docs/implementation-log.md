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
