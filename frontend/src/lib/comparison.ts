import type { ComparisonDetail } from "./api";

type Fact = ComparisonDetail["facts"]["facts"][number];

export type FactRow = { key: string; label: string; critical: boolean; cells: Record<string, Fact> };

/** Reading order of the table; a key belongs to the part before its first dot. */
const ORDER = [
  "total_score",
  "band",
  "score_reliable",
  "price",
  "risk",
  "profitability",
  "leverage",
  "cash_flow",
  "risk_level",
  "recommendation",
  "conditions",
  "flag",
  "auditor_opinion",
  "going_concern",
  "figure_mismatch",
  "checklist",
  "news_tone",
  "gap",
];

/** One row per fact key with a cell per company; a row is critical when any of its cells is. */
export function factRows(facts: Fact[]): FactRow[] {
  const rows = new Map<string, FactRow>();
  for (const fact of facts) {
    const row = rows.get(fact.key) ?? { key: fact.key, label: fact.label, critical: false, cells: {} };
    row.cells[fact.ticker] = fact;
    row.critical ||= fact.critical;
    rows.set(fact.key, row);
  }
  const rank = (key: string) => ORDER.indexOf(key.split(".")[0]);
  return [...rows.values()].sort((a, b) => rank(a.key) - rank(b.key));
}
