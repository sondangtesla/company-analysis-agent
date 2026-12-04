-- 002_weak_fundamentals: D1.18 (decided 2026-12-04).
-- Precedence: sheet override -> new candidate -> HIGH event -> other open event
--             -> weak_fundamentals -> quarterly.
-- weak_fundamentals: no open event, latest total score band is 'weak', and the ticker was never
-- reviewed or last reviewed more than 30 days ago. Suggests L1 (L2/L3 are shown as optional).

alter table review.items drop constraint items_trigger_reason_check;
alter table review.items add constraint items_trigger_reason_check
  check (trigger_reason in ('new_candidate','change_detected','weak_fundamentals','quarterly','analyst_manual'));

create or replace view gold.v_review_suggestions as
with open_events as (
  select ticker, max(case severity when 'HIGH' then 3 when 'MEDIUM' then 2 else 1 end) as max_sev,
         array_agg(event_type order by detected_at) as events
  from gold.risk_change_events where status = 'open' group by ticker
),
latest_score as (
  select distinct on (ticker) ticker, band
  from gold.quant_scores
  order by ticker, as_of_date desc
),
classified as (
  select w.ticker, w.analysis_modules_override, e.max_sev, e.events,
         (w.relationship_status = 'candidate' and w.last_reviewed_at is null) as is_new_candidate,
         (s.band = 'weak'
          and (w.last_reviewed_at is null or w.last_reviewed_at < now() - interval '30 days')) as is_weak,
         (w.next_quarterly_review_at <= now()) as is_quarterly_due
  from ops.watchlist w
  left join open_events e using (ticker)
  left join latest_score s using (ticker)
  where w.relationship_status <> 'terminated'
)
select ticker,
       coalesce(analysis_modules_override,
         case when is_new_candidate then array['L1','L2','L3']
              when max_sev = 3 then array['L1','L2','L3']
              when max_sev is not null then array['L1','L2']
              when is_weak then array['L1']
              when is_quarterly_due then array['L1'] end) as suggested_modules,
       case when analysis_modules_override is not null then 'sheet_override'
            when is_new_candidate then 'new_candidate'
            when max_sev is not null then 'change_detected'
            when is_weak then 'weak_fundamentals'
            when is_quarterly_due then 'quarterly' end as trigger_reason,
       events
from classified;
