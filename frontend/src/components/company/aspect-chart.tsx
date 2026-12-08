"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import type { AspectPoint } from "@/lib/company";
import { formatNumber } from "@/lib/format";
import { t } from "@/lib/i18n";

function AspectTooltip({ active, payload }: TooltipContentProps) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload as AspectPoint;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-sm">
      <div className="font-medium">{t.aspect[point.aspect]}</div>
      <div>{formatNumber(point.score, 1)} / 100</div>
      {point.weight !== null && (
        <div className="text-muted-foreground">
          {t.company.aspects.weight} {formatNumber(point.weight, 0)}%
        </div>
      )}
    </div>
  );
}

/** Aspect scores 0–100 as horizontal bars (one series, one hue; value at the bar tip). */
export function AspectChart({ points }: { points: AspectPoint[] }) {
  if (points.length === 0) return <p className="text-sm text-muted-foreground">{t.company.aspects.empty}</p>;
  const data = points.map((p) => ({ ...p, label: t.aspect[p.aspect] }));
  return (
    <div className="h-56 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 40, bottom: 0, left: 0 }}>
          <CartesianGrid horizontal={false} stroke="var(--border)" />
          <XAxis
            type="number"
            domain={[0, 100]}
            ticks={[0, 25, 50, 75, 100]}
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            tickLine={false}
            axisLine={{ stroke: "var(--border)" }}
          />
          <YAxis
            type="category"
            dataKey="label"
            width={140}
            tick={{ fontSize: 12, fill: "var(--foreground)" }}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip content={(props) => <AspectTooltip {...props} />} cursor={{ fill: "var(--muted)" }} />
          <Bar dataKey="score" fill="var(--series-1)" barSize={20} radius={[0, 4, 4, 0]} isAnimationActive={false}>
            <LabelList
              dataKey="score"
              position="right"
              formatter={(v: unknown) => formatNumber(v as number | null, 0)}
              className="fill-foreground text-xs"
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
