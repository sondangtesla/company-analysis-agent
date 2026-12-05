# Phase 1: Foundation & Data Pipeline (Workflow 1, IDX)

**Status:** Implemented 2026-12-04; acceptance 1, 3 and 6 verified 2026-12-05; seed file approved by the author 2026-12-05. **Phase 1 complete.** All decisions D1.1–D1.25 taken (D1.20–D1.25, quantitative additions, on 2026-12-05). Report: `docs/implementation-log.md`.
**Planned window:** 4–6 Dec 2026
**Note:** this phase merges the former "Phase 0 – Foundation" into Phase 1.
**Sources:** `SPEC.md` §3, §4, §7, §8, §9 · `keputusan_awal_architecture.md` §3 and Change Log (2026-12-02 entries)

## 1. Goal

FastAPI and n8n run together through `docker compose`. All Postgres schemas exist on Neon, and a daily, idempotent, catch-up-capable pipeline produces bronze → silver → gold data (financial ratios, market signals with IHSG comparison, daily quantitative scores, change events, suggested review modules) for every IDX watchlist ticker. The pipeline is exposed through FastAPI.

## 2. In Scope

- Git repository, dependency update, configuration (including market and language settings), Docker setup for FastAPI, DB access layer, SQL migrations + runner, pytest setup.
- `POST /watchlist`, `GET /watchlist`, `POST /pipeline/run`, `GET /pipeline/runs/{run_id}`, `GET /companies/{ticker}` (Phase 1 fields), `GET /health` (DB status).
- Statements: bronze → silver → gold ratios and flags. Prices (tickers + `^JKSE`): bronze → silver → gold market signals. Gold quantitative scores.
- Change detection against `gold.evaluation_baselines`, and the `gold.v_review_suggestions` view.
- Seed watchlist of 10 IDX tickers (§7).
- Unit and integration tests.

## 3. Out of Scope (later phases)

Review backend, news, insights and MCP (Phase 2); n8n workflows (Phases 2–3, built by the author); the dashboard (Phase 4). The old `ingestion.py`, `agent.py`, `/ingest` and `/evaluate` stay untouched until Phase 2 removes them.

## 4. Approved Database Schema (DDL)

Approved on 2026-11-27; IDX and review-module changes approved on 2026-12-02. Later changes are separate migrations, not edits to this block: `002_weak_fundamentals` (D1.18), `003_optional_deal_value` (2026-12-05), `004_quant_metrics` (D1.20–D1.23). Items marked ⚠️ were proposed beyond the spec and approved.

```sql
create extension if not exists vector;
create schema if not exists ops;  create schema if not exists bronze; create schema if not exists silver;
create schema if not exists gold; create schema if not exists rag;    create schema if not exists review;

-- ⚠️ migration bookkeeping
create table ops.schema_migrations (version text primary key, applied_at timestamptz not null default now());

-- ===================== OPS =====================
create table ops.watchlist (
  ticker                    text primary key check (ticker ~ '^[A-Z0-9][A-Z0-9.\-]{0,14}$'),  -- full symbol, e.g. TLKM.JK
  company_name              text not null,
  relationship_status       text not null check (relationship_status in ('candidate','active_partner','terminated')),
  evaluation_purpose        text not null check (evaluation_purpose in ('Strategic Partnership','Minority Investment','Joint Venture')),
  deal_value                numeric(18,2) not null check (deal_value > 0),   -- IDR
  report_location           text,
  analysis_modules_override text[] check (analysis_modules_override <@ array['L1','L2','L3']::text[]),
  added_via                 text not null check (added_via in ('spreadsheet','api')),
  sheet_row                 integer,
  added_at                  timestamptz not null default now(),
  updated_at                timestamptz not null default now(),      -- ⚠️
  terminated_at             timestamptz,                              -- ⚠️
  last_reviewed_at          timestamptz,
  next_quarterly_review_at  timestamptz
);

create table ops.pipeline_runs (
  run_id            uuid primary key default gen_random_uuid(),
  trigger           text not null check (trigger in ('schedule','manual','intake')),
  requested_tickers text[],                                          -- null = whole watchlist
  force_refresh     boolean not null default false,
  status            text not null check (status in ('queued','running','succeeded','partial','failed')),
  started_at        timestamptz not null default now(),
  finished_at       timestamptz,
  tickers_total     integer not null default 0,
  tickers_ok        integer not null default 0,
  tickers_failed    integer not null default 0,
  summary           jsonb,
  error_message     text
);

-- ===================== BRONZE (append-only) =====================
create table bronze.statement_fetches (
  fetch_id         bigint generated always as identity primary key,
  ticker           text not null,
  run_id           uuid references ops.pipeline_runs,
  fetched_at       timestamptz not null default now(),
  status           text not null check (status in ('success','partial','failed')),
  error_message    text,
  yfinance_version text not null,
  payload_hash     text,
  info             jsonb,
  statements       jsonb          -- {"annual": {"balance_sheet": {...}, ...}, "quarterly": {...}}
);
create index on bronze.statement_fetches (ticker, fetched_at desc);

create table bronze.price_fetches (
  fetch_id      bigint generated always as identity primary key,
  run_id        uuid references ops.pipeline_runs,
  fetched_at    timestamptz not null default now(),
  tickers       text[] not null,     -- includes the benchmark (^JKSE)
  start_date    date not null,
  end_date      date not null,
  status        text not null check (status in ('success','partial','failed')),
  error_message text,
  payload_hash  text,
  payload       jsonb
);

-- ===================== SILVER =====================
create table silver.financial_line_items (
  ticker          text not null,
  statement       text not null check (statement in ('balance_sheet','income_statement','cash_flow')),
  frequency       text not null check (frequency in ('annual','quarterly')),
  period_end      date not null,
  line_item       text not null,              -- original yfinance label
  line_item_key   text not null,              -- snake_case
  value           numeric(28,4) not null,     -- NaN never stored
  source_fetch_id bigint not null references bronze.statement_fetches,
  updated_at      timestamptz not null default now(),
  primary key (ticker, statement, frequency, period_end, line_item)
);
create index on silver.financial_line_items (ticker, line_item_key);

create table silver.company_profiles (
  ticker             text primary key,
  long_name          text, sector text, industry text, country text, currency text,
  financial_currency text,                    -- ⚠️ F1.3: detects issuers reporting in another currency
  market_cap         numeric(24,2),
  employees          integer,
  exchange           text,
  exchange_timezone  text,                    -- ⚠️ needed to decide whether a session has closed
  source_fetch_id    bigint references bronze.statement_fetches,
  updated_at         timestamptz not null default now()
);

create table silver.price_history (            -- tickers and the benchmark ('^JKSE')
  ticker          text not null,
  trade_date      date not null,
  open numeric(18,6), high numeric(18,6), low numeric(18,6), close numeric(18,6) not null,
  adj_close       numeric(18,6),
  volume          bigint,
  source_fetch_id bigint not null references bronze.price_fetches,
  primary key (ticker, trade_date)
);

create table silver.data_quality_issues (
  id              bigint generated always as identity primary key,
  ticker          text not null,
  source          text not null check (source in ('statements','prices')),
  source_fetch_id bigint,
  check_name      text not null check (check_name in ('missing_required_item','partial_period','capex_sign',
                                                      'unrecoverable_gap','fetch_failed','currency_mismatch')),  -- ⚠️ currency_mismatch
  severity        text not null check (severity in ('info','warning','error')),
  detail          text,
  created_at      timestamptz not null default now()
);
create index on silver.data_quality_issues (ticker, created_at desc);

-- ===================== GOLD =====================
create table gold.financial_ratios (
  ticker           text not null,
  frequency        text not null check (frequency in ('annual','quarterly')),
  period_end       date not null,
  current_ratio    numeric(14,4),
  debt_to_equity   numeric(14,4),
  operating_margin numeric(14,6),
  free_cash_flow   numeric(28,2),
  fcf_margin       numeric(14,6),
  roe              numeric(14,6),
  revenue_growth   numeric(14,6),
  inputs           jsonb not null,
  flags            jsonb not null,            -- incl. LOSS_TWO_YEARS, PROFIT_WITHOUT_CASH
  risk_signal      text not null check (risk_signal in ('LOW','MEDIUM','HIGH')),
  calc_version     text not null,
  source_fetch_id  bigint not null references bronze.statement_fetches,
  computed_at      timestamptz not null default now(),
  primary key (ticker, frequency, period_end)
);

create table gold.market_signals (
  ticker                   text not null,
  as_of_date               date not null,
  close                    numeric(18,6) not null,
  return_1m                numeric(12,6),     -- 21 trading days; drives PRICE_SHOCK
  return_3m                numeric(12,6),     -- 63 trading days
  return_1y                numeric(12,6),     -- 252 trading days
  benchmark_return_1m      numeric(12,6),
  benchmark_return_3m      numeric(12,6),
  benchmark_return_1y      numeric(12,6),
  max_drawdown_90d         numeric(12,6),
  volatility_30d           numeric(12,6),
  volatility_30d_median_1y numeric(12,6),     -- ⚠️ baseline used by VOLATILITY_SPIKE
  market_cap               numeric(24,2),
  flags                    jsonb not null,
  calc_version             text not null,
  computed_at              timestamptz not null default now(),
  primary key (ticker, as_of_date)
);

create table gold.quant_scores (
  ticker              text not null,
  as_of_date          date not null,
  profile             text not null check (profile in ('partner','investment')),
  price_score         numeric(5,2),
  risk_score          numeric(5,2),
  profitability_score numeric(5,2),
  leverage_score      numeric(5,2),
  cash_flow_score     numeric(5,2),
  total_score         numeric(5,2),
  band                text check (band in ('healthy','needs_attention','weak')),
  data_coverage       numeric(5,4) not null,
  reliable            boolean not null,
  inputs              jsonb not null,           -- per metric: value, anchors, metric score
  calc_version        text not null,
  computed_at         timestamptz not null default now(),
  primary key (ticker, as_of_date)
);

-- ⚠️ "last evaluated state" per ticker: the baseline change detection compares against
create table gold.evaluation_baselines (
  ticker                  text primary key,
  financial_risk_signal   text check (financial_risk_signal in ('LOW','MEDIUM','HIGH')),
  financial_flags         jsonb not null default '[]',
  market_flags            jsonb not null default '[]',
  latest_annual_period    date,
  latest_quarterly_period date,
  run_id                  uuid references ops.pipeline_runs,
  evaluated_at            timestamptz not null default now()
);

create table gold.risk_change_events (
  id          bigint generated always as identity primary key,
  ticker      text not null,
  run_id      uuid references ops.pipeline_runs,
  detected_at timestamptz not null default now(),
  event_type  text not null check (event_type in ('risk_signal_worsened','new_high_financial_flag','new_high_market_flag','new_fiscal_period')),
  severity    text not null check (severity in ('LOW','MEDIUM','HIGH')),
  previous    jsonb,
  current     jsonb,
  status      text not null default 'open' check (status in ('open','in_review','closed')),
  review_id   uuid                              -- FK added after review.items exists
);
create index on gold.risk_change_events (ticker, status);

-- ===================== RAG =====================
create table rag.news_articles (
  article_id   bigint generated always as identity primary key,
  url          text not null unique,
  title        text not null,
  source       text,
  published_at timestamptz,
  content      text,
  provider     text not null check (provider in ('tavily')),
  fetched_at   timestamptz not null default now()
);

create table rag.news_article_tickers (
  article_id    bigint not null references rag.news_articles on delete cascade,
  ticker        text not null,
  relevance     numeric(5,4),
  query         text,
  first_seen_at timestamptz not null default now(),
  primary key (article_id, ticker)
);
create index on rag.news_article_tickers (ticker);

create table rag.news_event_returns (
  article_id  bigint not null references rag.news_articles on delete cascade,
  ticker      text not null,
  base_date   date,                              -- ⚠️ trading day t-1 actually used
  return_t1   numeric(12,6),
  return_t5   numeric(12,6),
  computed_at timestamptz not null default now(),
  primary key (article_id, ticker)
);

-- ===================== REVIEW =====================
create table review.batches (
  batch_id         uuid primary key default gen_random_uuid(),
  created_at       timestamptz not null default now(),
  status           text not null check (status in ('queued','collecting_evidence','running','awaiting_decision','decided','failed')),
  ticker_count     integer not null,
  email_sent_at    timestamptz,
  decided_at       timestamptz,
  n8n_execution_id text,                          -- ⚠️
  error_message    text
);

create table review.items (
  review_id         uuid primary key default gen_random_uuid(),
  batch_id          uuid not null references review.batches on delete cascade,
  ticker            text not null references ops.watchlist,
  review_type       text not null check (review_type in ('candidate','partner')),
  modules           text[] not null check (modules <@ array['L1','L2','L3']::text[] and cardinality(modules) >= 1),
  suggested_modules text[],
  trigger_reason    text not null check (trigger_reason in ('new_candidate','change_detected','quarterly','analyst_manual')),
  status            text not null check (status in ('pending','running','completed','failed')),
  report            jsonb,
  web_research      jsonb,
  document_analysis jsonb,
  notebook_url      text,
  report_file_name  text,
  ai_risk_level     text check (ai_risk_level in ('LOW','MEDIUM','HIGH')),
  ai_recommendation text,
  final_decision    text check (final_decision in ('PROCEED','PROCEED_WITH_CONDITIONS','DO_NOT_PROCEED','CONTINUE','CONTINUE_WITH_CONDITIONS','TERMINATE')),
  decision_notes    text,
  decided_by        text,
  decided_at        timestamptz,
  gold_snapshot     jsonb,
  llm_usage         jsonb,
  error_message     text,
  created_at        timestamptz not null default now(),
  completed_at      timestamptz,
  unique (batch_id, ticker)
);

create table review.evidence (
  id         bigint generated always as identity primary key,
  review_id  uuid not null references review.items on delete cascade,
  article_id bigint not null references rag.news_articles on delete cascade,
  unique (review_id, article_id)                -- ⚠️
);

create table rag.insights (
  insight_id     bigint generated always as identity primary key,
  review_id      uuid not null references review.items on delete cascade,
  ticker         text not null,
  module         text not null check (module in ('L2','L3')),
  finding        text not null,
  why_it_matters text,
  source_url     text,                          -- L2
  article_id     bigint references rag.news_articles on delete set null,   -- ⚠️ link to event-study returns
  page_number    integer,                       -- L3
  published_at   timestamptz,
  embedding      vector(1536) not null,
  created_at     timestamptz not null default now()
);
create index on rag.insights using hnsw (embedding vector_cosine_ops);
create index on rag.insights (ticker, created_at desc);

alter table gold.risk_change_events
  add constraint risk_change_events_review_fk foreign key (review_id) references review.items on delete set null;

-- ===================== VIEW =====================
-- The weak_fundamentals rule (D1.18) is added by migration 002 (see §8).
create view gold.v_review_suggestions as
with open_events as (
  select ticker, max(case severity when 'HIGH' then 3 when 'MEDIUM' then 2 else 1 end) as max_sev,
         array_agg(event_type order by detected_at) as events
  from gold.risk_change_events where status = 'open' group by ticker
)
select w.ticker,
       coalesce(w.analysis_modules_override,
         case when w.relationship_status = 'candidate' and w.last_reviewed_at is null then array['L1','L2','L3']
              when e.max_sev = 3 then array['L1','L2','L3']
              when e.max_sev is not null then array['L1','L2']
              when w.next_quarterly_review_at <= now() then array['L1'] end) as suggested_modules,
       case when w.analysis_modules_override is not null then 'sheet_override'
            when w.relationship_status = 'candidate' and w.last_reviewed_at is null then 'new_candidate'
            when e.max_sev is not null then 'change_detected'
            when w.next_quarterly_review_at <= now() then 'quarterly' end as trigger_reason,
       e.events
from ops.watchlist w left join open_events e using (ticker)
where w.relationship_status <> 'terminated';
```

Approved notes on the schema:
- `deal_value` is in IDR (for partners: the value of the running contract). ~~Required for every ticker~~: made **optional** on 2026-12-05 by the author (migration `003_optional_deal_value.sql`), since a candidate may be analysed before a deal size is known; when given it must be positive.
- The view-only `trigger_reason = 'sheet_override'` is stored as `analyst_manual` when a review is created.
- The `rag` and `review` tables are created now so the schema is complete; they are used from Phase 2.

## 5. Approved Libraries (backend)

| Action | Library | Purpose |
|---|---|---|
| Add | `psycopg[binary,pool]` | Postgres driver + connection pool |
| Add | `pgvector` | `vector` type adapter for psycopg |
| Add | `tenacity` | Retry with backoff (yfinance, OpenAI embeddings) |
| Add | `pandas-market-calendars` | IDX calendar (`XIDX`, verified in step 1.2): completed sessions and holidays |
| Add | `httpx` | FastAPI → n8n webhook calls |
| Add | `pytest` | Tests |
| Add | `mcp` | MCP server for the n8n synthesis agent (used from Phase 2) |
| Remove | `chromadb` | Replaced by pgvector (removed in Phase 2 with the old code) |
| Remove | `pymupdf4llm` | Gemini reads the report PDF (removed in Phase 2) |
| Remove | `tavily-python` | Tavily is called from n8n (removed in Phase 2) |
| Remove | `langchain-core`, `langchain-openai`, `langchain-text-splitters` | Embeddings use `openai` directly (removed in Phase 2) |
| Keep | fastapi, uvicorn, python-multipart, pydantic, python-dotenv, pandas, yfinance, openai | |

**Migrations:** numbered plain-SQL files plus a small runner; no Alembic.
**Runtime:** FastAPI runs in Docker (service `api`, `python:3.11-slim`), `backend/` mounted with `--reload` and `WATCHFILES_FORCE_POLLING=true`.

## 6. Approved Testing Approach

- `pytest`: unit tests with no database (ratios, market signals, scores, change detection, schema validation). Runs locally in `.venv` or through `docker compose run --rm api pytest`.
- `pytest -m integration`: integration tests against a **separate Neon branch** (`TEST_DATABASE_URL`), never the main database.

## 7. Seed Watchlist (decided, D1.1)

The 10 seed partners were decided on 2026-12-02 (IDX version, replacing the 50 US tickers). All of them report in IDR. Metrics below are from yfinance annual 2025 statements, measured on 2026-12-02.

| Ticker | Sector | Profile | Expected flags |
|---|---|---|---|
| TLKM.JK | Telecommunications | Operating margin 23%, ROE 13%, FCF Rp38T | `LOW_LIQUIDITY` (CR 0.83) |
| ASII.JK | Conglomerate / automotive | DER 0.48, ROE 14%, FCF Rp27T | none |
| ICBP.JK | Food | CR 4.15, operating margin 21%, ROE 18% | none |
| KLBF.JK | Pharmaceuticals | Almost no debt, revenue +8% | none |
| ANTM.JK | Mining | Revenue +22%, ROE 20% | none |
| UNVR.JK | Consumer goods | CR 0.74; ROE 171% from very small equity | `LOW_LIQUIDITY`; score edge case for ROE |
| SMGR.JK | Cement | Operating margin 4.5%, ROE 0.4% | `THIN_OPERATING_MARGIN` |
| AMRT.JK | Retail | Operating margin 2.5% | `THIN_OPERATING_MARGIN` |
| JSMR.JK | Toll roads | DER 2.07, CR 0.58, FCF −Rp7.4T | `HIGH_LEVERAGE`, `NEGATIVE_FCF` → HIGH |
| EXCL.JK | Telecommunications | DER 2.11, operating margin −0.5%, CR 0.47 | `HIGH_LEVERAGE`, `OPERATING_LOSS` → HIGH |

Case studies, **not** part of the seed; added as candidates through the intake sheet during the demo: **AKRA.JK** (healthy: CR 1.47, DER 0.47, ROE 20%, revenue +19%), **WIKA.JK** (stressed: negative equity, two loss years, revenue −31%), **GOTO.JK** (news-heavy: operating loss, two loss years, 23 points below IHSG over one year).

### Finding F1.1: banks are out of scope (documented limitation)

Banks cannot be analysed reliably by this system, which is recorded as an honest limitation (to be stated in the README). Measured on US banks on 2026-11-27:

| Ticker | Current ratio | D/E | Operating margin | FCF | Flags | Risk signal |
|---|---|---|---|---|---|---|
| JPM | missing | 1.38 | missing | −$148B | `NEGATIVE_FCF`, `MISSING_DATA` | MEDIUM |
| BAC | missing | 1.21 | missing | +$12.6B | `MISSING_DATA` | LOW |
| GS | missing | 3.09 | missing | −$47B | `HIGH_LEVERAGE`, `NEGATIVE_FCF`, `MISSING_DATA` | HIGH |

- Bank statements have no current assets/liabilities and no operating income, so two of the four ratios are always missing.
- High leverage is the normal business model of a bank, and bank operating cash flow swings with lending activity, so `HIGH_LEVERAGE` and `NEGATIVE_FCF` become false alarms.
- A proper bank model needs sector-specific metrics (net interest margin, non-performing loans, capital adequacy), outside the MVP scope. The same applies to IDX banks.

### Finding F1.2: IDX cash flow uses direct-method labels

IDX issuers have no `Operating Cash Flow` row in yfinance; the cash flow statement uses `Cash Flowsfromusedin Operating Activities Direct`. Operating cash flow is mapped from that label, or derived as `Free Cash Flow` − `Capital Expenditure` when the label is missing.

### Finding F1.3: some IDX issuers report in USD

ADRO, ITMG, INCO, MDKA, PGAS, BRPT and TPIA report their statements in USD while trading in IDR. Ratios are unaffected, but absolute amounts (FCF, market cap) would mix currencies. Such issuers are out of scope for the capstone version: `financial_currency ≠ MARKET_CURRENCY` produces a `currency_mismatch` data-quality issue and the score is marked unreliable.

### Finding F1.4: IHSG fell about 37% over the last year

`^JKSE` went from 8,617 (2025-12-02) to 5,435 (2026-12-02), with a low of 4,904 on 2026-11-03. Relative returns alone would make most issuers look strong, so the price aspect of the score uses both absolute and relative returns.

### Finding F1.5: IDX market-signal distributions (measured 2026-12-04)

Measured on adjusted closes from 2023-12-04 to 2026-12-04 for the seed, AKRA/WIKA/GOTO and `^JKSE`; share of trading days on which a flag would be on:

| Signal | Old threshold | Result | New threshold |
|---|---|---|---|
| 1-month return | ≤ −20% | blue chips 0–1%; stressed names 5–9% (GOTO 7.6%, WIKA 9.0%); IHSG 0.7% | unchanged |
| 90-day max drawdown | ≤ −35% | fires too often in the 2026 sell-off: SMGR 52%, AMRT 28%, UNVR 27%, IHSG 11% | ≤ −40%: AKRA, ASII, ICBP, JSMR, KLBF, TLKM 0%; SMGR 27%, WIKA 28%, EXCL 18%, UNVR 13%, ANTM 12%, GOTO 8% |
| Volatility ratio | > 2 × | 1–22% per ticker, IHSG itself 24% (mostly market-wide spikes) | > 2.5 ×: 0–8% per ticker |

Limitation: a suspended stock (WIKA, flat price) or a stock stuck at the IDX floor price of Rp50 (GOTO at times) shows zero volatility and no drawdown, so market signals look calm when they are not. Recorded as a known limitation; no extra data-quality check in Phase 1.

## 8. Decisions

| ID | Question | Decision |
|---|---|---|
| D1.1 | Seed tickers; are the case studies part of the seed? | **Decided (updated 2026-12-02):** 10 IDX tickers in §7. AKRA/WIKA/GOTO are added as candidates through the sheet during the demo |
| D1.2 | `evaluation_purpose` and `deal_value` for the seed | **Decided (updated 2026-12-02):** purposes spread across the three values; deal values between Rp5 billion and Rp500 billion, listed in the seed file for the author's review |
| D1.3 | How the seed is loaded before the n8n sheet intake exists | **Decided:** CSV `backend/seed/watchlist_seed_idx.csv` (`SEED_FILE`) loaded through the same upsert logic as `POST /watchlist` (`added_via = 'api'`) |
| D1.4 | How `POST /watchlist` decides `invalid_ticker` | **Decided:** format regex (after appending `MARKET_SUFFIX` when missing) plus a yfinance check that the ticker returns price history for the last month |
| D1.5 | Window definitions for market signals | **Decided:** trading days: 1m = 21, 3m = 63, 90d = 63, 1y = 252; returns on `adj_close`; volatility annualised with √252 |
| D1.6 | Source of `gold.market_signals.market_cap` | **Decided:** shares outstanding from the latest balance sheet × daily close |
| D1.7 | Which ratio period drives the financial `risk_signal` | **Decided:** latest complete **annual** period; quarterly ratios stored for trends |
| D1.8 | Rule combining flags into `risk_signal` | **Decided:** ≥2 HIGH → HIGH; 1 HIGH or ≥2 MEDIUM → MEDIUM; else LOW |
| D1.9 | First evaluation of a ticker (no baseline yet) | **Decided:** create the baseline only; no change events |
| D1.10 | Event severities, and which modules open events suggest | **Decided (updated 2026-12-02):** `risk_signal_worsened` = new signal level; `new_high_*` = HIGH; `new_fiscal_period` = LOW. Open events suggest `L1,L2`; HIGH events and new candidates suggest `L1,L2,L3` |
| D1.11 | Rule for `unrecoverable_gap` | **Decided:** newest stored quarter is older than the oldest quarter returned by the new fetch |
| D1.12 | Concurrent pipeline runs | **Decided:** one run at a time; a second `POST /pipeline/run` returns 409 with the running `run_id`; the caller (n8n) waits for that run and retries |
| D1.13 | Background execution | **Decided:** in-process background task; runs left `running` after a server restart are marked `failed` at startup |
| D1.14 | Price fetch when tickers need different start dates | **Decided:** one `yf.download` call (tickers + benchmark) from the earliest needed date, then per-ticker filtering |
| D1.15 | Daily schedule time (IDX closes in the afternoon WIB) | **Decided (2026-12-04):** 18:00 WIB, Monday–Friday; n8n timezone `Asia/Jakarta`. Holidays need no special handling (no new completed session → no yfinance call) |
| D1.16 | Score anchors ("good"/"bad" per metric) and aspect weights per profile | **Decided (2026-12-04):** anchors and weights in §8.1 |
| D1.17 | Market-signal thresholds for IDX (`PRICE_SHOCK`, `DEEP_DRAWDOWN`, `VOLATILITY_SPIKE`) | **Decided (2026-12-04):** `PRICE_SHOCK` 1-month return ≤ −20% (unchanged); `DEEP_DRAWDOWN` 90-day max drawdown ≤ **−40%** (was −35%); `VOLATILITY_SPIKE` 30-day volatility > **2.5 ×** its one-year median (was 2 ×). Measurements in Finding F1.5 |
| D1.18 | Precedence of the `weak_fundamentals` suggestion over the event rules | **Decided (2026-12-04):** precedence sheet override → new candidate → HIGH event → other open event → `weak_fundamentals` → quarterly. `weak_fundamentals` applies only when no event is open, the latest total score band is `weak`, and the ticker was never reviewed or last reviewed more than **30 days** ago; it suggests `L1` (L2/L3 shown as optional on the dashboard). `review.items.trigger_reason` gains the value `weak_fundamentals` (migration 002) |
| D1.19 | Price backfill length for new tickers (one year of IDX data has ~238 sessions, fewer than the 252 needed for `return_1y` and the ~273 needed for the one-year volatility median) | **Decided (2026-12-04):** **2 years** (730 calendar days) instead of one year, so every signal exists on the first run and charts get a full year of signal history |
| D1.20 | Altman formula and zones | **Decided (2026-12-05):** emerging-market Z''-score = 3.25 + 6.56·(working capital / total assets) + 3.26·(retained earnings / total assets) + 6.72·(EBIT / total assets) + 1.05·(book equity / total liabilities). Zones: > 5.85 `safe`, 4.15–5.85 `grey`, < 4.15 `distress`. Computed per annual and quarterly period (`fin-v2`) |
| D1.21 | Role of the Altman score | **Decided (2026-12-05):** `distress` → flag `DISTRESS_ZONE` (HIGH), which feeds `risk_signal` and change events; `grey` is information only. Not part of the 0–100 score (avoids double counting with leverage and profitability) |
| D1.22 | Beta | **Decided (2026-12-05):** OLS beta (cov/var) of 252 daily returns against IHSG, stored daily in `gold.market_signals.beta_1y` (`mkt-v2`). Information, dashboard filter and abnormal returns; no flag, not in the score |
| D1.23 | Relative volatility and drawdown | **Decided (2026-12-05):** `relative_volatility` = 30-day volatility / IHSG 30-day volatility; `relative_drawdown_90d` = 90-day max drawdown − IHSG 90-day max drawdown; IHSG values stored as `benchmark_volatility_30d`, `benchmark_max_drawdown_90d`. Information and dashboard filter; no flag |
| D1.24 | Abnormal return in the event study | **Decided (2026-12-05), built in Phase 2:** market model AR = R − β·R_IHSG with β = `beta_1y` of the last session before the article (no look-ahead); cumulative t−1→t+1 and t−1→t+5; new columns `abnormal_return_t1`, `abnormal_return_t5`, `beta_used` in `rag.news_event_returns`; raw returns kept |
| D1.25 | Dashboard quant filters | **Decided (2026-12-05), built in Phase 4:** watchlist filters for Altman zone, beta range and relative-drawdown range |

### 8.1 Score anchors and weights (D1.16, `score-v1`)

A metric at or better than the "good" anchor scores 100, at or worse than the "bad" anchor scores 0, linear in between. All metrics use the latest complete annual period (D1.7) except price and risk metrics, which use the latest market signals.

| Aspect | Metric | Good (100) | Bad (0) |
|---|---|---|---|
| Leverage & liquidity | Debt-to-equity | 0.5 | 2.0 |
| | Current ratio | 2.0 | 0.8 |
| Cash flow | Operating cash flow / revenue | 15% | 0% |
| | FCF margin (FCF / revenue) | 10% | −5% |
| | Earnings quality (operating cash flow / net income; net income ≤ 0 → excluded) | 1.0 | 0 |
| Profitability | Revenue growth | +10% | −10% |
| | Operating margin | 20% | 0% |
| | ROE (equity ≤ 0 → 0) | 15% | 0% |
| | Consecutive loss years (0, 1, 2) | 0 | 2 |
| Risk | 30-day annualised volatility | 20% | 60% |
| | 90-day max drawdown | −10% | −40% |
| Price performance | 1 / 3 / 12-month return | +5% / +10% / +20% | −15% / −25% / −40% |
| | 1 / 3 / 12-month return relative to IHSG | +5% / +10% / +15% | −5% / −10% / −15% |

Operating cash flow and FCF are scored as ratios to revenue (not absolute IDR) so that companies of different size are comparable (approved 2026-12-04).

Equity ≤ 0: debt-to-equity and ROE are both scored 0 (worst case) (approved 2026-12-04).

| Profile | Leverage & liquidity | Cash flow | Profitability | Risk | Price |
|---|---|---|---|---|---|
| partner (Strategic Partnership, Joint Venture) | 30 | 25 | 20 | 15 | 10 |
| investment (Minority Investment) | 15 | 10 | 30 | 20 | 25 |

## 9. Acceptance Criteria

1. `docker compose up` starts `n8n` and `api`; `GET /health` answers from the host and from inside the n8n container (`http://api:8000/health`).
2. `docker compose run --rm api python -m migrate` creates every schema, table, index and view on Neon; running it again changes nothing.
3. `pytest` (unit) passes; `pytest -m integration` passes against the test branch.
4. A full pipeline run over the seed watchlist finishes with `succeeded` or `partial`, and per-ticker failures are recorded rather than aborting the run.
5. A second run immediately after is a no-op for statements (fresh within 24 h) and prices (no new completed IDX session).
6. A simulated gap (latest price rows removed in the test branch) is closed by the next run.
7. `GET /companies/{ticker}` returns profile, ratio history, market signals with IHSG comparison, price history, scores, events and data-quality issues.
8. The AKRA/WIKA/GOTO profiles are checked against real data (scores, flags), and mismatches are reported.

## 10. Phase Report

When the phase ends: `docs/implementation-log.md` (English: Done, Deviations from plan) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses).
