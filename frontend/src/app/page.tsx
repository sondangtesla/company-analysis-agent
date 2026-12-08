"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { LoadState } from "@/components/load-state";
import { ReviewPanel, type ReviewMessage } from "@/components/watchlist/review-panel";
import { WatchlistFiltersBar } from "@/components/watchlist/watchlist-filters";
import { WatchlistTable } from "@/components/watchlist/watchlist-table";
import { useApi } from "@/hooks/use-api";
import { api, errorMessage, type ModuleCode, type WatchlistRow } from "@/lib/api";
import { t } from "@/lib/i18n";
import { applyFilters, defaultModules, EMPTY_FILTERS, shortTicker, sortRows } from "@/lib/watchlist";

/** Page 1: Watchlist (SPEC §6): monitor the tickers, pick tickers + modules, start a review batch. */
export default function WatchlistPage() {
  const router = useRouter();
  const { data, error, loading, reload } = useApi("watchlist", () => api.GET("/watchlist"));
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [selection, setSelection] = useState<Map<string, ModuleCode[]>>(new Map());
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState<ReviewMessage>();

  const rows = useMemo(() => sortRows(applyFilters(data ?? [], filters)), [data, filters]);

  const toggle = (row: WatchlistRow, checked: boolean) => {
    setMessage(undefined);
    setSelection((current) => {
      const next = new Map(current);
      if (checked) next.set(row.ticker, defaultModules(row));
      else next.delete(row.ticker);
      return next;
    });
  };

  const setModules = (ticker: string, modules: ModuleCode[]) =>
    setSelection((current) => new Map(current).set(ticker, modules));

  const run = async () => {
    setRunning(true);
    setMessage(undefined);
    try {
      const items = [...selection.entries()].map(([ticker, modules]) => ({ ticker, modules }));
      const { data: created, error: failure, response } = await api.POST("/reviews", { body: { items } });
      if (created) {
        if (created.dispatched) {
          router.push(`/batches/${created.batch_id}`);
          return;
        }
        setSelection(new Map());
        setMessage({ kind: "warning", text: t.watchlist.review.notDispatched, batchId: created.batch_id });
        return;
      }
      const tickers = (failure as { tickers?: string[] } | undefined)?.tickers;
      setMessage({
        kind: "error",
        text:
          response.status === 409 && tickers?.length
            ? t.watchlist.review.conflict(tickers.map(shortTicker).join(", "))
            : `${t.common.error}: ${errorMessage(failure)}`,
      });
    } catch (exc) {
      setMessage({ kind: "error", text: `${t.common.error}: ${errorMessage(exc)}` });
    } finally {
      setRunning(false);
    }
  };

  return (
    <section className="space-y-4">
      <div>
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{t.nav.watchlist}</h1>
        <p className="text-sm text-muted-foreground">{t.watchlist.intro}</p>
      </div>
      <LoadState loading={loading} error={data ? undefined : error} onRetry={reload} />
      {data && (
        <>
          <ReviewPanel
            selection={selection}
            onModulesChange={setModules}
            onClear={() => setSelection(new Map())}
            onRun={run}
            running={running}
            message={message}
          />
          <WatchlistFiltersBar value={filters} onChange={setFilters} shown={rows.length} total={data.length} />
          <WatchlistTable rows={rows} selected={new Set(selection.keys())} onToggle={toggle} />
        </>
      )}
    </section>
  );
}
