"use client";

import Link from "next/link";

import { LoadState } from "@/components/load-state";
import { ApprovalCard } from "@/components/report/approval-card";
import {
  DecisionBlock,
  DocumentBlock,
  GoldBlock,
  RecommendationBlock,
  UsageBlock,
  WebResearchBlock,
} from "@/components/report/report-sections";
import { RiskBadge } from "@/components/risk-badge";
import { ItemStatusBadge, itemFinished, POLL_MS } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useApi } from "@/hooks/use-api";
import { api, type ReviewItemReport } from "@/lib/api";
import { formatDateTime, formatRupiah } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const r = t.report;

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Header({ item }: { item: ReviewItemReport }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="flex items-baseline gap-3">
          <span className="ticker text-5xl">{shortTicker(item.ticker)}</span>
          <span className="text-lg font-medium text-muted-foreground">{r.title}</span>
        </h1>
        <Badge variant="outline">{item.review_type === "candidate" ? r.candidate : r.partner}</Badge>
        <ItemStatusBadge status={item.status} />
      </div>
      <p className="text-sm">
        <Link href={`/companies/${item.ticker}`} className="underline-offset-4 hover:underline">
          {item.company_name}
        </Link>
        {" · "}
        {item.evaluation_purpose} · {formatRupiah(item.deal_value)}
      </p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="flex gap-1">
          {item.modules.map((m) => (
            <Badge key={m} variant="secondary" title={t.module[m]}>
              {m}
            </Badge>
          ))}
        </span>
        <span>{t.triggerReason[item.trigger_reason] ?? item.trigger_reason}</span>
        <span>
          {r.created}: {formatDateTime(item.created_at)}
        </span>
        <span>
          {r.completed}: {formatDateTime(item.completed_at)}
        </span>
        <Link href={`/batches/${item.batch_id}`} className="underline underline-offset-4">
          {r.batch} {item.batch_id.slice(0, 8)}
        </Link>
      </div>
    </div>
  );
}

/** Page 4: Report (SPEC §6), the page the digest email links to. Unfinished items are polled (D4.14). */
export function ReportView({ reviewId }: { reviewId: string }) {
  const { data: item, error, loading, reload } = useApi(
    `report-${reviewId}`,
    () => api.GET("/reviews/items/{review_id}", { params: { path: { review_id: reviewId } } }),
    (report) => {
      const approval = report.document_approval;
      if (approval?.status === "running") return POLL_MS / 2;
      // a request made while the batch is still running: the buttons switch on when it has finished
      const waiting = approval?.status === "pending" && !approval.can_decline && !report.final_decision;
      return itemFinished(report.status) && !waiting ? null : POLL_MS;
    },
  );
  if (!item) {
    return (
      <section className="space-y-4">
        <Link href="/batches" className="text-sm text-muted-foreground hover:underline">
          ← {t.nav.batches}
        </Link>
        <LoadState loading={loading} error={error} onRetry={reload} />
      </section>
    );
  }
  const modules = new Set(item.modules);
  const assessment = item.relationship_assessment;
  return (
    <section className="space-y-6">
      <Link href={`/batches/${item.batch_id}`} className="text-sm text-muted-foreground hover:underline">
        ← {r.back}
      </Link>
      <Header item={item} />
      {!itemFinished(item.status) && (
        <p className="rounded-md border border-risk-medium/40 px-3 py-2 text-sm">{r.unfinished}</p>
      )}
      {item.status === "cancelled" && <p className="text-sm text-muted-foreground">{r.cancelled}</p>}
      {item.status === "failed" && (
        <p className="rounded-md border border-destructive/40 px-3 py-2 text-sm">
          <span className="font-medium">{r.failed}:</span> {item.error_message ?? t.common.notAvailable}
        </p>
      )}

      <ApprovalCard item={item} onAnswered={reload} />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Section title={r.recommendation.title}>
            <RecommendationBlock item={item} />
          </Section>
        </div>
        <Section title={r.decision.title}>
          <DecisionBlock item={item} />
        </Section>
      </div>

      {(item.report?.gold ?? item.gold) && (
        <Section title={r.gold.title} description={r.gold.description}>
          <GoldBlock item={item} />
        </Section>
      )}

      {modules.has("L1") && (
        <Section title={r.l1.title}>
          <p className="text-sm whitespace-pre-line">{item.report?.quant_analysis ?? r.recommendation.pending}</p>
        </Section>
      )}
      {modules.has("L2") && (
        <Section title={r.l2.title}>
          <WebResearchBlock item={item} />
        </Section>
      )}
      {modules.has("L3") && (
        <Section title={r.l3.title}>
          <DocumentBlock item={item} />
        </Section>
      )}

      {(item.report?.relationship_assessment || assessment) && (
        <Section title={r.relationship.title}>
          <div className="space-y-3 text-sm">
            {item.report?.relationship_assessment && <p>{item.report.relationship_assessment}</p>}
            {assessment && (
              <div className="text-xs text-muted-foreground">
                {r.relationship.latest}: {assessment.latest.period} · {t.company.assessments.payment}{" "}
                {assessment.latest.payment_timeliness} · {t.company.assessments.delivery}{" "}
                {assessment.latest.delivery_quality} · {t.company.assessments.incidents}{" "}
                {assessment.latest.incident_count}
                {assessment.concern_severity && (
                  <span className="ml-2">
                    <RiskBadge level={assessment.concern_severity} />
                  </span>
                )}
              </div>
            )}
          </div>
        </Section>
      )}

      {item.events.length > 0 && (
        <Section title={r.events.title}>
          <ul className="space-y-1 text-sm">
            {item.events.map((e) => (
              <li key={e.id} className="flex items-center gap-2">
                <RiskBadge level={e.severity} />
                {t.eventType[e.event_type] ?? e.event_type} · {formatDateTime(e.detected_at)}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {item.llm_usage && (
        <Section title={r.usage.title}>
          <UsageBlock item={item} />
        </Section>
      )}
    </section>
  );
}
