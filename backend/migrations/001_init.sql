-- 001_init: approved Phase 1 schema (implementation/fase1.md §4, approved 2026-11-27 / 2026-12-02).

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
