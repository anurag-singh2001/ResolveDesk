import { createContext, useContext, useEffect, useRef } from "react";
import type { ReactNode, Ref } from "react";
import { Skeleton, Updating, useDelayed } from "../components/states";
import { Button, Card, ErrorState, PageHeader, ScrollRegion, cx, tableClass, thClass, useRetry } from "../components/ui";
import { ApiError } from "../api/client";
import { useApi } from "../lib/useApi";
import type { AsyncState } from "../lib/useApi";
import { useFocusAfterRetry } from "../lib/useFocusWhenLost";
import { formatPaise } from "../lib/money";

/** A metric tile: a label and one number. Numbers are mono. */
export function Tile({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <Card className="p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 font-mono text-2xl font-medium tabular-nums text-foreground">{value}</div>
      {hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
    </Card>
  );
}

/** One number out of one or more reads. A read that failed is never counted as zero. */
export function TileValue({ of, children }: { of: Array<Pick<AsyncState<unknown>, "loading" | "data">>; children: () => ReactNode }) {
  const loading = of.some((s) => s.loading);
  const late = useDelayed(loading);
  if (loading) return <Skeleton className={cx("h-8 w-16", !late && "invisible")} />;
  if (of.some((s) => s.data === undefined)) return <span className="font-sans text-body text-muted-foreground">Not loaded</span>;
  return <>{children()}</>;
}

type Reload = () => Promise<void>;
const Reads = createContext<Set<Reload> | null>(null);

/** Holds the reads on screen, so that one Refresh button re-reads them all. */
export function ReadsProvider({ children }: { children: ReactNode }) {
  const reads = useRef(new Set<Reload>());
  return <Reads.Provider value={reads.current}>{children}</Reads.Provider>;
}

/** Puts a read under the page's Refresh button for as long as it is on screen. */
export function useRefreshed(reload: Reload) {
  const reads = useContext(Reads);
  useEffect(() => {
    reads?.add(reload);
    return () => void reads?.delete(reload);
  }, [reads, reload]);
}

/** `useApi`, refreshed by the page's Refresh button. */
export function useRead<T>(fn: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const state = useApi(fn, deps);
  useRefreshed(state.reload);
  return state;
}

export function PortalHeader({ title, subtitle }: { title: string; subtitle: string }) {
  const reads = useContext(Reads);
  const [refreshing, refresh] = useRetry(() => Promise.all([...(reads ?? [])].map((reload) => reload())));
  return (
    <PageHeader
      title={title}
      subtitle={subtitle}
      actions={
        <Button variant="quiet" className="min-h-11 sm:min-h-8" loading={refreshing} busyLabel="Refreshing…" onClick={refresh}>
          Refresh
        </Button>
      }
    />
  );
}

/** Says that a read shown inside another section failed, with its own "Try again". Nothing while it
 * is well. */
export function ReadProblem({ what, state }: { what: string; state: AsyncState<unknown> }) {
  const { error, refreshError, reload } = state;
  const box = useRef<HTMLDivElement>(null);
  useFocusAfterRetry(box, error ?? refreshError);
  const denied = error instanceof ApiError && (error.status === 403 || error.status === 404);
  return (
    <div ref={box} tabIndex={-1} className={cx(error == null && refreshError == null ? undefined : "mb-3")}>
      {error != null && <ErrorState title={`We couldn't load ${what}.`} error={error} onRetry={denied ? undefined : reload} />}
      {error == null && refreshError != null && (
        <div className="flex flex-wrap items-center gap-control text-caption text-foreground">
          <span>{what[0].toUpperCase() + what.slice(1)}:</span>
          <Updating active={false} error={refreshError} onRetry={reload} />
        </div>
      )}
    </div>
  );
}

/** A table in its own scrolling box. `caption` names both, for screen readers. */
export function DataTable({ caption, head, children }: { caption: string; head: ReactNode; children: ReactNode }) {
  return (
    <ScrollRegion label={caption}>
      <table className={tableClass}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>{head}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </ScrollRegion>
  );
}

export function Th({ right = false, children }: { right?: boolean; children: ReactNode }) {
  return (
    <th scope="col" className={cx(thClass, right && "text-right")}>
      {children}
    </th>
  );
}

export function TileGrid({ children }: { children: ReactNode }) {
  return <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">{children}</div>;
}

export function Section({ title, note, headingRef, children }: { title: string; note?: string; headingRef?: Ref<HTMLHeadingElement>; children: ReactNode }) {
  return (
    <section className="mb-8">
      <h2 ref={headingRef} tabIndex={headingRef ? -1 : undefined} className="text-xl font-medium text-foreground">{title}</h2>
      {note ? <p className="mb-3 mt-1 text-sm text-muted-foreground">{note}</p> : <div className="mb-3" />}
      {children}
    </section>
  );
}

/** Whole paise from micro-paise, integer maths only. Labelled an estimate wherever it shows. */
export function microToRupees(micro: number): string {
  return formatPaise(Math.floor(micro / 1_000_000));
}

/** A ratio as a percentage with one decimal, from integers (display only). */
export function pct(part: number, whole: number): string {
  if (whole <= 0) return "n/a";
  const tenths = Math.floor((part * 1000) / whole);
  return `${Math.floor(tenths / 10)}.${tenths % 10}%`;
}

export function sum<T>(rows: T[], pick: (r: T) => number): number {
  return rows.reduce((a, r) => a + pick(r), 0);
}
