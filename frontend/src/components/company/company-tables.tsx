"use client";

import Link from "next/link";

import { FlagBadge, RiskBadge, ToneBadge } from "@/components/risk-badge";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { CompanyDetail } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { flagMessage } from "@/lib/flags";

const c = t.company;

function Empty({ text }: { text: string }) {
  return <p className="text-sm text-muted-foreground">{text}</p>;
}

export function FlagList({ detail }: { detail: CompanyDetail }) {
  const groups = [
    { label: c.flags.annual, period: detail.ratios.annual[0]?.period_end, flags: detail.ratios.annual[0]?.flags ?? [] },
    {
      label: c.flags.quarterly,
      period: detail.ratios.quarterly[0]?.period_end,
      flags: detail.ratios.quarterly[0]?.flags ?? [],
    },
    { label: c.flags.market, period: detail.market_signals?.as_of_date, flags: detail.market_signals?.flags ?? [] },
  ];
  return (
    <div className="space-y-4">
      {groups.map((g) => (
        <div key={g.label} className="space-y-2">
          <div className="text-xs text-muted-foreground">
            {g.label}
            {g.period && ` · ${formatDate(g.period)}`}
          </div>
          {g.flags.length === 0 ? (
            <Empty text={c.flags.none} />
          ) : (
            <ul className="space-y-1.5">
              {g.flags.map((f) => (
                <li key={f.code} className="flex items-start gap-2 text-sm">
                  <FlagBadge code={f.code} severity={f.severity} />
                  <span>{flagMessage(f)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}

export function EventTable({ detail }: { detail: CompanyDetail }) {
  if (detail.events.length === 0) return <Empty text={c.events.none} />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{c.events.date}</TableHead>
          <TableHead>{c.events.type}</TableHead>
          <TableHead>{c.events.severity}</TableHead>
          <TableHead>{c.events.status}</TableHead>
          <TableHead>{c.events.review}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {detail.events.map((e) => (
          <TableRow key={e.id}>
            <TableCell>{formatDateTime(e.detected_at)}</TableCell>
            <TableCell>{t.eventType[e.event_type] ?? e.event_type}</TableCell>
            <TableCell>
              <RiskBadge level={e.severity} />
            </TableCell>
            <TableCell>{t.eventStatus[e.status] ?? e.status}</TableCell>
            <TableCell>
              {e.review_id ? (
                <Link href={`/reports/${e.review_id}`} className="underline underline-offset-4">
                  {c.reviews.open}
                </Link>
              ) : (
                t.common.notAvailable
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function IssueTable({ detail }: { detail: CompanyDetail }) {
  if (detail.data_quality_issues.length === 0) return <Empty text={c.issues.none} />;
  const tone = { error: "high", warning: "medium", info: "neutral" } as const;
  return (
    <div className="max-h-72 overflow-y-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{c.issues.severity}</TableHead>
            <TableHead>{c.issues.check}</TableHead>
            <TableHead>{c.issues.detail}</TableHead>
            <TableHead>{c.issues.date}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {detail.data_quality_issues.map((i) => (
            <TableRow key={i.id}>
              <TableCell>
                <ToneBadge tone={tone[i.severity]}>{c.issues.severityLabel[i.severity] ?? i.severity}</ToneBadge>
              </TableCell>
              <TableCell className="font-mono text-xs">{i.check_name}</TableCell>
              <TableCell className="max-w-md whitespace-normal">{i.detail}</TableCell>
              <TableCell>{formatDate(i.created_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

export function AssessmentTable({ detail }: { detail: CompanyDetail }) {
  const a = c.assessments;
  if (detail.relationship_assessments.length === 0) return <Empty text={a.none} />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{a.period}</TableHead>
          <TableHead className="text-right">{a.payment}</TableHead>
          <TableHead className="text-right">{a.delivery}</TableHead>
          <TableHead className="text-right">{a.incidents}</TableHead>
          <TableHead>{a.conditions}</TableHead>
          <TableHead>{a.notes}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {detail.relationship_assessments.map((r) => (
          <TableRow key={r.id}>
            <TableCell>{r.period}</TableCell>
            <TableCell className="text-right tabular-nums">{r.payment_timeliness}</TableCell>
            <TableCell className="text-right tabular-nums">{r.delivery_quality}</TableCell>
            <TableCell className="text-right tabular-nums">{r.incident_count}</TableCell>
            <TableCell>{a.conditionsMet[r.previous_conditions_met] ?? r.previous_conditions_met}</TableCell>
            <TableCell className="max-w-md whitespace-normal">{r.notes ?? t.common.notAvailable}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function ReviewHistory({ detail }: { detail: CompanyDetail }) {
  const r = c.reviews;
  if (detail.reviews.length === 0) return <Empty text={r.none} />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{r.date}</TableHead>
          <TableHead>{r.modules}</TableHead>
          <TableHead>{r.trigger}</TableHead>
          <TableHead>{r.status}</TableHead>
          <TableHead>{r.aiRisk}</TableHead>
          <TableHead>{r.recommendation}</TableHead>
          <TableHead>{r.decision}</TableHead>
          <TableHead>{r.report}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {detail.reviews.map((item) => (
          <TableRow key={item.review_id}>
            <TableCell>{formatDateTime(item.created_at)}</TableCell>
            <TableCell>
              <div className="flex gap-1">
                {item.modules.map((m) => (
                  <Badge key={m} variant="secondary">
                    {m}
                  </Badge>
                ))}
              </div>
            </TableCell>
            <TableCell>{t.triggerReason[item.trigger_reason] ?? item.trigger_reason}</TableCell>
            <TableCell>{t.itemStatus[item.status]}</TableCell>
            <TableCell>
              <RiskBadge level={item.ai_risk_level} />
            </TableCell>
            <TableCell>
              {item.ai_recommendation
                ? (t.decision[item.ai_recommendation as keyof typeof t.decision] ?? item.ai_recommendation)
                : t.common.notAvailable}
            </TableCell>
            <TableCell>{item.final_decision ? t.decision[item.final_decision] : t.common.notAvailable}</TableCell>
            <TableCell>
              <Link href={`/reports/${item.review_id}`} className="underline underline-offset-4">
                {r.open}
              </Link>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
