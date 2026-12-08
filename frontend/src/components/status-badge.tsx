import { LoaderCircle } from "lucide-react";

import { ToneBadge } from "@/components/risk-badge";
import type { BatchDetail, BatchSummary } from "@/lib/api";
import { t } from "@/lib/i18n";

/** D4.4: a batch is polled until it is decided or failed. */
export const POLL_MS = 10_000;
const FINISHED = new Set(["decided", "failed", "cancelled"]);
/** Statuses in which a batch can still be cancelled (D4.20). */
export const CANCELLABLE = new Set(["queued", "collecting_evidence", "running"]);
const WORKING = new Set(["queued", "collecting_evidence", "running", "pending"]);

export function batchFinished(status: BatchSummary["status"]): boolean {
  return FINISHED.has(status);
}

export function itemFinished(status: BatchDetail["items"][number]["status"]): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}

function toneOf(status: string) {
  if (status === "failed") return "high" as const;
  if (status === "decided" || status === "completed") return "low" as const;
  if (status === "awaiting_decision") return "medium" as const;
  return "neutral" as const;
}

export function BatchStatusBadge({ status }: { status: BatchSummary["status"] }) {
  return (
    <ToneBadge tone={toneOf(status)}>
      {WORKING.has(status) && <LoaderCircle className="animate-spin" aria-hidden />}
      {t.batchStatus[status]}
    </ToneBadge>
  );
}

export function ItemStatusBadge({ status }: { status: BatchDetail["items"][number]["status"] }) {
  return (
    <ToneBadge tone={toneOf(status)}>
      {WORKING.has(status) && <LoaderCircle className="animate-spin" aria-hidden />}
      {t.itemStatus[status]}
    </ToneBadge>
  );
}
