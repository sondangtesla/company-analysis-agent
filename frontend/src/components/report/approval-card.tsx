"use client";

import { useState } from "react";

import { RiskBadge } from "@/components/risk-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, errorMessage, type ReviewItemReport } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { t } from "@/lib/i18n";

const a = t.approval;

/** The allowance renews on the first day of the next month in Jakarta (UTC+7). */
function renewalMonth(): string {
  const now = new Date(Date.now() + 7 * 3_600_000);
  const next = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1));
  return next.toLocaleDateString("id-ID", { month: "long", timeZone: "UTC" });
}

/** A report the page selection cannot handle: the analyst decides whether it is sent to Gemini whole. */
export function ApprovalCard({ item, onAnswered }: { item: ReviewItemReport; onAnswered: () => void }) {
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string>();
  const approval = item.document_approval;
  if (!approval) return null;

  const open = approval.status === "pending" || approval.status === "failed";
  const answer = async (approve: boolean) => {
    setSaving(true);
    setProblem(undefined);
    try {
      const { data, error } = await api.POST("/reviews/items/{review_id}/document-approval", {
        params: { path: { review_id: item.review_id } },
        body: { approve },
      });
      if (error) setProblem(errorMessage(error));
      else setProblem((data as { warning?: string | null }).warning ?? undefined);
      onAnswered();
    } catch (exc) {
      setProblem(errorMessage(exc));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className={open ? "border-risk-medium/60" : undefined}>
      <CardHeader>
        <CardTitle>{a.title[approval.status]}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="break-all font-medium">
          {approval.file_name}
          <span className="font-normal text-muted-foreground">
            {" · "}
            {a.size(approval.page_count, formatNumber(approval.size_bytes / 1_000_000, 1))}
          </span>
        </p>

        {open && (
          <>
            <p className="max-w-[72ch]">{a.explain(a.reason[approval.reason])}</p>
            <p className="text-muted-foreground">
              {a.estimate(formatNumber(approval.estimated_tokens, 0))} · {a.quota(approval.quota_left)}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" disabled={saving || !approval.can_approve} onClick={() => void answer(true)}>
                {approval.status === "failed" ? a.retry : a.approve}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={saving || !approval.can_decline}
                onClick={() => void answer(false)}
              >
                {a.decline}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              {!approval.can_decline ? a.notYet : !approval.can_approve ? a.quotaUsed(renewalMonth()) : a.declineIsFinal}
            </p>
          </>
        )}

        {approval.status === "running" && <p role="status">{a.running}</p>}
        {approval.status === "declined" && <p className="text-muted-foreground">{a.declined}</p>}
        {approval.status === "closed" && <p className="text-muted-foreground">{a.closed}</p>}
        {approval.status === "done" && (
          <>
            <p>{a.done}</p>
            <p className="flex flex-wrap items-center gap-2 text-muted-foreground">
              {a.before}
              <RiskBadge level={approval.previous_risk_level} />
              {approval.previous_recommendation &&
                t.decision[approval.previous_recommendation as keyof typeof t.decision]}
            </p>
          </>
        )}

        {problem && (
          <p role="alert" className="text-destructive">
            {problem}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
