"use client";

import { ExternalLink } from "lucide-react";

import { RiskBadge, ToneBadge } from "@/components/risk-badge";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { ReviewItemReport } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber, formatPercent, formatRupiah, toNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { flagLabel, flagMessage } from "@/lib/flags";

const r = t.report;

function hostOf(href: string): string {
  try {
    return new URL(href).hostname.replace(/^www\./, "");
  } catch {
    return href;
  }
}

function SourceLink({ href, children }: { href: string; children?: React.ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 break-all underline underline-offset-4"
    >
      {children ?? hostOf(href)}
      <ExternalLink className="size-3 shrink-0" aria-hidden />
    </a>
  );
}

function Page({ page }: { page?: number | null }) {
  if (!page) return null;
  return (
    <span className="text-xs text-muted-foreground">
      {r.l3.page} {page}
    </span>
  );
}

/** Signed percent with the risk colours: negative red, positive green. */
function Return({ value }: { value?: string | number | null }) {
  const n = toNumber(value);
  if (n === null) return <span className="text-muted-foreground">{t.common.notAvailable}</span>;
  return <span className={n < 0 ? "text-risk-high" : n > 0 ? "text-risk-low" : ""}>{formatPercent(n, 1)}</span>;
}

export function RecommendationBlock({ item }: { item: ReviewItemReport }) {
  const report = item.report;
  if (!report) return <p className="text-sm text-muted-foreground">{r.recommendation.pending}</p>;
  return (
    <div className="max-w-[72ch] space-y-4 text-sm leading-relaxed">
      <div className="flex flex-wrap items-center gap-3">
        <RiskBadge level={report.risk_level} />
        <span className="text-base font-semibold">
          {t.decision[report.recommendation as keyof typeof t.decision] ?? report.recommendation}
        </span>
      </div>
      <p className="text-base">{report.headline}</p>
      <div>
        <div className="text-xs text-muted-foreground">{r.recommendation.summary}</div>
        <p>{report.risk_summary_reason}</p>
      </div>
      {report.recommended_conditions.length > 0 && (
        <div>
          <div className="text-xs text-muted-foreground">{r.recommendation.conditions}</div>
          <ol className="list-decimal space-y-1 pl-5">
            {report.recommended_conditions.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ol>
        </div>
      )}
      {report.key_changes.length > 0 && (
        <div>
          <div className="text-xs text-muted-foreground">{r.recommendation.keyChanges}</div>
          <ul className="list-disc space-y-1 pl-5">
            {report.key_changes.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
      {report.diligence_gaps.length > 0 && (
        <div>
          <div className="text-xs text-muted-foreground">{r.recommendation.gaps}</div>
          <ul className="list-disc space-y-1 pl-5">
            {report.diligence_gaps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function DecisionBlock({ item }: { item: ReviewItemReport }) {
  if (!item.final_decision) {
    // a failed or cancelled item never reaches the decision form
    const text = item.status === "failed" || item.status === "cancelled" ? t.common.notAvailable : r.decision.pending;
    return <p className="text-sm text-muted-foreground">{text}</p>;
  }
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
      <dt className="text-muted-foreground">{r.decision.title}</dt>
      <dd className="font-semibold">{t.decision[item.final_decision]}</dd>
      <dt className="text-muted-foreground">{r.decision.by}</dt>
      <dd>{item.decided_by ?? t.common.notAvailable}</dd>
      <dt className="text-muted-foreground">{r.decision.at}</dt>
      <dd>{formatDateTime(item.decided_at)}</dd>
      <dt className="text-muted-foreground">{r.decision.notes}</dt>
      <dd className="whitespace-pre-line">{item.decision_notes ?? t.common.notAvailable}</dd>
    </dl>
  );
}

export function GoldBlock({ item }: { item: ReviewItemReport }) {
  const gold = item.report?.gold ?? item.gold;
  if (!gold) return null;
  const market = (gold.market_signals ?? {}) as Record<string, unknown>;
  const ratios = (gold.latest_annual_ratios ?? {}) as Record<string, unknown>;
  const num = (v: unknown) => toNumber(v as number | null);
  const tiles: [string, React.ReactNode][] = [
    [r.gold.score, `${formatNumber(gold.total_score, 1)} · ${t.band[gold.band as keyof typeof t.band] ?? ""}`],
    [r.gold.riskSignal, <RiskBadge key="risk" level={gold.risk_signal} />],
    [r.gold.coverage, formatPercent(gold.data_coverage, 0)],
    [r.gold.return1m, <Return key="r1m" value={num(market.return_1m)} />],
    [r.gold.return1y, <Return key="r1y" value={num(market.return_1y)} />],
    [r.gold.drawdown, formatPercent(num(market.max_drawdown_90d), 1)],
    [
      r.gold.altman,
      `${formatNumber(num(ratios.altman_z), 2)}${ratios.altman_zone ? ` · ${t.altmanZone[ratios.altman_zone as keyof typeof t.altmanZone] ?? ratios.altman_zone}` : ""}`,
    ],
    [r.gold.der, formatNumber(num(ratios.debt_to_equity), 2)],
    [r.gold.roe, formatPercent(num(ratios.roe), 1)],
  ];
  return (
    <div className="space-y-3">
      {gold.score_as_of && <p className="text-xs text-muted-foreground">{r.gold.asOf(formatDate(gold.score_as_of))}</p>}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {tiles.map(([label, value]) => (
          <div key={label} className="rounded-lg border px-3 py-2">
            <div className="text-xs text-muted-foreground">{label}</div>
            <div className="mt-1 text-sm font-semibold">{value}</div>
          </div>
        ))}
      </div>
      {gold.aspect_scores && (
        <div className="flex flex-wrap gap-2 text-xs">
          {Object.entries(gold.aspect_scores).map(([aspect, score]) => (
            <Badge key={aspect} variant="secondary">
              {t.aspect[aspect] ?? aspect}: {formatNumber(score, 0)}
            </Badge>
          ))}
        </div>
      )}
      {gold.flags.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {gold.flags.map((f) => (
            <span key={f.code} title={flagMessage(f)}>
              <ToneBadge
                tone={f.severity === "HIGH" ? "high" : f.severity === "MEDIUM" ? "medium" : "low"}
                className="text-[11px]"
              >
                {flagLabel(f.code)}
              </ToneBadge>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function WebResearchBlock({ item }: { item: ReviewItemReport }) {
  const web = item.web_research;
  if (!web) return <p className="text-sm text-muted-foreground">{r.l2.empty}</p>;
  const reasons = new Map(web.articles.map((a) => [a.url.replace(/\/$/, ""), a.relevance_reason]));
  return (
    <div className="space-y-5 text-sm">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <div className="text-xs text-muted-foreground">{r.l2.tone}</div>
          <p>{web.overall_tone}</p>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">{r.l2.themes}</div>
          <div className="mt-1 flex flex-wrap gap-1">
            {web.main_themes.map((theme) => (
              <Badge key={theme} variant="secondary">
                {theme}
              </Badge>
            ))}
          </div>
        </div>
      </div>
      {item.report?.price_news_correlation && (
        <div>
          <div className="text-xs text-muted-foreground">{r.l2.correlation}</div>
          <p>{item.report.price_news_correlation}</p>
        </div>
      )}
      <div className="space-y-3">
        <div className="text-xs text-muted-foreground">{r.l2.insights}</div>
        {web.insights.map((insight, i) => (
          <div key={`${insight.source_url}-${i}`} className="space-y-1 rounded-lg border p-3">
            <p className="font-medium">{insight.finding}</p>
            <p className="text-muted-foreground">
              <span className="text-foreground">{r.l2.whyItMatters}:</span> {insight.why_it_matters}
            </p>
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <SourceLink href={insight.source_url} />
              {insight.published_at && <span className="text-muted-foreground">{formatDate(insight.published_at)}</span>}
            </div>
          </div>
        ))}
      </div>
      {item.articles.length > 0 && (
        <div className="space-y-2">
          <div className="text-xs text-muted-foreground">{r.l2.articles}</div>
          <p className="text-xs text-muted-foreground">{r.l2.articlesNote}</p>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{r.l2.article}</TableHead>
                <TableHead>{r.l2.published}</TableHead>
                <TableHead className="text-right">{r.l2.relevance}</TableHead>
                <TableHead className="text-right">{r.l2.returnT1}</TableHead>
                <TableHead className="text-right">{r.l2.returnT5}</TableHead>
                <TableHead className="text-right">{r.l2.abnormalT1}</TableHead>
                <TableHead className="text-right">{r.l2.abnormalT5}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {item.articles.map((a) => (
                <TableRow key={a.article_id}>
                  <TableCell className="max-w-sm whitespace-normal">
                    <SourceLink href={a.url}>{a.title}</SourceLink>
                    <div className="text-xs text-muted-foreground">
                      {a.source}
                      {reasons.get(a.url.replace(/\/$/, "")) && ` · ${reasons.get(a.url.replace(/\/$/, ""))}`}
                    </div>
                  </TableCell>
                  <TableCell>{formatDate(a.published_at)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatPercent(a.relevance, 0)}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Return value={a.return_t1} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Return value={a.return_t5} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Return value={a.abnormal_return_t1} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    <Return value={a.abnormal_return_t5} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

type Finding = NonNullable<ReviewItemReport["document_analysis"]>["disclosed_risks"][number];

function FindingList({ title, findings }: { title: string; findings: Finding[] }) {
  return (
    <div className="space-y-2">
      <div className="text-xs text-muted-foreground">{title}</div>
      {findings.map((f, i) => (
        <div key={i} className="space-y-1 rounded-lg border p-3">
          {f.not_found ? (
            <p className="text-muted-foreground">{r.l3.notFound}</p>
          ) : (
            <p className="font-medium">{f.finding}</p>
          )}
          {f.why_it_matters && (
            <p className="text-muted-foreground">
              <span className="text-foreground">{r.l2.whyItMatters}:</span> {f.why_it_matters}
            </p>
          )}
          <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
            {f.section && (
              <span>
                {r.l3.section}: {f.section}
              </span>
            )}
            <Page page={f.page_number} />
          </div>
        </div>
      ))}
    </div>
  );
}

type DocumentReport = NonNullable<ReviewItemReport["document_analysis"]>;

/** Which part of the report the model read. Only present when the file was cut. */
function PageSelectionNote({ selection }: { selection: NonNullable<DocumentReport["page_selection"]> }) {
  const name = (section: string) => r.l3.selectionSection[section] ?? section;
  const cut = selection.sections_cut ?? [];
  return (
    <div className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
      <p>{r.l3.pagesAnalysed(selection.page_map.length, selection.total_pages)}</p>
      {selection.sections_missing.length > 0 && (
        <p>
          {r.l3.sectionsMissing}: {selection.sections_missing.map(name).join(", ")}
        </p>
      )}
      {cut.length > 0 && (
        <p>
          {r.l3.sectionsCut}: {cut.map((c) => r.l3.sectionCut(name(c.section), c.included, c.pages)).join(", ")}
        </p>
      )}
    </div>
  );
}

function Checklist({ entries }: { entries: DocumentReport["analyst_checklist"] }) {
  return (
    <div className="space-y-2">
      <div className="text-xs text-muted-foreground">{r.l3.checklist}</div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{r.l3.checklistItem}</TableHead>
            <TableHead>{r.l3.checklistAnswer}</TableHead>
            <TableHead>{r.l3.page}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {entries.map((entry) => (
            <TableRow key={entry.item} className="align-top">
              <TableCell className="min-w-40 whitespace-normal font-medium">
                {r.l3.checklistLabel[entry.item] ?? entry.item}
              </TableCell>
              <TableCell className="min-w-72 whitespace-normal">
                {entry.status === "found" ? entry.summary : <ToneBadge tone="neutral">{r.l3.notFound}</ToneBadge>}
                {entry.status === "not_found" && entry.summary && (
                  <p className="mt-1 text-muted-foreground">{entry.summary}</p>
                )}
              </TableCell>
              <TableCell title={entry.section ?? undefined}>{entry.page_number ?? t.common.notAvailable}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

export function DocumentBlock({ item }: { item: ReviewItemReport }) {
  const doc = item.document_analysis;
  if (!doc) return <p className="text-sm text-muted-foreground">{r.l3.empty}</p>;
  return (
    <div className="space-y-5 text-sm">
      <div className="flex flex-wrap items-center gap-4">
        <span className="font-medium">{r.l3.fiscalYear(doc.fiscal_year)}</span>
        {item.report_file_name && (
          <span className="text-muted-foreground">
            {r.l3.file}: {item.report_file_name}
          </span>
        )}
        {item.notebook_url && <SourceLink href={item.notebook_url}>{r.l3.notebook}</SourceLink>}
      </div>
      {item.document_analysis_reused_from && (
        <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          {r.l3.reused}{" "}
          <Link href={`/reports/${item.document_analysis_reused_from}`} className="font-medium text-primary underline-offset-4 hover:underline">
            {r.l3.reusedLink}
          </Link>
        </p>
      )}
      {doc.page_selection?.trimmed && <PageSelectionNote selection={doc.page_selection} />}
      <p className="text-xs text-muted-foreground">{r.l3.citationNote}</p>
      <div className="space-y-2">
        <div className="text-xs text-muted-foreground">{r.l3.figures}</div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{r.l3.metric}</TableHead>
              <TableHead className="text-right">{r.l3.reportValue}</TableHead>
              <TableHead className="text-right">{r.l3.yfinanceValue}</TableHead>
              <TableHead className="text-right">{r.l3.difference}</TableHead>
              <TableHead>{r.l3.page}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {doc.figure_checks.map((f) => (
              <TableRow key={f.metric}>
                <TableCell>{r.l3.metricLabel[f.metric] ?? f.metric}</TableCell>
                <TableCell className="text-right tabular-nums">{formatRupiah(f.report_value)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatRupiah(f.yfinance_value)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatPercent(f.difference_pct, 2)}</TableCell>
                <TableCell>{f.page_number ?? t.common.notAvailable}</TableCell>
                <TableCell>
                  {f.not_found ? (
                    <ToneBadge tone="neutral">{r.l3.notFound}</ToneBadge>
                  ) : f.matches === true ? (
                    <ToneBadge tone="low">{r.l3.match}</ToneBadge>
                  ) : f.matches === false ? (
                    <ToneBadge tone="high">{r.l3.mismatch}</ToneBadge>
                  ) : null}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-1 rounded-lg border p-3">
          <div className="text-xs text-muted-foreground">{r.l3.auditor}</div>
          <p className="font-medium">{r.l3.opinion[doc.auditor_opinion.opinion] ?? doc.auditor_opinion.opinion}</p>
          {doc.auditor_opinion.auditor && <p>{doc.auditor_opinion.auditor}</p>}
          <Page page={doc.auditor_opinion.page_number} />
        </div>
        <div className="space-y-1 rounded-lg border p-3">
          <div className="text-xs text-muted-foreground">{r.l3.goingConcern}</div>
          <p className="font-medium">{r.l3.doubt[doc.going_concern.doubt] ?? doc.going_concern.doubt}</p>
          {doc.going_concern.detail && <p>{doc.going_concern.detail}</p>}
          <Page page={doc.going_concern.page_number} />
        </div>
      </div>
      {doc.analyst_checklist.length > 0 && <Checklist entries={doc.analyst_checklist} />}
      <FindingList title={r.l3.disclosedRisks} findings={doc.disclosed_risks} />
      <FindingList title={r.l3.narrative} findings={doc.narrative_vs_numbers} />
      <FindingList title={r.l3.newInsights} findings={doc.new_insights} />
    </div>
  );
}

export function UsageBlock({ item }: { item: ReviewItemReport }) {
  const usage = item.llm_usage;
  if (!usage) return null;
  const u = r.usage;
  return (
    <div className="space-y-2 text-sm">
      <p>
        {u.tokens(formatNumber(usage.total_input_tokens, 0), formatNumber(usage.total_output_tokens, 0))}
        {" · "}
        {u.cost}:{" "}
        {usage.cost_complete && usage.total_cost_usd !== null && usage.total_cost_usd !== undefined
          ? `US$${formatNumber(usage.total_cost_usd, 4)}`
          : u.costIncomplete}
      </p>
      <ul className="text-xs text-muted-foreground">
        {usage.calls.map((call, i) => (
          <li key={i}>
            {call.step} · {call.model ?? call.provider} · {formatNumber(call.input_tokens, 0)} /{" "}
            {formatNumber(call.output_tokens, 0)}
          </li>
        ))}
      </ul>
    </div>
  );
}
