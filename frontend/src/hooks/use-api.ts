"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { errorMessage } from "@/lib/api";

type ApiResult<T> = { data?: T; error?: unknown };

type State<T> = { key: string; data?: T; error?: string };

/**
 * Loads data from FastAPI in the browser and reloads it while `refreshMs(data)` returns a delay
 * (D4.4: running batches are polled every 10 s). `key` identifies the request: a new key loads again.
 */
export function useApi<T>(
  key: string,
  load: () => Promise<ApiResult<T>>,
  refreshMs?: (data: T) => number | null,
) {
  const [state, setState] = useState<State<T>>({ key: "" });
  const [reloadCount, setReloadCount] = useState(0);
  const loadRef = useRef(load);
  const refreshRef = useRef(refreshMs);

  useEffect(() => {
    loadRef.current = load;
    refreshRef.current = refreshMs;
  });

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const run = async () => {
      let next: State<T>;
      try {
        const result = await loadRef.current();
        next = result.error !== undefined || result.data === undefined
          ? { key, error: errorMessage(result.error ?? "No data") }
          : { key, data: result.data };
      } catch (exc) {
        next = { key, error: errorMessage(exc) };
      }
      if (cancelled) return;
      setState((previous) => (next.error && previous.key === key ? { ...previous, error: next.error } : next));
      const delay = next.data !== undefined && refreshRef.current ? refreshRef.current(next.data) : null;
      if (delay !== null) timer = setTimeout(run, delay);
    };

    run();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [key, reloadCount]);

  const reload = useCallback(() => setReloadCount((n) => n + 1), []);
  const current = state.key === key ? state : undefined;
  return {
    data: current?.data,
    error: current?.error,
    loading: current === undefined,
    reload,
  };
}
