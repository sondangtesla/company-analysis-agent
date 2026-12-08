"use client";

import Link from "next/link";

import { AspectChart } from "@/components/company/aspect-chart";
import {
  AssessmentTable,
  EventTable,
  FlagList,
  IssueTable,
  ReviewHistory,
} from "@/components/company/company-tables";
import { PriceChart } from "@/components/company/price-chart";
import { RatioTrends } from "@/components/company/ratio-trends";
import { LoadState } from "@/components/load-state";
import { BandBadge, RiskBadge } from "@/components/risk-badge";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useApi } from "@/hooks/use-api";
import { api, type CompanyDetail } from "@/lib/api";
import { aspectScores, eventMarkers, rebasedPrices } from "@/lib/company";
import { formatDate, formatNumber, formatPercent, formatRupiah } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const c = t.company;

function Stat({ label, children, note }: { label: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <div className="rounded-lg border px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 flex items-center gap-2 text-lg font-semibold">{children}</div>
      {note && <div className="text-xs text-muted-foreground">{note}</div>}
    </div>
  );
}

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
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

function Header({ detail }: { detail: CompanyDetail }) {
  const w = detail.watchlist;
  const score = detail.latest_score;
  const market = detail.market_signals;
  const annual = detail.ratios.annual[0];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="ticker text-5xl">{shortTicker(detail.ticker)}</h1>
            <Badge variant="outline">{t.relationshipStatus[w.relationship_status]}</Badge>
          </div>
          <p className="text-sm">{w.company_name}</p>
          {detail.profile?.sector && (
            <p className="text-xs text-muted-foreground">
              {c.sector}: {detail.profile.sector}
              {detail.profile.industry && ` · ${detail.profile.industry}`}
            </p>
          )}
        </div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          <dt className="text-muted-foreground">{c.purpose}</dt>
          <dd>{w.evaluation_purpose}</dd>
          <dt className="text-muted-foreground">{c.dealValue}</dt>
          <dd>{formatRupiah(w.deal_value)}</dd>
          <dt className="text-muted-foreground">{c.reportLocation}</dt>
          <dd>
            {w.report_location ? (
              <a href={w.report_location} target="_blank" rel="noreferrer" className="underline underline-offset-4">
                {c.open}
              </a>
            ) : (
              t.common.notAvailable
            )}
          </dd>
        </dl>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Stat
          label={c.stats.totalScore}
          note={score ? c.stats.coverage(formatPercent(score.data_coverage, 0)) : undefined}
        >
          {formatNumber(score?.total_score, 1)}
          <BandBadge band={score?.band} />
        </Stat>
        <Stat label={c.stats.riskSignal} note={annual ? formatDate(annual.period_end) : undefined}>
          <RiskBadge level={annual?.risk_signal} />
        </Stat>
        <Stat label={c.stats.close} note={market ? formatDate(market.as_of_date) : undefined}>
          {formatRupiah(market?.close)}
        </Stat>
        <Stat label={c.stats.beta}>{formatNumber(market?.beta_1y, 2)}</Stat>
        <Stat label={c.stats.relativeDrawdown}>{formatPercent(market?.relative_drawdown_90d, 1)}</Stat>
        <Stat label={c.stats.relativeVolatility}>{formatNumber(market?.relative_volatility, 2)}×</Stat>
      </div>
    </div>
  );
}

/** Page 2: Ticker detail (SPEC §6). */
export function CompanyView({ ticker }: { ticker: string }) {
  const { data, error, loading, reload } = useApi(`company-${ticker}`, () =>
    api.GET("/companies/{ticker}", { params: { path: { ticker } } }),
  );
  if (!data) {
    return (
      <section className="space-y-4">
        <Link href="/" className="text-sm text-muted-foreground hover:underline">
          ← {c.back}
        </Link>
        <LoadState loading={loading} error={error} onRetry={reload} />
      </section>
    );
  }
  const points = rebasedPrices(data);
  const score = data.latest_score;
  return (
    <section className="space-y-6">
      <Link href="/" className="text-sm text-muted-foreground hover:underline">
        ← {c.back}
      </Link>
      <Header detail={data} />
      <Section title={c.price.title} description={c.price.description}>
        <PriceChart ticker={shortTicker(data.ticker)} points={points} events={eventMarkers(data, points)} />
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section
          title={c.aspects.title}
          description={
            score
              ? c.aspects.description(formatDate(score.as_of_date), c.aspects.profile[score.profile] ?? score.profile)
              : undefined
          }
        >
          <AspectChart points={aspectScores(data)} />
        </Section>
        <Section title={c.flags.title}>
          <FlagList detail={data} />
        </Section>
      </div>
      <Section title={c.ratios.title}>
        <RatioTrends detail={data} />
      </Section>
      <Section title={c.reviews.title}>
        <ReviewHistory detail={data} />
      </Section>
      <Section title={c.events.title}>
        <EventTable detail={data} />
      </Section>
      {data.watchlist.relationship_status !== "candidate" && (
        <Section title={c.assessments.title}>
          <AssessmentTable detail={data} />
        </Section>
      )}
      <Section title={c.issues.title}>
        <IssueTable detail={data} />
      </Section>
    </section>
  );
}
