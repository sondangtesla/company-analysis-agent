-- 005_review_backend: Phase 2 (decided 2026-12-05).
--   * internal relationship assessment of active partners (D2.20-D2.22), append-only history
--   * change event type `relationship_concern` (D2.21); the suggestion view is unchanged
--   * market-model abnormal returns in the event study (D1.24)

create table ops.relationship_assessments (
  id                      bigint generated always as identity primary key,
  ticker                  text not null references ops.watchlist,
  period                  text not null check (period ~ '^[0-9]{4}Q[1-4]$'),
  payment_timeliness      smallint not null check (payment_timeliness between 1 and 5),
  delivery_quality        smallint not null check (delivery_quality between 1 and 5),
  incident_count          integer not null check (incident_count >= 0),
  previous_conditions_met text not null check (previous_conditions_met in ('yes','partial','no','n/a')),
  notes                   text,
  assessor                text not null,
  source_sheet_row        integer,
  created_at              timestamptz not null default now()
);
create index on ops.relationship_assessments (ticker, created_at desc);

alter table gold.risk_change_events drop constraint risk_change_events_event_type_check;
alter table gold.risk_change_events add constraint risk_change_events_event_type_check
  check (event_type in ('risk_signal_worsened','new_high_financial_flag','new_high_market_flag',
                        'new_fiscal_period','relationship_concern'));

alter table rag.news_event_returns
  add column abnormal_return_t1 numeric(12,6),
  add column abnormal_return_t5 numeric(12,6),
  add column beta_used          numeric(12,6);
