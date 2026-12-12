"use client";

import Link from "next/link";
import { Fragment, useState } from "react";

import { LoadState } from "@/components/load-state";
import { ToneBadge } from "@/components/risk-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { api, type ComparisonDetail } from "@/lib/api";
import { factRows, type FactRow } from "@/lib/comparison";
import { formatDate, formatDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const c = t.compare;

const POLL_MS = 5000;
const LONG_VALUE = 180;

type Sheet = ComparisonDetail["facts"];
type Narrative = NonNullable<ComparisonDetail["narrative"]>;
type Claim = Narrative["key_differences"][number];

/** One stored comparison: warnings, the fact table (the reference) and then the narrative. */
export function ComparisonResult({ comparisonId }: { comparisonId: string }) {
  const { data, error, loading, reload } = useApi(
    `comparison-${comparisonId}`,
    () => api.GET("/comparisons/{comparison_id}", { params: { path: { comparison_id: comparisonId } } }),
    (comparison) => (comparison.status === "queued" ? POLL_MS : null),
  );
  if (!data) return <LoadState loading={loading} error={error} onRetry={reload} />;

  return (
    <div className="space-y-6">
      <p className="text-sm">
        <span className="font-medium">{c.needOf}:</span> {data.business_need}
        <span className="text-muted-foreground">
          {" · "}
          {c.createdAt(formatDateTime(data.created_at))}
        </span>
      </p>

      {data.facts.warnings.length > 0 && (
        <div className="rounded-lg border border-risk-medium/60 px-4 py-3 text-sm">
          <h2 className="font-semibold">{c.warnings}</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {data.facts.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <Facts sheet={data.facts} />

      <div className="space-y-3">
        <h2 className="font-heading text-lg font-semibold">{c.narrative}</h2>
        {data.status === "queued" && (
          <p role="status" className="text-sm text-muted-foreground">
            {c.queued}
          </p>
        )}
        {data.status === "failed" && (
          <div className="rounded-lg border border-destructive/40 px-4 py-3 text-sm">
            <p>{c.failed}</p>
            {data.error_message && <p className="mt-1 text-xs break-all text-muted-foreground">{data.error_message}</p>}
          </div>
        )}
        {data.narrative && <NarrativeView narrative={data.narrative} sheet={data.facts} />}
        <p className="text-xs text-muted-foreground">{c.disclaimer}</p>
      </div>
    </div>
  );
}

function Facts({ sheet }: { sheet: Sheet }) {
  const rows = factRows(sheet.facts);
  const groups = [
    { label: c.criticalGroup, rows: rows.filter((row) => row.critical) },
    { label: c.otherGroup, rows: rows.filter((row) => !row.critical) },
  ].filter((group) => group.rows.length > 0);

  return (
    <div className="space-y-2">
      <h2 className="font-heading text-lg font-semibold">{c.facts}</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{c.fact}</TableHead>
            {sheet.companies.map((company) => (
              <TableHead key={company.ticker} className="h-auto py-2 align-top whitespace-normal">
                <span className="text-sm font-semibold text-foreground">{shortTicker(company.ticker)}</span>
                <span className="block font-normal">{company.company_name}</span>
                <span className="block font-normal">
                  {c.reviewed(formatDate(company.reviewed_at))} · {company.modules.join(", ")}
                </span>
                <Link href={`/reports/${company.review_id}`} className="font-normal underline underline-offset-4">
                  {c.openReport}
                </Link>
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {groups.map((group) => (
            <Fragment key={group.label}>
              <TableRow>
                <TableCell colSpan={sheet.companies.length + 1} className="bg-muted/40 text-xs font-semibold">
                  {group.label}
                </TableCell>
              </TableRow>
              {group.rows.map((row) => (
                <Row key={row.key} row={row} sheet={sheet} />
              ))}
            </Fragment>
          ))}
        </TableBody>
      </Table>
      <p className="text-xs text-muted-foreground">{c.markNote}</p>
    </div>
  );
}

function Row({ row, sheet }: { row: FactRow; sheet: Sheet }) {
  const mark = sheet.marks[row.key];
  return (
    <TableRow>
      <th scope="row" className="min-w-40 px-3 py-2.5 text-left align-top text-sm font-medium">
        {row.label}
      </th>
      {sheet.companies.map((company) => {
        const fact = row.cells[company.ticker];
        return (
          <TableCell key={company.ticker} className="min-w-56 align-top whitespace-normal">
            {fact ? <Value text={fact.value} /> : <span className="text-muted-foreground">{t.common.notAvailable}</span>}
            <span className="flex flex-wrap gap-3">
              {fact?.critical && <ToneBadge tone="high">{c.critical}</ToneBadge>}
              {mark?.stronger.includes(company.ticker) && <ToneBadge tone="low">{c.stronger}</ToneBadge>}
              {mark?.weaker.includes(company.ticker) && <ToneBadge tone="medium">{c.weaker}</ToneBadge>}
            </span>
          </TableCell>
        );
      })}
    </TableRow>
  );
}

/** Long answers (checklist, conditions) start folded so the rows stay comparable. */
function Value({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  if (text.length <= LONG_VALUE) return <p>{text}</p>;
  return (
    <div>
      <p className={open ? undefined : "line-clamp-4"}>{text}</p>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="text-xs underline underline-offset-4"
      >
        {open ? c.less : c.more}
      </button>
    </div>
  );
}

function NarrativeView({ narrative, sheet }: { narrative: Narrative; sheet: Sheet }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        {narrative.companies.map((company) => (
          <Card key={company.ticker}>
            <CardHeader>
              <CardTitle>{shortTicker(company.ticker)}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <Claims title={c.strengths} claims={company.strengths} sheet={sheet} />
              <Claims title={c.weaknesses} claims={company.weaknesses} sheet={sheet} />
              <Claims title={c.tradeoff} claims={[company.tradeoff]} sheet={sheet} />
              <Claims title={c.needFit} claims={company.need_fit} sheet={sheet} />
            </CardContent>
          </Card>
        ))}
      </div>
      <Card>
        <CardContent className="text-sm">
          <Claims title={c.differences} claims={narrative.key_differences} sheet={sheet} />
        </CardContent>
      </Card>
    </div>
  );
}

/** Every claim shows the facts it rests on, so it can be checked without leaving the page. */
function Claims({ title, claims, sheet }: { title: string; claims: Claim[]; sheet: Sheet }) {
  return (
    <div className="space-y-1.5">
      <h3 className="font-semibold">{title}</h3>
      {claims.length === 0 && <p className="text-muted-foreground">{c.none}</p>}
      <ul className="space-y-2">
        {claims.map((claim) => {
          const facts = claim.fact_ids.flatMap((id) => sheet.facts.filter((fact) => fact.id === id));
          return (
            <li key={claim.text}>
              <p>{claim.text}</p>
              <details className="text-xs text-muted-foreground">
                <summary className="cursor-pointer">{c.basis(facts.length)}</summary>
                <ul className="mt-1 space-y-1 border-l pl-3">
                  {facts.map((fact) => (
                    <li key={fact.id}>
                      <span className="font-medium text-foreground">
                        {shortTicker(fact.ticker)} · {fact.label}:
                      </span>{" "}
                      {fact.value}
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
