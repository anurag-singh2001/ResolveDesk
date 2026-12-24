import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Badge, Button, EmptyState, ErrorState, Loading, cx, numClass, tableClass, tableWrapClass, tdClass, thClass } from "../components/ui";
import { errorMessage } from "../api/client";
import { usePlatform } from "./session";
import type { EvalRunItem, EvalRunsPage } from "./evalTypes";

interface Paged<P, I> {
  first: P | undefined;
  items: I[];
  nextCursor: string | null;
  loading: boolean;
  error: unknown;
  loadingMore: boolean;
  moreError: unknown;
  reload: () => void;
  loadMore: () => void;
}

/** Cursor pagination: the first page on mount (and when deps change), then "Load more". */
export function usePaged<P extends { next_cursor: string | null; items: I[] }, I>(
  fetchPage: (cursor: string | null) => Promise<P>,
  deps: unknown[],
): Paged<P, I> {
  const [first, setFirst] = useState<P | undefined>(undefined);
  const [items, setItems] = useState<I[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<unknown>(null);
  const fnRef = useRef(fetchPage);
  fnRef.current = fetchPage;
  const seq = useRef(0);

  const reload = useCallback(() => {
    const mine = ++seq.current;
    setLoading(true);
    setError(null);
    setMoreError(null);
    fnRef.current(null).then(
      (page) => {
        if (mine !== seq.current) return;
        setFirst(page);
        setItems(page.items);
        setNextCursor(page.next_cursor);
        setLoading(false);
      },
      (err) => {
        if (mine !== seq.current) return;
        setFirst(undefined);
        setItems([]);
        setError(err);
        setLoading(false);
      },
    );
  }, []);

  const loadMore = useCallback(() => {
    if (!nextCursor) return;
    const mine = seq.current;
    setLoadingMore(true);
    setMoreError(null);
    fnRef.current(nextCursor).then(
      (page) => {
        if (mine !== seq.current) return;
        setItems((prev) => [...prev, ...page.items]);
        setNextCursor(page.next_cursor);
        setLoadingMore(false);
      },
      (err) => {
        if (mine !== seq.current) return;
        setMoreError(err);
        setLoadingMore(false);
      },
    );
  }, [nextCursor]);

  useEffect(() => {
    setFirst(undefined);
    setItems([]);
    setNextCursor(null);
    reload();
    return () => {
      seq.current++;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { first, items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore };
}

export function LoadMore({ paged, label }: { paged: Pick<Paged<unknown, unknown>, "nextCursor" | "loadingMore" | "moreError" | "loadMore">; label: string }) {
  if (!paged.nextCursor) return null;
  return (
    <div className="mt-3 flex flex-col items-start gap-2">
      {paged.moreError ? <Alert>Couldn't load more: {errorMessage(paged.moreError)}</Alert> : null}
      <Button variant="outline" loading={paged.loadingMore} onClick={paged.loadMore} aria-label={label}>
        Load more
      </Button>
    </div>
  );
}

const PAGE_SIZE = 20;

function day(iso: string): string {
  return iso.slice(0, 10);
}

export function EvalRuns({ selected, onSelect }: { selected: string | null; onSelect: (runId: string) => void }) {
  const { get } = usePlatform();
  const paged = usePaged<EvalRunsPage, EvalRunItem>(
    (cursor) => get<EvalRunsPage>(`/eval-runs?limit=${PAGE_SIZE}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    [get],
  );
  const page = paged.first;
  const right = cx(tdClass, numClass, "text-right");

  if (paged.loading) return <Loading label="Loading evaluation runs…" />;
  if (paged.error) return <ErrorState error={paged.error} onRetry={paged.reload} />;
  if (!page) return null;

  const unreadable = page.unreadable_count > 0 && (
    <div className="mb-3">
      <Alert tone="warning">
        {page.unreadable_count === 1 ? "1 run could not be read" : `${page.unreadable_count} runs could not be read`} and{" "}
        {page.unreadable_count === 1 ? "is" : "are"} not shown. They are not counted as zero.
      </Alert>
    </div>
  );

  if (page.state === "not_configured") {
    return (
      <EmptyState title="Evaluation results are not set up here">
        No results folder is configured on this server, so there is nothing to show. This is not the same as zero runs.
      </EmptyState>
    );
  }
  if (page.state === "empty" || paged.items.length === 0) {
    return (
      <>
        {unreadable}
        <EmptyState title="No evaluation runs yet">Results appear here after an offline evaluation run is saved.</EmptyState>
      </>
    );
  }

  return (
    <>
      {unreadable}
      <div className={tableWrapClass}>
        <table className={tableClass}>
          <thead>
            <tr>
              <th className={thClass}>Saved on</th>
              <th className={thClass}>Code version</th>
              <th className={thClass}>Question set</th>
              <th className={cx(thClass, "text-right")}>Cases</th>
              <th className={cx(thClass, "text-right")}>Variants</th>
              <th className={cx(thClass, "text-right")}>Passed</th>
              <th className={cx(thClass, "text-right")}>Failed</th>
              <th className={cx(thClass, "text-right")}>Incomplete</th>
              <th className={thClass}>Safety gate</th>
              <th className={thClass}>Review</th>
              <th className={thClass}><span className="sr-only">Open</span></th>
            </tr>
          </thead>
          <tbody>
            {paged.items.map((r) => (
              <tr key={r.run_id} className={selected === r.run_id ? "bg-muted/50" : undefined}>
                <td className={cx(tdClass, "font-mono whitespace-nowrap")} title="Taken from the result file's saved time">
                  {day(r.recorded_at)}
                </td>
                <td className={cx(tdClass, "font-mono")}>{r.revision}</td>
                <td className={tdClass}>
                  <span className="font-mono">{r.matrix_version}</span>
                  <div className="text-xs text-muted-foreground">Rubric {r.rubric_version}</div>
                </td>
                <td className={right}>{r.cases}</td>
                <td className={right}>{r.variants}</td>
                <td className={right}>{r.status.pass}</td>
                <td className={right}>{r.status.fail}</td>
                <td className={right}>{r.status.incomplete}</td>
                <td className={tdClass}>{r.blocked ? <Badge tone="danger">Blocked</Badge> : <Badge tone="success">Clear</Badge>}</td>
                <td className={tdClass}>
                  <div>{r.review_status === "reviewed" ? "Reviewed" : "Not reviewed"}</div>
                  <div className="text-xs text-muted-foreground">{r.human_ratings === "none" ? "No independent ratings" : "Ratings recorded"}</div>
                </td>
                <td className={tdClass}>
                  <Button variant="quiet" onClick={() => onSelect(r.run_id)} aria-label={`Show quality for the run saved on ${day(r.recorded_at)}, version ${r.revision}`}>
                    {selected === r.run_id ? "Showing" : "Show quality"}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <LoadMore paged={paged} label="Load more evaluation runs" />
    </>
  );
}
