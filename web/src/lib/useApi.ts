import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

export interface AsyncState<T> {
  data: T | undefined;
  /** Why there is nothing to show. Null while data is on screen; see `refreshError`. */
  error: unknown;
  /** The first load: nothing to show yet. */
  loading: boolean;
  /** A re-read is running. Whatever is on screen stays. */
  refreshing: boolean;
  /** The last re-read failed, so `data` is what loaded before it. Say so next to the data. */
  refreshError: unknown;
  reload: () => Promise<void>;
}

export interface UseApiOptions {
  /** For filters only: keep the old list while the new one loads. Never for a record's address. */
  keepPrevious?: boolean;
}

interface Snapshot<T> {
  data: T | undefined;
  loaded: boolean;
  /** `data` answers the current deps, not the ones before them. */
  current: boolean;
  error: unknown;
  loading: boolean;
  refreshing: boolean;
  refreshError: unknown;
}

const FIRST_LOAD = { data: undefined, loaded: false, current: false, error: null, loading: true, refreshing: false, refreshError: null };

/** The server answered that this person may not see it (any more): old data must go too. */
function accessLost(err: unknown): boolean {
  return err instanceof ApiError && [401, 403, 404].includes(err.status);
}

/** Run `fn` on mount and when `deps` change; `reload()` re-runs it and keeps the data on screen,
 * even when it fails. Changing `deps` clears the data unless `keepPrevious` is set. */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = [], { keepPrevious = false }: UseApiOptions = {}): AsyncState<T> {
  const [state, setState] = useState<Snapshot<T>>(FIRST_LOAD);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const seq = useRef(0);

  const run = useCallback(async () => {
    const mine = ++seq.current;
    setState((s) => (s.loading || s.refreshing ? s : { ...s, refreshing: true }));
    try {
      const data = await fnRef.current();
      if (mine !== seq.current) return;
      setState({ data, loaded: true, current: true, error: null, loading: false, refreshing: false, refreshError: null });
    } catch (err) {
      if (mine !== seq.current) return;
      setState((s) =>
        // Rows kept from another filter are not an answer to this one, so only current data survives.
        s.loaded && s.current && !accessLost(err)
          ? { ...s, error: null, loading: false, refreshing: false, refreshError: err }
          : { ...FIRST_LOAD, loading: false, error: err },
      );
    }
  }, []);

  useEffect(() => {
    setState((s) => (keepPrevious && s.loaded ? { ...s, current: false, refreshing: true, refreshError: null } : FIRST_LOAD));
    void run();
    return () => {
      seq.current++;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const { data, error, loading, refreshing, refreshError } = state;
  return { data, error, loading, refreshing, refreshError, reload: run };
}

/** Re-reads when `version` changes, keeping what is on screen meanwhile and if it fails. For data
 * that depends on something the page already polls, such as the stage of the same case. */
export function useReloadWhen(version: string, reload: () => Promise<void>) {
  const seen = useRef(version);
  useEffect(() => {
    if (seen.current === version) return;
    seen.current = version;
    void reload();
  }, [version, reload]);
}
