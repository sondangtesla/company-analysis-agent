"use client";

import Link from "next/link";
import { useState } from "react";

import { LoadState } from "@/components/load-state";
import { RiskBadge } from "@/components/risk-badge";
import { BatchStatusBadge, batchFinished, CANCELLABLE, ItemStatusBadge, POLL_MS } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { api, errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const d = t.batches.detail;
const c = t.batches.item;

function decisionLabel(value?: string | null): string {
  if (!value) return t.common.notAvailable;
  return t.decision[value as keyof typeof t.decision] ?? value;
}

/** Page 3: one batch with its items, polled every 10 s until decided or failed (D4.4). */
export function BatchView({ batchId }: { batchId: string }) {
  const { data, error, loading, reload } = useApi(
    `batch-${batchId}`,
    () => api.GET("/reviews/{batch_id}", { params: { path: { batch_id: batchId } } }),
    (batch) => (batchFinished(batch.status) ? null : POLL_MS),
  );
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string>();
  const [confirming, setConfirming] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string>();

  const cancel = async () => {
    setCancelling(true);
    setCancelError(undefined);
    try {
      const { error: failure } = await api.POST("/reviews/{batch_id}/cancel", {
        params: { path: { batch_id: batchId } },
      });
      if (failure) setCancelError(errorMessage(failure));
      else setConfirming(false);
      reload();
    } catch (exc) {
      setCancelError(errorMessage(exc));
    } finally {
      setCancelling(false);
    }
  };

  const redispatch = async () => {
    setSending(true);
    setSendError(undefined);
    try {
      const { error: failure } = await api.POST("/reviews/{batch_id}/dispatch", {
        params: { path: { batch_id: batchId } },
      });
      if (failure) setSendError(errorMessage(failure));
      reload();
    } catch (exc) {
      setSendError(errorMessage(exc));
    } finally {
      setSending(false);
    }
  };

  const back = (
    <Link href="/batches" className="text-sm text-muted-foreground hover:underline">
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

  const finished = batchFinished(data.status);
  return (
    <section className="space-y-6">
      {back}
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{d.title(data.batch_id.slice(0, 8))}</h1>
        <BatchStatusBadge status={data.status} />
        {!finished && <span className="text-xs text-muted-foreground">{t.batches.polling}</span>}
        {CANCELLABLE.has(data.status) && !confirming && (
          <Button variant="outline" size="sm" className="ml-auto" onClick={() => setConfirming(true)}>
            {d.cancel}
          </Button>
        )}
      </div>

      {CANCELLABLE.has(data.status) && confirming && (
        <div role="alertdialog" aria-labelledby="cancel-question" className="space-y-3 rounded-md border border-destructive/40 bg-card px-4 py-3 text-sm">
          <p id="cancel-question">{d.cancelQuestion}</p>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="destructive" size="sm" onClick={cancel} disabled={cancelling} autoFocus>
              {cancelling ? d.cancelling : d.cancelConfirm}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setConfirming(false)} disabled={cancelling}>
              {d.cancelKeep}
            </Button>
            {cancelError && <span className="text-destructive">{cancelError}</span>}
          </div>
        </div>
      )}

      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr_auto_1fr]">
        <dt className="text-muted-foreground">{d.created}</dt>
        <dd>{formatDateTime(data.created_at)}</dd>
        <dt className="text-muted-foreground">{d.processingStarted}</dt>
        <dd>{formatDateTime(data.processing_started_at)}</dd>
        <dt className="text-muted-foreground">{d.emailSent}</dt>
        <dd>
          {!data.email_sent_at && data.email_kind === "document_alert"
            ? d.emailHeld
            : formatDateTime(data.email_sent_at)}
        </dd>
        <dt className="text-muted-foreground">{d.decidedAt}</dt>
        <dd>{formatDateTime(data.decided_at)}</dd>
        <dt className="text-muted-foreground">{d.recipient}</dt>
        <dd>{data.digest_recipient ?? t.common.notAvailable}</dd>
        <dt className="text-muted-foreground">{d.execution}</dt>
        <dd className="font-mono">{data.n8n_execution_id ?? t.common.notAvailable}</dd>
      </dl>

      {data.status === "cancelled" && <p className="text-sm text-muted-foreground">{d.cancelledNote}</p>}
      {data.error_message && data.status !== "cancelled" && (
        <p className="rounded-md border border-destructive/40 px-3 py-2 text-sm">
          <span className="font-medium">{d.error}:</span> {data.error_message}
        </p>
      )}
      {data.status === "queued" && data.error_message && (
        <div className="flex items-center gap-3 text-sm">
          <span>{d.redispatchHint}</span>
          <Button size="sm" onClick={redispatch} disabled={sending}>
            {sending ? d.redispatching : d.redispatch}
          </Button>
          {sendError && <span className="text-destructive">{sendError}</span>}
        </div>
      )}
      {data.status === "awaiting_decision" && (
        <div className="flex flex-wrap items-center gap-3 rounded-md border bg-card px-4 py-3 text-sm">
          <span>{d.awaitingHint}</span>
          <Link
            href={`/batches/${batchId}/decide`}
            className="inline-flex h-8 items-center rounded-md bg-primary px-3 font-medium text-primary-foreground hover:bg-primary/85"
          >
            {d.decide}
          </Link>
        </div>
      )}

      <div className="space-y-2">
        <h2 className="text-sm font-semibold">{d.items}</h2>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{c.ticker}</TableHead>
              <TableHead>{c.company}</TableHead>
              <TableHead>{c.modules}</TableHead>
              <TableHead>{c.trigger}</TableHead>
              <TableHead>{c.status}</TableHead>
              <TableHead>{c.aiRisk}</TableHead>
              <TableHead>{c.recommendation}</TableHead>
              <TableHead>{c.decision}</TableHead>
              <TableHead>{c.decidedBy}</TableHead>
              <TableHead>{c.report}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.items.map((item) => (
              <TableRow key={item.review_id}>
                <TableCell className="risk-rule" data-risk={item.ai_risk_level ?? undefined}>
                  <Link href={`/companies/${item.ticker}`} className="ticker text-xl underline-offset-4 hover:underline">
                    {shortTicker(item.ticker)}
                  </Link>
                </TableCell>
                <TableCell className="max-w-48 truncate" title={item.company_name}>
                  {item.company_name}
                </TableCell>
                <TableCell>
                  <div className="flex gap-1">
                    {item.modules.map((m) => (
                      <Badge key={m} variant="secondary">
                        {m}
                      </Badge>
                    ))}
                  </div>
                </TableCell>
                <TableCell>{t.triggerReason[item.trigger_reason] ?? item.trigger_reason}</TableCell>
                <TableCell>
                  <ItemStatusBadge status={item.status} />
                  {item.error_message && item.status !== "cancelled" && (
                    <div className="mt-1 max-w-56 text-[11px] whitespace-normal text-destructive">
                      {item.error_message}
                    </div>
                  )}
                </TableCell>
                <TableCell>
                  <RiskBadge level={item.ai_risk_level} />
                </TableCell>
                <TableCell>{decisionLabel(item.ai_recommendation)}</TableCell>
                <TableCell>{decisionLabel(item.final_decision)}</TableCell>
                <TableCell className="max-w-40 truncate" title={item.decided_by ?? undefined}>
                  {item.decided_by ?? t.common.notAvailable}
                </TableCell>
                <TableCell>
                  <Link href={`/reports/${item.review_id}`} className="underline underline-offset-4">
                    {t.company.reviews.open}
                  </Link>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}
