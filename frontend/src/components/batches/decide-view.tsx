"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { LoadState } from "@/components/load-state";
import { RiskBadge } from "@/components/risk-badge";
import { ItemStatusBadge, POLL_MS } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { useApi } from "@/hooks/use-api";
import { api, type BatchDetail, errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { shortTicker } from "@/lib/watchlist";

type Item = BatchDetail["items"][number];
type Decision = NonNullable<Item["final_decision"]>;

const OPTIONS: Record<Item["review_type"], Decision[]> = {
  candidate: ["PROCEED", "PROCEED_WITH_CONDITIONS", "DO_NOT_PROCEED"],
  partner: ["CONTINUE", "CONTINUE_WITH_CONDITIONS", "TERMINATE"],
};
type OpenDocument = "pending" | "running" | "failed";
/** A document still to be answered or analysed: the ticker cannot be decided yet. */
function isOpenDocument(status: Item["document_approval_status"]): status is OpenDocument {
  return status === "pending" || status === "running" || status === "failed";
}
const RISK_ORDER: Record<string, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 };
const d = t.decide;

/** The digest's headline per review, when the batch carries its digest payload. */
function headlines(batch: BatchDetail): Map<string, string> {
  const digest = batch.digest as { needs_decision?: { review_id: string; headline?: string | null }[]; fyi?: { review_id: string; headline?: string | null }[] } | null;
  const rows = [...(digest?.needs_decision ?? []), ...(digest?.fyi ?? [])];
  return new Map(rows.filter((r) => r.headline).map((r) => [r.review_id, r.headline as string]));
}

function Slip({ item, headline, children }: { item: Item; headline?: string; children?: React.ReactNode }) {
  const status = item.document_approval_status;
  const notice = isOpenDocument(status) ? d.documentNotice[status] : null;
  return (
    <article className="risk-rule rounded-md border bg-card px-5 py-4" data-risk={item.ai_risk_level ?? undefined}>
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="ticker text-3xl">{shortTicker(item.ticker)}</h2>
        <p className="text-sm text-muted-foreground">
          {item.company_name}, {item.review_type === "candidate" ? t.report.candidate.toLowerCase() : t.report.partner.toLowerCase()}
        </p>
      </div>
      <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <RiskBadge level={item.ai_risk_level} />
        {item.ai_recommendation && (
          <span>
            <span className="text-muted-foreground">{d.aiRecommendation}: </span>
            <strong className="font-semibold">{t.decision[item.ai_recommendation as Decision]}</strong>
          </span>
        )}
      </p>
      {headline && <p className="mt-2 max-w-[72ch] text-[15px] leading-relaxed">{headline}</p>}
      {!item.final_decision && notice && (
        <p className="mt-3 max-w-[72ch] rounded-md border border-risk-medium/60 px-3 py-2 text-sm">{notice}</p>
      )}
      <Link href={`/reports/${item.review_id}`} className="mt-2 inline-block text-sm font-medium text-primary underline underline-offset-4">
        {d.openReport}
      </Link>
      {children}
    </article>
  );
}

function Choice({ item, value, onChange }: { item: Item; value: Decision; onChange: (v: Decision) => void }) {
  const name = `decision-${item.review_id}`;
  return (
    <fieldset className="mt-4 border-t pt-4">
      <legend className="sr-only">{d.choose(shortTicker(item.ticker))}</legend>
      <div className="grid gap-2 sm:grid-cols-3">
        {OPTIONS[item.review_type].map((option) => {
          const checked = value === option;
          return (
            <label
              key={option}
              className={cn(
                "flex cursor-pointer flex-col rounded-md border px-3 py-2.5 text-sm transition-colors has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring",
                checked ? "border-primary bg-primary/[0.07] text-foreground" : "hover:bg-muted/50",
              )}
            >
              <input
                type="radio"
                name={name}
                value={option}
                checked={checked}
                onChange={() => onChange(option)}
                className="sr-only"
              />
              <span className={cn("font-medium", checked && "text-primary")}>{t.decision[option]}</span>
              {option === item.ai_recommendation && (
                <span className="text-xs text-muted-foreground">{d.recommended}</span>
              )}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/** Decision page (D4.19): one slip per ticker, the AI recommendation pre-selected, one shared note. */
export function DecideView({ batchId }: { batchId: string }) {
  const { data, error, loading, reload } = useApi(
    `decide-${batchId}`,
    () => api.GET("/reviews/{batch_id}", { params: { path: { batch_id: batchId } } }),
    (batch) => (batch.items.some((i) => i.document_approval_status === "running") ? POLL_MS / 2 : null),
  );
  const [choices, setChoices] = useState<Record<string, Decision>>({});
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string>();
  const [saved, setSaved] = useState(false);

  const groups = useMemo(() => {
    const items = [...(data?.items ?? [])].sort(
      (a, b) => (RISK_ORDER[a.ai_risk_level ?? ""] ?? 9) - (RISK_ORDER[b.ai_risk_level ?? ""] ?? 9) || a.ticker.localeCompare(b.ticker),
    );
    const undecided = items.filter((i) => i.status === "completed" && !i.final_decision && i.ai_recommendation);
    return {
      open: undecided.filter((i) => !isOpenDocument(i.document_approval_status)),
      waiting: undecided.filter((i) => isOpenDocument(i.document_approval_status)),
      decided: items.filter((i) => i.final_decision),
      blocked: items.filter((i) => i.status === "failed" || i.status === "cancelled"),
    };
  }, [data]);

  const back = (
    <Link href={`/batches/${batchId}`} className="text-sm text-muted-foreground hover:underline">
      ← {d.back}
    </Link>
  );
  if (!data) {
    return (
      <section className="space-y-4">
        {back}
        <LoadState loading={loading} error={error} onRetry={reload} />
      </section>
    );
  }

  const choiceOf = (item: Item) => choices[item.review_id] ?? (item.ai_recommendation as Decision);
  const save = async () => {
    setSaving(true);
    setSaveError(undefined);
    try {
      const note = notes.trim() || null;
      const { error: failure } = await api.POST("/reviews/{batch_id}/decide", {
        params: { path: { batch_id: batchId } },
        body: {
          decisions: groups.open.map((item) => ({
            review_id: item.review_id,
            final_decision: choiceOf(item),
            decision_notes: note,
          })),
        },
      });
      if (failure) setSaveError(errorMessage(failure));
      else setSaved(true);
      reload();
    } catch (exc) {
      setSaveError(errorMessage(exc));
    } finally {
      setSaving(false);
    }
  };

  const headline = headlines(data);
  return (
    <section className="mx-auto max-w-3xl space-y-6">
      {back}
      <header className="space-y-2">
        <h1 className="font-heading text-3xl font-semibold tracking-tight">{d.title}</h1>
        <p className="text-sm text-muted-foreground">
          {d.batch(data.batch_id.slice(0, 8))}, {formatDateTime(data.created_at)}
        </p>
        {data.status === "awaiting_decision" && groups.open.length > 0 && (
          <p className="max-w-[72ch] text-[15px] leading-relaxed">{d.intro}</p>
        )}
      </header>

      {saved && (
        <div role="status" className="rounded-md border border-risk-low/50 bg-card px-4 py-3 text-sm">
          <p className="font-medium">{d.saved}</p>
          <p className="text-muted-foreground">{d.savedHint}</p>
        </div>
      )}
      {data.status !== "awaiting_decision" && data.status !== "decided" && (
        <p className="rounded-md border bg-card px-4 py-3 text-sm">{d.notReady}</p>
      )}
      {data.status === "awaiting_decision" && groups.open.length === 0 && groups.waiting.length === 0 && !saved && (
        <p className="text-sm text-muted-foreground">{d.nothing}</p>
      )}

      {data.status === "awaiting_decision" && groups.open.length > 0 && (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          {groups.open.map((item) => (
            <Slip key={item.review_id} item={item} headline={headline.get(item.review_id)}>
              <Choice
                item={item}
                value={choiceOf(item)}
                onChange={(value) => setChoices((current) => ({ ...current, [item.review_id]: value }))}
              />
            </Slip>
          ))}
          <div className="space-y-1.5 pt-2">
            <label htmlFor="decision-notes" className="text-sm font-medium">
              {d.notes}
            </label>
            <p id="decision-notes-hint" className="text-xs text-muted-foreground">
              {d.notesHint}
            </p>
            <textarea
              id="decision-notes"
              aria-describedby="decision-notes-hint"
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              rows={3}
              maxLength={4000}
              className="w-full rounded-md border border-input bg-card px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            />
          </div>
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Button type="submit" size="lg" className="h-10 px-5 text-[15px]" disabled={saving}>
              {saving ? d.saving : d.save(groups.open.length)}
            </Button>
            {saveError && <span className="text-sm text-destructive">{saveError}</span>}
          </div>
        </form>
      )}

      {groups.waiting.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-[15px] font-semibold">{d.waiting}</h2>
          {groups.waiting.map((item) => (
            <Slip key={item.review_id} item={item} headline={headline.get(item.review_id)} />
          ))}
        </div>
      )}

      {groups.decided.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-[15px] font-semibold">{d.decided}</h2>
          {groups.decided.map((item) => (
            <Slip key={item.review_id} item={item} headline={headline.get(item.review_id)}>
              <p className="mt-3 border-t pt-3 text-sm">
                <strong className="font-semibold">{t.decision[item.final_decision as Decision]}</strong>
                <span className="text-muted-foreground">
                  {" "}
                  {item.decided_by ?? ""} {formatDateTime(item.decided_at)}
                </span>
              </p>
            </Slip>
          ))}
        </div>
      )}

      {groups.blocked.length > 0 && (
        <div className="space-y-2">
          <h2 className="text-[15px] font-semibold">{d.notDecidable}</h2>
          <p className="text-sm text-muted-foreground">{d.notDecidableHint}</p>
          <ul className="divide-y rounded-md border bg-card">
            {groups.blocked.map((item) => (
              <li key={item.review_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
                <span className="ticker text-lg">{shortTicker(item.ticker)}</span>
                <ItemStatusBadge status={item.status} />
                {item.error_message && <span className="text-muted-foreground">{item.error_message}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
