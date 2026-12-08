-- 007_review_cancel: Phase 4 (decided 2026-12-08).
--   * D4.20: a running batch can be cancelled from the dashboard; the batch and its unfinished items
--     get the status `cancelled` (the n8n execution is stopped through the n8n public API).

alter table review.batches drop constraint batches_status_check;
alter table review.batches add constraint batches_status_check
  check (status in ('queued','collecting_evidence','running','awaiting_decision','decided','failed','cancelled'));

alter table review.items drop constraint items_status_check;
alter table review.items add constraint items_status_check
  check (status in ('pending','running','completed','failed','cancelled'));
