/** Data shaping for the ticker page charts (D4.5). Pure functions, no UI. */
import type { CompanyDetail } from "./api";
import { toNumber } from "./format";

export type PricePoint = { date: string; ticker: number | null; benchmark: number | null };
export type EventMarker = { date: string; id: number; eventType: string; severity: string };

const DAY_MS = 86_400_000;

/** One year of daily closes (adjusted when available), both series rebased to 100 at the first day. */
export function rebasedPrices(detail: CompanyDetail): PricePoint[] {
  const history = detail.price_history;
  if (history.length === 0) return [];
  const last = new Date(`${history[history.length - 1].trade_date}T00:00:00Z`).getTime();
  const window = history.filter((p) => new Date(`${p.trade_date}T00:00:00Z`).getTime() > last - 365 * DAY_MS);
  const price = (p: (typeof history)[number]) => toNumber(p.adj_close) ?? toNumber(p.close);
  const bench = (p: (typeof history)[number]) => toNumber(p.benchmark_adj_close) ?? toNumber(p.benchmark_close);
  const base = window.find((p) => price(p) !== null);
  const benchBase = window.find((p) => bench(p) !== null);
  const p0 = base ? price(base) : null;
  const b0 = benchBase ? bench(benchBase) : null;
  return window.map((p) => {
    const v = price(p);
    const b = bench(p);
    return {
      date: p.trade_date,
      ticker: v !== null && p0 ? (v / p0) * 100 : null,
      benchmark: b !== null && b0 ? (b / b0) * 100 : null,
    };
  });
}

/** Change events inside the chart window, placed on the last trading day at or before detection. */
export function eventMarkers(detail: CompanyDetail, points: PricePoint[]): EventMarker[] {
  if (points.length === 0) return [];
  const first = points[0].date;
  return detail.events.flatMap((e) => {
    const day = e.detected_at.slice(0, 10);
    if (day < first) return [];
    let date = points[0].date;
    for (const p of points) {
      if (p.date <= day) date = p.date;
      else break;
    }
    return [{ date, id: e.id, eventType: e.event_type, severity: e.severity }];
  });
}

export const RATIO_METRICS = [
  { key: "operating_margin", kind: "percent" },
  { key: "roe", kind: "percent" },
  { key: "revenue_growth", kind: "percent" },
  { key: "fcf_margin", kind: "percent" },
  { key: "debt_to_equity", kind: "ratio" },
  { key: "current_ratio", kind: "ratio" },
] as const;

export type RatioKey = (typeof RATIO_METRICS)[number]["key"];
export type RatioPoint = { period: string } & Record<RatioKey, number | null>;

/** Ratio trend per frequency, oldest period first. */
export function ratioTrend(detail: CompanyDetail, frequency: "annual" | "quarterly"): RatioPoint[] {
  return [...detail.ratios[frequency]].reverse().map((r) => {
    const point = { period: r.period_end } as RatioPoint;
    for (const m of RATIO_METRICS) point[m.key] = toNumber(r[m.key]);
    return point;
  });
}

export const ASPECTS = [
  { key: "price_score", aspect: "price" },
  { key: "risk_score", aspect: "risk" },
  { key: "profitability_score", aspect: "profitability" },
  { key: "leverage_score", aspect: "leverage" },
  { key: "cash_flow_score", aspect: "cash_flow" },
] as const;

export type AspectPoint = { aspect: (typeof ASPECTS)[number]["aspect"]; score: number | null; weight: number | null };

export function aspectScores(detail: CompanyDetail): AspectPoint[] {
  const score = detail.latest_score;
  if (!score) return [];
  const weights = (score.inputs?.weights_used ?? {}) as Record<string, number>;
  return ASPECTS.map(({ key, aspect }) => ({
    aspect,
    score: toNumber(score[key]),
    weight: toNumber(weights[aspect]),
  }));
}
