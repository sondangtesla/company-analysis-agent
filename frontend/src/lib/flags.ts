/**
 * Risk flags in the UI language (D4.26). The pipeline stores each flag with an English message
 * (backend/pipeline/gold_ratios.py, gold_market.py); the numbers are read from that message with the
 * pattern below and put into the dictionary sentence. Unknown codes or messages fall back to the stored text.
 */
import { t } from "@/lib/i18n";

const NUMBER = String.raw`(-?[\d,]*\.?\d+%?)`;

const PATTERNS: Record<string, RegExp> = {
  PRICE_SHOCK: new RegExp(`return ${NUMBER} is at or below ${NUMBER}`),
  DEEP_DRAWDOWN: new RegExp(`drawdown ${NUMBER} is at or below ${NUMBER}`),
  VOLATILITY_SPIKE: new RegExp(String.raw`volatility ${NUMBER} exceeds ${NUMBER}x its one-year median \(${NUMBER}\)`),
  LOW_LIQUIDITY: new RegExp(`Current ratio ${NUMBER} is below ${NUMBER}`),
  HIGH_LEVERAGE: new RegExp(`Debt-to-equity ${NUMBER} exceeds ${NUMBER}`),
  OPERATING_LOSS: new RegExp(`Operating margin ${NUMBER} is negative`),
  THIN_OPERATING_MARGIN: new RegExp(`Operating margin ${NUMBER} is below ${NUMBER}`),
  NEGATIVE_FCF: new RegExp(String.raw`negative \(${NUMBER}\)`),
  DISTRESS_ZONE: new RegExp(`score ${NUMBER} is below ${NUMBER}`),
  TRADING_SUSPENDED: /last (\d+) days \(last trade: (\d{4}-\d{2}-\d{2})\)/,
  NEGATIVE_EQUITY: /./,
  LOSS_TWO_YEARS: /./,
  PROFIT_WITHOUT_CASH: /./,
};

/** "-45.9%" -> "-45,9%", "-83,501,396,000" -> "-83.501.396.000" (id-ID separators). */
function localNumber(raw: string): string {
  if (t.locale !== "id-ID") return raw;
  return raw.replace(/[.,]/g, (c) => (c === "," ? "." : ","));
}

export function flagLabel(code: string): string {
  return t.flag[code]?.label ?? code.toLowerCase().replaceAll("_", " ");
}

export function flagMessage(flag: { code: string; message?: string | null }): string {
  const entry = t.flag[flag.code];
  const pattern = PATTERNS[flag.code];
  const source = flag.message ?? "";
  const match = pattern ? source.match(pattern) : null;
  if (!entry || !match) return source;
  return entry.message(match.slice(1).map(localNumber));
}
