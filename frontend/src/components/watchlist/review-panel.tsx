"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import type { ModuleCode } from "@/lib/api";
import { t } from "@/lib/i18n";
import { MODULES, shortTicker } from "@/lib/watchlist";

const r = t.watchlist.review;

export type ReviewMessage = { kind: "error" | "warning"; text: string; batchId?: string };

/** Selected tickers with their module checkboxes (D4.3) and the Run review button. */
export function ReviewPanel({
  selection,
  onModulesChange,
  onClear,
  onRun,
  running,
  message,
}: {
  selection: Map<string, ModuleCode[]>;
  onModulesChange: (ticker: string, modules: ModuleCode[]) => void;
  onClear: () => void;
  onRun: () => void;
  running: boolean;
  message?: ReviewMessage;
}) {
  const entries = [...selection.entries()];
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-sm font-semibold">{r.title}</h2>
        {entries.length === 0 && <span className="text-sm text-muted-foreground">{r.none}</span>}
        <div className="ml-auto flex gap-2">
          {entries.length > 0 && (
            <Button variant="ghost" size="sm" onClick={onClear} disabled={running}>
              {r.clear}
            </Button>
          )}
          <Button size="sm" onClick={onRun} disabled={entries.length === 0 || running}>
            {running ? r.running : r.run(entries.length)}
          </Button>
        </div>
      </div>
      {entries.length > 0 && (
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {entries.map(([ticker, modules]) => (
            <li key={ticker} className="flex items-center gap-3 text-sm">
              <span className="w-14 font-medium">{shortTicker(ticker)}</span>
              {MODULES.map((m) => {
                const checked = modules.includes(m);
                const id = `module-${ticker}-${m}`;
                return (
                  <div key={m} className="flex items-center gap-1.5">
                    <Checkbox
                      id={id}
                      checked={checked}
                      // at least one module per ticker
                      disabled={running || (checked && modules.length === 1)}
                      onCheckedChange={(next) =>
                        onModulesChange(
                          ticker,
                          next ? MODULES.filter((x) => x === m || modules.includes(x)) : modules.filter((x) => x !== m),
                        )
                      }
                    />
                    <Label htmlFor={id} className="font-normal" title={t.module[m]}>
                      {m}
                    </Label>
                  </div>
                );
              })}
            </li>
          ))}
        </ul>
      )}
      {message && (
        <p
          className={
            message.kind === "error"
              ? "rounded-md border border-destructive/40 px-3 py-2 text-sm text-destructive"
              : "rounded-md border border-risk-medium/40 px-3 py-2 text-sm"
          }
        >
          {message.text}{" "}
          {message.batchId && (
            <Link href={`/batches/${message.batchId}`} className="font-medium underline underline-offset-4">
              {r.openBatch}
            </Link>
          )}
        </p>
      )}
    </div>
  );
}
