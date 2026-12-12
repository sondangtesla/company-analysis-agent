"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { RiskBadge } from "@/components/risk-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useApi } from "@/hooks/use-api";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const c = t.compare;

const MIN_COMPANIES = 2;
const MAX_COMPANIES = 4;
const NEED_MIN = 10;
const NEED_MAX = 300;

/** Two to four reviewed companies and the one sentence the analyst needs them for. */
export function CompareForm() {
  const router = useRouter();
  const { data, error, loading, reload } = useApi("comparison-candidates", () => api.GET("/comparisons/candidates"));
  const [chosen, setChosen] = useState<string[]>([]);
  const [need, setNeed] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string>();

  const length = need.trim().length;
  const ready = chosen.length >= MIN_COMPANIES && length >= NEED_MIN && length <= NEED_MAX;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!ready || saving) return;
    setSaving(true);
    setProblem(undefined);
    try {
      const { data: created, error: failure } = await api.POST("/comparisons", {
        body: { tickers: chosen, business_need: need.trim() },
      });
      if (failure || !created) setProblem(errorMessage(failure ?? "No data"));
      else router.push(`/compare?id=${created.comparison_id}`);
    } catch (exc) {
      setProblem(errorMessage(exc));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-4 rounded-lg border p-4">
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">{c.companies}</legend>
        <LoadState loading={loading} error={data ? undefined : error} onRetry={reload} />
        {data?.length === 0 && <p className="text-sm text-muted-foreground">{c.noCandidates}</p>}
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {data?.map((candidate) => {
            const id = `compare-${candidate.ticker}`;
            const checked = chosen.includes(candidate.ticker);
            return (
              <li key={candidate.ticker} className="flex items-start gap-2 rounded-md border bg-card p-3 text-sm">
                <Checkbox
                  id={id}
                  checked={checked}
                  disabled={saving || (!checked && chosen.length >= MAX_COMPANIES)}
                  onCheckedChange={(next) =>
                    setChosen((current) =>
                      next ? [...current, candidate.ticker] : current.filter((x) => x !== candidate.ticker),
                    )
                  }
                />
                <div className="min-w-0 space-y-1">
                  <Label htmlFor={id} className="block">
                    {shortTicker(candidate.ticker)}
                    <span className="block truncate font-normal text-muted-foreground">{candidate.company_name}</span>
                  </Label>
                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    <span>{c.reviewed(formatDate(candidate.reviewed_at))}</span>
                    <span>{candidate.modules.join(", ")}</span>
                    <RiskBadge level={candidate.risk_level} />
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
      </fieldset>

      <div className="space-y-1.5">
        <Label htmlFor="business-need">{c.need}</Label>
        <Input
          id="business-need"
          value={need}
          maxLength={NEED_MAX}
          disabled={saving}
          onChange={(event) => setNeed(event.target.value)}
          aria-describedby="business-need-hint"
        />
        <p id="business-need-hint" className="text-xs text-muted-foreground">
          {c.needHint}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!ready || saving}>
          {saving ? c.submitting : c.submit(chosen.length)}
        </Button>
        <span className="text-xs text-muted-foreground">{c.cost}</span>
      </div>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
    </form>
  );
}
