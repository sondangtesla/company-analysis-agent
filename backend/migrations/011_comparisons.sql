-- 011_comparisons: stored company comparisons (approved 2026-12-11, implementation/comparison_design.md).
-- `facts` is the sheet as it was when the comparison was made; `narrative` is filled only after validation.

create table review.comparisons (
  comparison_id  uuid primary key default gen_random_uuid(),
  created_at     timestamptz not null default now(),
  business_need  text not null check (char_length(business_need) between 10 and 300),
  tickers        text[] not null check (cardinality(tickers) between 2 and 4),
  facts          jsonb not null,
  narrative      jsonb,
  status         text not null default 'queued' check (status in ('queued','completed','failed')),
  error_message  text,
  llm_usage      jsonb
);
