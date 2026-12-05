-- 003_optional_deal_value: deal_value becomes optional (decided by the author 2026-12-05).
-- A candidate may be analysed before any deal size is known; when present it must still be positive (IDR).
alter table ops.watchlist alter column deal_value drop not null;
