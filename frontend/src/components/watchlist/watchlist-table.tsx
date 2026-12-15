"use client";

import Link from "next/link";

import { BandBadge, FlagBadge, RiskBadge } from "@/components/risk-badge";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { WatchlistRow } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { shortTicker } from "@/lib/watchlist";
import { flagMessage } from "@/lib/flags";

const c = t.watchlist.columns;

export function WatchlistTable({
  rows,
  selected,
  onToggle,
}: {
  rows: WatchlistRow[];
  selected: Set<string>;
  onToggle: (row: WatchlistRow, checked: boolean) => void;
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-10 pl-4">
            <span className="sr-only">{c.select}</span>
          </TableHead>
          <TableHead>{c.ticker}</TableHead>
          <TableHead>{c.company}</TableHead>
          <TableHead>{c.status}</TableHead>
          <TableHead className="text-right">{c.score}</TableHead>
          <TableHead>{c.riskSignal}</TableHead>
          <TableHead>{c.marketFlags}</TableHead>
          <TableHead className="text-right">{c.openEvents}</TableHead>
          <TableHead>{c.suggestion}</TableHead>
          <TableHead>{c.lastDecision}</TableHead>
          <TableHead>{c.lastReviewed}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={11} className="py-6 text-center text-muted-foreground">
              {t.common.empty}
            </TableCell>
          </TableRow>
        )}
        {rows.map((row) => (
          <TableRow key={row.ticker} data-state={selected.has(row.ticker) ? "selected" : undefined}>
            <TableCell className="risk-rule pl-3" data-risk={row.risk_signal ?? undefined}>
              <Checkbox
                checked={selected.has(row.ticker)}
                onCheckedChange={(checked) => onToggle(row, checked)}
                aria-label={`${c.select} ${row.ticker}`}
              />
            </TableCell>
            <TableCell className="py-2">
              <Link href={`/companies/${row.ticker}`} className="ticker text-xl underline-offset-4 hover:underline">
                {shortTicker(row.ticker)}
              </Link>
            </TableCell>
            <TableCell className="max-w-44 truncate" title={row.company_name}>
              {row.company_name}
            </TableCell>
            <TableCell>{t.relationshipStatus[row.relationship_status]}</TableCell>
            <TableCell className="text-right">
              <div className="flex items-center justify-end gap-2">
                <span className="tabular-nums">{formatNumber(row.total_score, 1)}</span>
                <BandBadge band={row.band} />
              </div>
              {row.score_reliable === false && (
                <div className="text-[11px] text-muted-foreground">{t.watchlist.unreliable}</div>
              )}
            </TableCell>
            <TableCell>
              <RiskBadge level={row.risk_signal} />
            </TableCell>
            <TableCell>
              <div className="flex max-w-48 flex-wrap gap-1">
                {(row.market_flags ?? []).map((flag) => (
                  <span key={flag.code} title={flagMessage(flag)}>
                    <FlagBadge code={flag.code} severity={flag.severity} />
                  </span>
                ))}
              </div>
            </TableCell>
            <TableCell className="text-right tabular-nums">{row.open_event_count}</TableCell>
            <TableCell>
              {row.suggested_modules?.length ? (
                <div className="flex flex-col gap-1">
                  <div className="flex gap-1">
                    {row.suggested_modules.map((m) => (
                      <Badge key={m} variant="secondary">
                        {m}
                      </Badge>
                    ))}
                  </div>
                  {row.suggestion_reason && (
                    <span className="text-[11px] text-muted-foreground">
                      {t.suggestionReason[row.suggestion_reason] ?? row.suggestion_reason}
                    </span>
                  )}
                </div>
              ) : (
                <span className="text-muted-foreground">{t.watchlist.noSuggestion}</span>
              )}
            </TableCell>
            <TableCell>
              {row.last_decision ? (
                <div className="flex flex-col">
                  <span>{t.decision[row.last_decision]}</span>
                  <span className="text-[11px] text-muted-foreground">{formatDate(row.last_decision_at)}</span>
                </div>
              ) : (
                <span className="text-muted-foreground">{t.common.notAvailable}</span>
              )}
            </TableCell>
            <TableCell>{formatDate(row.last_reviewed_at)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
