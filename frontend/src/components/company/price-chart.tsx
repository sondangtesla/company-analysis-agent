"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import type { EventMarker, PricePoint } from "@/lib/company";
import { formatDate, formatNumber } from "@/lib/format";
import { t } from "@/lib/i18n";

const p = t.company.price;
const SEVERITY_COLOR: Record<string, string> = {
  HIGH: "var(--risk-high)",
  MEDIUM: "var(--risk-medium)",
  LOW: "var(--risk-low)",
};

function monthTick(date: string): string {
  return new Intl.DateTimeFormat(t.locale, { month: "short", year: "2-digit", timeZone: "UTC" }).format(
    new Date(`${date}T00:00:00Z`),
  );
}

/** Direct label at the end of a line: the series name and its last value, in text ink (never the series colour). */
function EndLabel({
  name,
  points,
  field,
  dy,
}: {
  name: string;
  points: PricePoint[];
  field: "ticker" | "benchmark";
  dy: number;
}) {
  // eslint-disable-next-line react/display-name
  return (props: { x?: number | string; y?: number | string; index?: number }) => {
    if (props.index !== points.length - 1) return null;
    const value = points[points.length - 1][field];
    if (value === null || props.x === undefined || props.y === undefined) return null;
    return (
      <text x={Number(props.x) + 6} y={Number(props.y)} dy={dy} fontSize={11} className="fill-foreground">
        {name} {formatNumber(value, 0)}
      </text>
    );
  };
}

function PriceTooltip({ active, payload, label, events }: TooltipContentProps & { events: EventMarker[] }) {
  if (!active || !payload?.length) return null;
  const day = String(label);
  const point = payload[0].payload as PricePoint;
  const todays = events.filter((e) => e.date === day);
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-sm">
      <div className="mb-1 font-medium">{formatDate(day)}</div>
      <div className="flex items-center gap-2">
        <span className="inline-block h-0.5 w-3 bg-[var(--series-1)]" />
        {p.ticker}: {formatNumber(point.ticker, 1)}
      </div>
      <div className="flex items-center gap-2">
        <span className="inline-block h-0.5 w-3 bg-[var(--series-benchmark)]" />
        {p.benchmark}: {formatNumber(point.benchmark, 1)}
      </div>
      {todays.map((e) => (
        <div key={e.id} className="mt-1">
          {p.event}: {t.eventType[e.eventType] ?? e.eventType} ({t.risk[e.severity as keyof typeof t.risk] ?? e.severity})
        </div>
      ))}
    </div>
  );
}

export function PriceChart({ ticker, points, events }: { ticker: string; points: PricePoint[]; events: EventMarker[] }) {
  if (points.length === 0) return <p className="text-sm text-muted-foreground">{p.empty}</p>;
  // one tick per month: the first trading day of each month
  // end labels: the higher line's label goes up, the other down, so close values do not collide
  const last = points[points.length - 1];
  const tickerAbove = (last.ticker ?? 0) >= (last.benchmark ?? 0);
  const ticks = points.filter((pt, i) => i === 0 || pt.date.slice(0, 7) !== points[i - 1].date.slice(0, 7)).map((pt) => pt.date);
  return (
    <div className="space-y-2">
      <div className="flex gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4 bg-[var(--series-1)]" /> {ticker}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4 bg-[var(--series-benchmark)]" /> {p.benchmark}
        </span>
      </div>
      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 8, right: 72, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="date"
              ticks={ticks}
              tickFormatter={monthTick}
              tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
              tickLine={false}
              axisLine={{ stroke: "var(--border)" }}
              interval="preserveStartEnd"
            />
            <YAxis
              width={40}
              tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
              tickLine={false}
              axisLine={false}
              domain={["auto", "auto"]}
              tickFormatter={(v: number) => formatNumber(v, 0)}
            />
            <ReferenceLine y={100} stroke="var(--border)" />
            {events.map((e) => (
              <ReferenceLine
                key={e.id}
                x={e.date}
                stroke={SEVERITY_COLOR[e.severity] ?? "var(--muted-foreground)"}
                strokeWidth={1}
              />
            ))}
            <Tooltip
              content={(props) => <PriceTooltip {...props} events={events} />}
              cursor={{ stroke: "var(--muted-foreground)", strokeWidth: 1 }}
            />
            <Line
              type="monotone"
              dataKey="benchmark"
              stroke="var(--series-benchmark)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--background)" }}
              connectNulls
              isAnimationActive={false}
              label={EndLabel({ name: p.benchmark, points, field: "benchmark", dy: tickerAbove ? 12 : -4 })}
            />
            <Line
              type="monotone"
              dataKey="ticker"
              stroke="var(--series-1)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--background)" }}
              connectNulls
              isAnimationActive={false}
              label={EndLabel({ name: ticker, points, field: "ticker", dy: tickerAbove ? -4 : 12 })}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
