"use client";

import { useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { CompanyDetail } from "@/lib/api";
import { RATIO_METRICS, ratioTrend, type RatioKey, type RatioPoint } from "@/lib/company";
import { formatDate, formatNumber, formatPercent } from "@/lib/format";
import { t } from "@/lib/i18n";

type Frequency = "annual" | "quarterly";

function periodLabel(period: string, frequency: Frequency): string {
  const d = new Date(`${period}T00:00:00Z`);
  if (frequency === "annual") return String(d.getUTCFullYear());
  return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${String(d.getUTCFullYear()).slice(2)}`;
}

function formatValue(kind: "percent" | "ratio", v: number | null): string {
  return kind === "percent" ? formatPercent(v, 1) : formatNumber(v, 2);
}

function RatioTooltip({
  active,
  payload,
  metric,
  kind,
}: TooltipContentProps & { metric: RatioKey; kind: "percent" | "ratio" }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload as RatioPoint;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-sm">
      <div className="text-muted-foreground">{formatDate(point.period)}</div>
      <div className="font-medium">{formatValue(kind, point[metric])}</div>
    </div>
  );
}

/** Small multiples: one chart per ratio (one axis each, never two scales on one chart). */
export function RatioTrends({ detail }: { detail: CompanyDetail }) {
  const [frequency, setFrequency] = useState<Frequency>("annual");
  const data = ratioTrend(detail, frequency).map((p) => ({ ...p, label: periodLabel(p.period, frequency) }));
  return (
    <div className="space-y-3">
      <Tabs value={frequency} onValueChange={(v) => setFrequency(v as Frequency)}>
        <TabsList>
          <TabsTrigger value="annual">{t.company.ratios.annual}</TabsTrigger>
          <TabsTrigger value="quarterly">{t.company.ratios.quarterly}</TabsTrigger>
        </TabsList>
      </Tabs>
      {data.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t.company.ratios.empty}</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {RATIO_METRICS.map(({ key, kind }) => {
            const last = data[data.length - 1][key];
            return (
              <div key={key} className="rounded-lg border p-3">
                <div className="flex items-baseline justify-between">
                  <span className="text-sm">{t.ratio[key]}</span>
                  <span className="text-sm font-medium tabular-nums">{formatValue(kind, last)}</span>
                </div>
                <div className="h-28 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
                        tickLine={false}
                        axisLine={{ stroke: "var(--border)" }}
                      />
                      <YAxis
                        width={44}
                        tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
                        tickLine={false}
                        axisLine={false}
                        tickCount={3}
                        tickFormatter={(v: number) => (kind === "percent" ? formatPercent(v, 0) : formatNumber(v, 1))}
                      />
                      <Tooltip
                        content={(props) => <RatioTooltip {...props} metric={key} kind={kind} />}
                        cursor={{ stroke: "var(--muted-foreground)", strokeWidth: 1 }}
                      />
                      <Line
                        type="linear"
                        dataKey={key}
                        stroke="var(--series-1)"
                        strokeWidth={2}
                        dot={{ r: 4, strokeWidth: 2, stroke: "var(--background)", fill: "var(--series-1)" }}
                        activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--background)" }}
                        connectNulls
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
