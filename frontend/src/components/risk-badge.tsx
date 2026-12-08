import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { flagLabel } from "@/lib/flags";

type Tone = "high" | "medium" | "low" | "neutral";

const DOT_CLASS: Record<Tone, string> = {
  high: "bg-risk-high",
  medium: "bg-risk-medium",
  low: "bg-risk-low",
  neutral: "bg-muted-foreground/50",
};

/**
 * Colours per D4.7, drawn as a small square in front of a text label (D4.18): the label carries the
 * meaning, the colour only repeats it, so the text stays in ink.
 */
export function ToneBadge({ tone, children, className }: { tone: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3", className)}>
      <span aria-hidden className={cn("size-2 shrink-0 rounded-[2px]", DOT_CLASS[tone])} />
      {children}
    </span>
  );
}

const RISK_TONE: Record<string, Tone> = { HIGH: "high", MEDIUM: "medium", LOW: "low" };
const BAND_TONE: Record<string, Tone> = { weak: "high", needs_attention: "medium", healthy: "low" };

export function RiskBadge({ level }: { level?: string | null }) {
  if (!level) return <span className="text-muted-foreground">{t.common.notAvailable}</span>;
  return <ToneBadge tone={RISK_TONE[level] ?? "neutral"}>{t.risk[level as keyof typeof t.risk] ?? level}</ToneBadge>;
}

export function BandBadge({ band }: { band?: string | null }) {
  if (!band) return null;
  return <ToneBadge tone={BAND_TONE[band] ?? "neutral"}>{t.band[band as keyof typeof t.band] ?? band}</ToneBadge>;
}

export function FlagBadge({ code, severity }: { code: string; severity?: string | null }) {
  return (
    <ToneBadge tone={RISK_TONE[severity ?? ""] ?? "neutral"} className="text-[11px] font-normal text-muted-foreground">
      {flagLabel(code)}
    </ToneBadge>
  );
}
