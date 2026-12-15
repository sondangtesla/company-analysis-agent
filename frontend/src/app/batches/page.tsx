"use client";

import Link from "next/link";

import { LoadState } from "@/components/load-state";
import { BatchStatusBadge, batchFinished, POLL_MS } from "@/components/status-badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";

const b = t.batches;

/** Page 3: Review batches (SPEC §6). Polled while any batch is unfinished (D4.4). */
export default function BatchesPage() {
  const { data, error, loading, reload } = useApi(
    "batches",
    () => api.GET("/reviews", { params: { query: { limit: 100 } } }),
    (rows) => (rows.some((r) => !batchFinished(r.status)) ? POLL_MS : null),
  );
  return (
    <section className="space-y-4">
      <div>
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{t.nav.batches}</h1>
        <p className="text-sm text-muted-foreground">{b.intro}</p>
      </div>
      <LoadState loading={loading} error={data ? undefined : error} onRetry={reload} />
      {data && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{b.columns.created}</TableHead>
              <TableHead>{b.columns.status}</TableHead>
              <TableHead>{b.columns.tickers}</TableHead>
              <TableHead className="text-right">{b.columns.progress}</TableHead>
              <TableHead>{b.columns.emailSent}</TableHead>
              <TableHead>{b.columns.decidedAt}</TableHead>
              <TableHead>{b.columns.open}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} className="py-6 text-center text-muted-foreground">
                  {b.none}
                </TableCell>
              </TableRow>
            )}
            {data.map((batch) => (
              <TableRow key={batch.batch_id}>
                <TableCell>{formatDateTime(batch.created_at)}</TableCell>
                <TableCell>
                  <BatchStatusBadge status={batch.status} />
                </TableCell>
                <TableCell className="whitespace-normal">{batch.tickers.map(shortTicker).join(", ")}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {batch.completed} / {batch.failed} / {batch.decided} ({batch.ticker_count})
                </TableCell>
                <TableCell>{formatDateTime(batch.email_sent_at)}</TableCell>
                <TableCell>{formatDateTime(batch.decided_at)}</TableCell>
                <TableCell>
                  <Link href={`/batches/${batch.batch_id}`} className="underline underline-offset-4">
                    {b.openBatch}
                  </Link>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  );
}
