-- 006_review_timeout: Phase 3 (decided 2026-12-05).
--   * D3.8: the 60-minute review timeout counts from the first status report of n8n
--     (`collecting_evidence`), not from batch creation, so a queued batch dispatched later is not failed early.

alter table review.batches add column processing_started_at timestamptz;
