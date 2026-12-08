/** Watchlist filters, sort order and default modules (D4.2, D4.3, D4.10). Pure functions, no UI. */
import type { ModuleCode, WatchlistRow } from "./api";
import { toNumber } from "./format";

export const MODULES: ModuleCode[] = ["L1", "L2", "L3"];

export type WatchlistFilters = {
  status: "" | "candidate" | "active_partner";
  suggestion: "" | "with" | "without";
  altmanZone: "" | "safe" | "grey" | "distress";
  betaMin: string;
  betaMax: string;
  /** Percent, as typed by the analyst (e.g. -20 for -20 %). */
  drawdownMin: string;
  drawdownMax: string;
};

export const EMPTY_FILTERS: WatchlistFilters = {
  status: "",
  suggestion: "",
  altmanZone: "",
  betaMin: "",
  betaMax: "",
  drawdownMin: "",
  drawdownMax: "",
};

function hasSuggestion(row: WatchlistRow): boolean {
  return (row.suggested_modules?.length ?? 0) > 0;
}

/** A range filter with a bound set excludes rows that have no value. */
function inRange(value: number | null, min: string, max: string, scale = 1): boolean {
  const lo = toNumber(min);
  const hi = toNumber(max);
  if (lo === null && hi === null) return true;
  if (value === null) return false;
  if (lo !== null && value < lo / scale) return false;
  if (hi !== null && value > hi / scale) return false;
  return true;
}

export function applyFilters(rows: WatchlistRow[], f: WatchlistFilters): WatchlistRow[] {
  return rows.filter(
    (row) =>
      (!f.status || row.relationship_status === f.status) &&
      (!f.suggestion || (f.suggestion === "with") === hasSuggestion(row)) &&
      (!f.altmanZone || row.altman_zone === f.altmanZone) &&
      inRange(toNumber(row.beta_1y), f.betaMin, f.betaMax) &&
      inRange(toNumber(row.relative_drawdown_90d), f.drawdownMin, f.drawdownMax, 100),
  );
}

function suggestionRank(row: WatchlistRow): number {
  if (row.suggested_modules?.includes("L3")) return 0;
  return hasSuggestion(row) ? 1 : 2;
}

/** Suggestions with L3 first, then other suggestions, then the rest; lowest score first within each group. */
export function sortRows(rows: WatchlistRow[]): WatchlistRow[] {
  return [...rows].sort((a, b) => {
    const rank = suggestionRank(a) - suggestionRank(b);
    if (rank !== 0) return rank;
    const sa = toNumber(a.total_score) ?? Number.POSITIVE_INFINITY;
    const sb = toNumber(b.total_score) ?? Number.POSITIVE_INFINITY;
    return sa - sb || a.ticker.localeCompare(b.ticker);
  });
}

/** D4.3: the suggested modules, or L1 when there is no suggestion. */
export function defaultModules(row: WatchlistRow): ModuleCode[] {
  return row.suggested_modules?.length ? [...row.suggested_modules] : ["L1"];
}

/** "TLKM.JK" → "TLKM" for display; links keep the full symbol. */
export function shortTicker(ticker: string): string {
  return ticker.replace(/\.[A-Z]+$/, "");
}
