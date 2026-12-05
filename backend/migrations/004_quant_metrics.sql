-- 004_quant_metrics: quantitative-finance additions (D1.20-D1.23, decided 2026-12-05).
alter table gold.financial_ratios
  add column altman_z    numeric(14,4),
  add column altman_zone text check (altman_zone in ('safe','grey','distress'));

alter table gold.market_signals
  add column beta_1y                    numeric(12,6),
  add column benchmark_volatility_30d   numeric(12,6),
  add column benchmark_max_drawdown_90d numeric(12,6),
  add column relative_volatility        numeric(12,6),
  add column relative_drawdown_90d      numeric(12,6);
