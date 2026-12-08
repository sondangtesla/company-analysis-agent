/**
 * Number and date formatting with the UI locale (D4.8). FastAPI sends SQL numeric columns as strings
 * (D4.9), so every formatter accepts string | number | null and returns the "not available" mark for empty values.
 */
import { t } from "./i18n";

type Numeric = string | number | null | undefined;

const TIME_ZONE = "Asia/Jakarta";

export function toNumber(value: Numeric): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

export function formatNumber(value: Numeric, fractionDigits = 2): string {
  const n = toNumber(value);
  if (n === null) return t.common.notAvailable;
  return new Intl.NumberFormat(t.locale, {
    minimumFractionDigits: 0,
    maximumFractionDigits: fractionDigits,
  }).format(n);
}

/** Ratio to percent: 0.125 → "12,5%". */
export function formatPercent(value: Numeric, fractionDigits = 1): string {
  const n = toNumber(value);
  if (n === null) return t.common.notAvailable;
  return new Intl.NumberFormat(t.locale, {
    style: "percent",
    minimumFractionDigits: 0,
    maximumFractionDigits: fractionDigits,
  }).format(n);
}

/** Full Rupiah amount; `compact` gives e.g. "Rp 250 M" (miliar). */
export function formatRupiah(value: Numeric, compact = false): string {
  const n = toNumber(value);
  if (n === null) return t.common.notAvailable;
  return new Intl.NumberFormat(t.locale, {
    style: "currency",
    currency: "IDR",
    notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 0,
  }).format(n);
}

/** Date only ("2026-12-04" or a timestamp) → "4 Des 2026". */
export function formatDate(value: string | null | undefined): string {
  if (!value) return t.common.notAvailable;
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00Z`) : new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(t.locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: /^\d{4}-\d{2}-\d{2}$/.test(value) ? "UTC" : TIME_ZONE,
  }).format(date);
}

/** Timestamp → "7 Des 2026 16.36" in WIB. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return t.common.notAvailable;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(t.locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TIME_ZONE,
  }).format(date);
}
