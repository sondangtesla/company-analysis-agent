-- 010_document_approvals: analyst approval for a report the page selection cannot handle (approved 2026-12-11,
-- implementation/l3_approval_design.md). One row per review item and requested file; the newest request is the
-- current one, older rows keep their approval so the monthly allowance stays correct.

create table review.document_approvals (
  review_id               uuid not null references review.items on delete cascade,
  file_md5                text not null,
  file_name               text not null,
  page_count              integer not null check (page_count > 0),
  size_bytes              bigint not null check (size_bytes > 0),
  reason                  text not null check (reason in ('no_statements','no_notes','notes_truncated')),
  status                  text not null default 'pending'
                          check (status in ('pending','running','done','failed','declined','closed')),
  requested_at            timestamptz not null default now(),
  approved_at             timestamptz,
  previous_risk_level     text check (previous_risk_level in ('LOW','MEDIUM','HIGH')),
  previous_recommendation text,
  primary key (review_id, file_md5)
);
