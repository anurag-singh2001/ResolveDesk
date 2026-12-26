import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { CHANGED_EVENT } from "../api/client";
import { api } from "../api/endpoints";
import type { CustomerUpdate } from "../api/types";
import { customerUpdateLabel } from "../lib/customerUpdateLabel";
import { formatDateTime } from "../lib/format";
import { useApi } from "../lib/useApi";
import { cx } from "./ui";

interface Feed {
  updates: CustomerUpdate[];
  loading: boolean;
  error: unknown;
  reload: () => Promise<void>;
  storageKey: string;
}

const Context = createContext<Feed>({
  updates: [], loading: false, error: null, reload: async () => {}, storageKey: "",
});

export function useCustomerUpdates() {
  return useContext(Context);
}

// AppShell mounts a fresh provider for each customer and tenant. The orders pages and
// bell share one response so that they agree about approval versus provider confirmation.
export function CustomerUpdatesProvider({ scope, children }: { scope: string; children: ReactNode }) {
  const { data, loading, error: failed, refreshError, reload } = useApi(() => api.customerUpdates(), []);
  // Old updates may already be untrue ("processing"), so a failed refresh says so, like a first load.
  const error = failed ?? refreshError;
  const { pathname } = useLocation();
  const previous = useRef(pathname);
  useEffect(() => {
    if (previous.current !== pathname) void reload();
    previous.current = pathname;
  }, [pathname, reload]);
  useEffect(() => {
    const refresh = () => { if (!document.hidden) void reload(); };
    const timer = window.setInterval(refresh, 30_000);
    window.addEventListener(CHANGED_EVENT, refresh);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(CHANGED_EVENT, refresh);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [reload]);
  return (
    <Context.Provider value={{
      updates: error ? [] : data ?? [], loading, error, reload,
      storageKey: "resolvedesk.readUpdates." + scope,
    }}>
      {children}
    </Context.Provider>
  );
}

function readIds(key: string): Set<string> {
  try {
    const ids: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (Array.isArray(ids)) return new Set(ids.filter(id => typeof id === "string"));
  } catch { /* Storage may be blocked or cleared. */ }
  return new Set();
}

export function NotificationBell() {
  const { updates, loading, error, reload, storageKey } = useCustomerUpdates();
  const [read, setRead] = useState(() => readIds(storageKey));
  const unread = updates.filter(u => !read.has(u.update_id)).length;
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  useEffect(() => { setOpen(false); }, [location]);
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === storageKey || e.key === null) setRead(readIds(storageKey));
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [storageKey]);

  useEffect(() => {
    if (!open) return;
    const outside = (e: Event) => {
      if (!container.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  // Only cache opaque update IDs. A new update for a previously read case is unread.
  function markRead(id?: string) {
    const saved = readIds(storageKey);
    const ids = updates.map(u => u.update_id).filter(key => !id || key === id || read.has(key) || saved.has(key));
    setRead(new Set(ids));
    try { localStorage.setItem(storageKey, JSON.stringify(ids)); } catch { /* In-memory fallback. */ }
  }

  return (
    <div ref={container} className="shrink-0 sm:relative">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={open ? "case-notifications" : undefined}
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        title="Notifications"
        className="relative flex h-9 w-9 items-center justify-center rounded-full hover:bg-muted"
        onClick={() => { if (!open) void reload(); setOpen(!open); }}
      >
        <svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M6 9a6 6 0 0 1 12 0c0 6 3 6 3 8H3c0-2 3-2 3-8M10 20a2.3 2.3 0 0 0 4 0M12 2v1" />
        </svg>
        {unread > 0 && (
          <span aria-hidden="true" className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-orange-700 px-1 text-center text-[10px] font-bold leading-4 text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <section id="case-notifications" aria-label="Notifications" className="absolute inset-x-2 top-14 z-popover max-h-[calc(100dvh-5rem)] overflow-y-auto rounded-xl border border-border bg-background sm:inset-x-auto sm:-right-32 sm:top-11 sm:w-96">
          <div className="flex items-center justify-between gap-2 border-b border-border p-4">
            <h2 className="font-montserrat text-sm font-semibold">Notifications</h2>
            {unread > 0 && (
              <button type="button" className="inline-flex min-h-6 shrink-0 items-center text-xs font-medium underline underline-offset-2" onClick={() => markRead()}>Mark all as read</button>
            )}
          </div>
          {loading ? <p role="status" className="p-4 text-sm">Loading updates…</p> : error ? (
            <p role="alert" className="p-4 text-sm">Couldn’t load updates. <button type="button" className="inline-flex min-h-6 items-center underline" onClick={() => void reload()}>Retry</button></p>
          ) : updates.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">No case updates yet.</p>
          ) : (
            <ul className="divide-y divide-border">
              {updates.map(u => (
                <li key={u.update_id}>
                  <Link to={`/cases/${u.case_id}`} onClick={() => { markRead(u.update_id); setOpen(false); }} className="block p-4 text-sm hover:bg-muted">
                    <span className="flex flex-wrap items-center gap-x-2">
                      {!read.has(u.update_id) && <span className="h-2 w-2 rounded-full bg-brand"><span className="sr-only">Unread</span></span>}
                      <span className={cx(!read.has(u.update_id) && "font-semibold")}>{customerUpdateLabel(u)}</span>
                      {u.order_ref && <span className="font-mono text-xs">{u.order_ref}</span>}
                    </span>
                    <span className="my-1 block text-muted-foreground">{u.message}</span>
                    <time className="text-xs text-muted-foreground" dateTime={u.updated_at}>{formatDateTime(u.updated_at)}</time>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
