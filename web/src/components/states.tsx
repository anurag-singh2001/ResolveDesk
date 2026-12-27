import { Component, createContext, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { ApiError } from "../api/client";
import type { AsyncState } from "../lib/useApi";
import { Button, EmptyState, ErrorState, Spinner, cx, useRetry } from "./ui";

/** Loading signs wait this long, so a fast answer never flashes one. */
export const SIGN_DELAY_MS = 200;

/** True once `active` has lasted `ms`; false again as soon as it ends. */
export function useDelayed(active: boolean, ms = SIGN_DELAY_MS): boolean {
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!active) return;
    const id = window.setTimeout(() => setLate(true), ms);
    return () => {
      window.clearTimeout(id);
      setLate(false);
    };
  }, [active, ms]);
  return active && late;
}

const InsideGroup = createContext(false);

/** One loading placeholder made of any shapes. It takes its full size at once but stays unseen for
 * the first 200 ms, so nothing moves and nothing flashes. Announced once, however many shapes. */
export function SkeletonGroup({ label = "Loading…", children, className }: { label?: string; children: ReactNode; className?: string }) {
  const nested = useContext(InsideGroup);
  const shown = useDelayed(!nested);
  if (nested) return <div className={className}>{children}</div>;
  return (
    <InsideGroup.Provider value={true}>
      <div className={className}>
        <span role="status" className="sr-only">
          {shown ? label : ""}
        </span>
        <div aria-hidden="true" data-testid="skeleton" className={shown ? undefined : "invisible"}>
          {children}
        </div>
      </div>
    </InsideGroup.Provider>
  );
}

/** A single bar. Size it like the text or box it stands for, e.g. `h-4 w-32`. */
export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <span aria-hidden="true" className={cx("skeleton block max-w-full", className)} />;
}

/** A list or table inside a card. `rowClassName` sets the real row's height when it is not 4rem. */
export function SkeletonRows({ rows = 5, rowClassName = "h-16", label }: { rows?: number; rowClassName?: string; label?: string }) {
  return (
    <SkeletonGroup label={label}>
      <div className="card-chai divide-y divide-border">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className={cx("flex items-center justify-between gap-card px-card", rowClassName)}>
            <div className="min-w-0 flex-1 space-y-2">
              <Skeleton className="h-4 w-1/2" />
              <Skeleton className="h-3 w-1/3" />
            </div>
            <Skeleton className="h-5 w-16 shrink-0" />
          </div>
        ))}
      </div>
    </SkeletonGroup>
  );
}

/** A card with a heading and some text. Pass a height in `className` to match a taller card. */
export function SkeletonCard({ lines = 3, label, className }: { lines?: number; label?: string; className?: string }) {
  return (
    <SkeletonGroup label={label}>
      <div className={cx("card-chai space-y-row p-card", className)}>
        <Skeleton className="h-5 w-2/5" />
        {Array.from({ length: lines }, (_, i) => (
          <Skeleton key={i} className={i === lines - 1 ? "h-4 w-3/5" : "h-4 w-full"} />
        ))}
      </div>
    </SkeletonGroup>
  );
}

/** The line above loaded content: "Updating…" during a re-read, or that the re-read failed. Its
 * height is always reserved, so the content below does not move. */
export function Updating({ active, error, onRetry }: { active: boolean; error?: unknown; onRetry?: () => unknown }) {
  const late = useDelayed(active);
  const [retrying, retry] = useRetry(onRetry);
  const failed = error != null;
  return (
    <div className="flex min-h-6 flex-wrap items-center gap-control text-caption text-muted-foreground">
      <span role="status" className="inline-flex items-center gap-control">
        {failed && !retrying ? (
          <span className="text-yellow-700 dark:text-yellow-400">Couldn't update. This is what loaded before.</span>
        ) : (
          (late || retrying) && (
            <>
              <Spinner className="h-3 w-3" />
              Updating…
            </>
          )
        )}
      </span>
      {failed && onRetry && (
        <button
          type="button"
          onClick={retry}
          aria-disabled={retrying || undefined}
          className="min-h-6 font-medium text-foreground underline underline-offset-2 hover:text-brand active:opacity-70"
        >
          Try again
        </button>
      )}
    </div>
  );
}

function subscribeOnline(notify: () => void) {
  window.addEventListener("online", notify);
  window.addEventListener("offline", notify);
  return () => {
    window.removeEventListener("online", notify);
    window.removeEventListener("offline", notify);
  };
}

/** What the browser says about the connection. False is reliable; true only means "maybe". */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine !== false);
}

/** Mount once, in the shell. Sits over the bottom edge, so it moves nothing when it appears. */
export function OfflineNotice() {
  const online = useOnline();
  return (
    <div aria-live="polite">
      {!online && (
        <p className="offline-notice no-print fade-in fixed inset-x-card bottom-card z-notice mx-auto max-w-md rounded-lg border border-input bg-background px-card py-row text-center text-body text-foreground">
          You're offline. What's on screen may be out of date.
        </p>
      )}
    </div>
  );
}

/** A filter that found nothing. Not the same as having nothing yet. */
export function NoMatch({ onClear, title = "Nothing matches these filters", children, level }: { onClear: () => void; title?: string; children?: ReactNode; level?: 2 | 3 }) {
  return (
    <EmptyState
      title={title}
      level={level}
      action={
        <Button variant="outline" onClick={onClear}>
          Clear filters
        </Button>
      }
    >
      {children}
    </EmptyState>
  );
}

/** Keeps a crash while drawing one section from taking down the page. */
class SectionBoundary extends Component<{ title: string; reload: () => Promise<void>; children: ReactNode }, { crash: unknown }> {
  state = { crash: null as unknown };

  static getDerivedStateFromError(crash: unknown) {
    return { crash: crash ?? new Error("render failed") };
  }

  retry = async () => {
    await this.props.reload();
    this.setState({ crash: null });
  };

  render() {
    return this.state.crash ? <ErrorState error={this.state.crash} title={this.props.title} onRetry={this.retry} /> : this.props.children;
  }
}

function Content<T>({ data, render }: { data: T; render: (data: T) => ReactNode }) {
  return <>{render(data)}</>;
}

export interface SectionProps<T> {
  /** The result of `useApi`. */
  state: AsyncState<T>;
  /** In the shape and size of the real content. */
  skeleton: ReactNode;
  /** Shown when `isEmpty(data)`. Without it the content is drawn as usual. */
  empty?: ReactNode;
  /** Default: null, undefined or an empty list. */
  isEmpty?: (data: T) => boolean;
  /** What this section holds, for "We couldn't load ___.", e.g. "the case history". */
  what?: string;
  /** False when the page has one "Updating" line for all its sections. A failed re-read still shows. */
  sign?: boolean;
  children: (data: T) => ReactNode;
}

const nothing = (data: unknown) => data == null || (Array.isArray(data) && data.length === 0);

/** One part of a page that loads by itself: skeleton, error with "Try again", empty, or content with
 * its refresh line. "Try again" only re-reads. */
export function Section<T>({ state, skeleton, empty, isEmpty = nothing, what = "this", sign = true, children }: SectionProps<T>) {
  const { data, error, loading, refreshing, refreshError, reload } = state;
  const box = useRef<HTMLDivElement>(null);
  const retried = useRef(false);
  const title = `We couldn't load ${what}.`;
  const settled = !loading && error == null && refreshError == null;

  // "Try again" disappears when it works, so hand its focus to the section instead of losing it.
  useEffect(() => {
    if (!settled || !retried.current) return;
    retried.current = false;
    if (document.activeElement === document.body) box.current?.focus();
  }, [settled]);

  const retry = () => {
    retried.current = true;
    return reload();
  };
  // Asking again cannot help someone who has no access, and must not hint that there is something.
  const denied = error instanceof ApiError && (error.status === 403 || error.status === 404);

  let body: ReactNode;
  if (loading) body = skeleton;
  else if (error != null) body = <ErrorState error={error} title={title} onRetry={denied ? undefined : retry} />;
  else {
    body = (
      <>
        {(sign || refreshError != null) && <Updating active={refreshing} error={refreshError} onRetry={retry} />}
        <SectionBoundary title={title} reload={reload}>
          {empty !== undefined && isEmpty(data as T) ? empty : <Content data={data as T} render={children} />}
        </SectionBoundary>
      </>
    );
  }
  return (
    <div ref={box} tabIndex={-1} aria-busy={loading || undefined}>
      {body}
    </div>
  );
}
