-- 008_document_analysis_error: Phase 4 (decided 2026-12-08).
--   * D4.21: when L3 document analysis fails, the item stays running and the synthesis runs with an
--     L3 diligence gap; the failure message is kept here so C3 and the dashboard can show it.

alter table review.items add column if not exists document_analysis_error text;
