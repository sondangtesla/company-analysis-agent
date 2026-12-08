-- 009_document_analysis_reuse: Phase 4 (decided 2026-12-08).
--   * D4.22: the L3 result of an annual report is reused when the same PDF (same ticker and Drive
--     md5Checksum) was analysed before; Gemini is not called again.

alter table review.items add column if not exists report_file_md5 text;
alter table review.items add column if not exists document_analysis_reused_from uuid
  references review.items (review_id) on delete set null;

create index if not exists items_ticker_report_md5_idx on review.items (ticker, report_file_md5)
  where document_analysis is not null;
