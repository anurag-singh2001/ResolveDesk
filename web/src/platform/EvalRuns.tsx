import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage } from "../api/client";
import { Section as Loaded, SkeletonRows } from "../components/states";
import { Alert, Badge, Button, EmptyState, cx, numClass, tdClass } from "../components/ui";
import type { AsyncState } from "../lib/useApi";
import { useFocusWhenLost } from "../lib/useFocusWhenLost";
import { DataTable, Th, useRead } from "./parts";
import { usePlatform } from "./session";
import type { EvalRunItem, EvalRunsPage } from "./evalTypes";

interface Pages<P, I> {
  first: P;
  items: I[];
  nextCursor: string | null;
}

export interface Paged<P, I> extends AsyncState<Pages<P, I>> {
  loadingMore: boolean;
  moreError: unknown;
  loadMore: () => void;
}

/** Cursor pagination: the first page on mount (and when deps change), then "Load more". A refresh
 * keeps the rows on screen, and re-reads every page that was open. */
export function usePaged<P extends { next_cursor: string | null; items: I[] }, I>(
  fetchPage: (cursor: string | null) => Promise<P>,
  deps: unknown[],
): Paged<P, I> {
  const open = useRef(1);
  const base = useRead(async (): Promise<Pages<P, I>> => {
    const wanted = open.current;
    const first = await fetchPage(null);
    let items = first.items;
    let nextCursor = first.next_cursor;
    for (let pages = 1; pages < wanted && nextCursor; pages++) {
      const page = await fetchPage(nextCursor);
      items = [...items, ...page.items];
      nextCursor = page.next_cursor;
    }
    return { first, items, nextCursor };
  }, deps);

  // Pages opened since the last full read. They belong to that read only.
  const [more, setMore] = useState<{ of: Pages<P, I>; items: I[]; nextCursor: string | null } | null>(null);
  const [state, setState] = useState<{ of: Pages<P, I> | undefined; loading: boolean; error: unknown }>({ of: undefined, loading: false, error: null });
  const latest = useRef(base.data);
  latest.current = base.data;
  const running = useRef<Pages<P, I> | null>(null);

  const extra = more && more.of === base.data ? more : null;
  const data = base.data && extra ? { ...base.data, items: [...base.data.items, ...extra.items], nextCursor: extra.nextCursor } : base.data;
  const nextCursor = data?.nextCursor ?? null;

  const loadMore = useCallback(async () => {
    const of = latest.current;
    if (!of || !nextCursor || running.current === of) return;
    running.current = of;
    setState({ of, loading: true, error: null });
    try {
      const page = await fetchPage(nextCursor);
      if (latest.current !== of) return;
      open.current += 1;
      setMore((m) => ({ of, items: [...(m?.of === of ? m.items : []), ...page.items], nextCursor: page.next_cursor }));
      setState({ of, loading: false, error: null });
    } catch (error) {
      if (latest.current === of) setState({ of, loading: false, error });
    } finally {
      if (running.current === of) running.current = null;
    }
  }, [fetchPage, nextCursor]);

  // Another list starts at its first page again.
  useEffect(
    () => () => {
      open.current = 1;
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    deps,
  );

  const mine = state.of === base.data;
  return { ...base, data, loadingMore: mine && state.loading, moreError: mine ? state.error : null, loadMore: () => void loadMore() };
}

export function LoadMore({ paged, label }: { paged: Paged<unknown, unknown>; label: string }) {
  const end = useRef<HTMLParagraphElement>(null);
  const rows = paged.data?.items.length ?? 0;
  const done = !paged.data?.nextCursor;
  // The button goes away with the last page.
  useFocusWhenLost(end, done);
  return (
    <div className={cx("flex flex-col items-start gap-2", !done && "mt-3")}>
      {paged.moreError ? <Alert>Couldn't load more: {errorMessage(paged.moreError)}</Alert> : null}
      {!done && (
        <Button variant="outline" loading={paged.loadingMore} busyLabel="Loading…" onClick={paged.loadMore} aria-label={label}>
          Load more
        </Button>
      )}
      <p ref={end} tabIndex={-1} aria-live="polite" className="sr-only">
        {rows} {rows === 1 ? "row" : "rows"} shown{done ? ", which is all of them" : ""}
      </p>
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
  return (
    <Loaded
      state={paged}
      isEmpty={() => false}
      skeleton={<div className="pt-6"><SkeletonRows rows={4} rowClassName="h-16" label="Loading evaluation runs…" /></div>}
    >
      {() => <RunList paged={paged} selected={selected} onSelect={onSelect} />}
    </Loaded>
  );
}

function RunList({ paged, selected, onSelect }: { paged: Paged<EvalRunsPage, EvalRunItem>; selected: string | null; onSelect: (runId: string) => void }) {
  const right = cx(tdClass, numClass, "text-right");
  if (!paged.data) return null;
  const { first: page, items } = paged.data;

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
  if (page.state === "empty" || items.length === 0) {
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
      <DataTable
        caption="Evaluation runs"
        head={
          <>
              <Th>Saved on</Th>
              <Th>Code version</Th>
              <Th>Question set</Th>
              <Th right>Cases</Th>
              <Th right>Variants</Th>
              <Th right>Passed</Th>
              <Th right>Failed</Th>
              <Th right>Incomplete</Th>
              <Th>Safety gate</Th>
              <Th>Review</Th>
              <Th><span className="sr-only">Open</span></Th>
          </>
        }
      >
            {items.map((r) => (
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
                  <Button variant="quiet" onClick={() => onSelect(r.run_id)} aria-label={`${selected === r.run_id ? "Showing" : "Show"} quality for the run saved on ${day(r.recorded_at)}, version ${r.revision}`}>
                    {selected === r.run_id ? "Showing" : "Show quality"}
                  </Button>
                </td>
              </tr>
            ))}
      </DataTable>
      <LoadMore paged={paged} label="Load more evaluation runs" />
    </>
  );
}
