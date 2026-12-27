import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { writeDraft } from "./labState";
import { API_URL, ApiError, TIME_LIMIT_MS, UnknownOutcomeError } from "../api/client";

// The platform admin's token has its own key and its own fetch path. It is never sent by the
// tenant client and the tenant token is never sent here. A 401 or 403 clears it.
export const PLATFORM_KEY = "resolvedesk.platform.session";

interface Stored {
  token: string;
  expiresAt: string | null;
}

function read(): Stored | null {
  try {
    const raw = sessionStorage.getItem(PLATFORM_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Stored;
    if (!s.token) return null;
    if (s.expiresAt && new Date(s.expiresAt).getTime() <= Date.now()) return null;
    return s;
  } catch {
    return null;
  }
}

function write(s: Stored | null) {
  try {
    if (s) sessionStorage.setItem(PLATFORM_KEY, JSON.stringify(s));
    else sessionStorage.removeItem(PLATFORM_KEY);
  } catch {
    /* storage blocked: the in-memory token still works for this page */
  }
}

interface PlatformValue {
  signedIn: boolean;
  /** The server answered 404: the platform admin is not configured here. */
  disabled: boolean;
  notice: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => void;
  get: <T>(path: string) => Promise<T>;
  /** POST or PUT a JSON body (scenario lab only). Sent once, never again by itself. With no answer it
   * throws UnknownOutcomeError. */
  send: <T>(method: "POST" | "PUT", path: string, body: unknown, opts?: { timeoutMs?: number }) => Promise<T>;
}

const Ctx = createContext<PlatformValue | null>(null);

export function usePlatform(): PlatformValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("usePlatform outside PlatformProvider");
  return v;
}

/** The rules of `request` in api/client.ts (time limits, unknown outcomes, no retries), on a path of
 * its own: that one holds the business token and ends the business session on a 401. */
async function call(path: string, init: RequestInit, { timeoutMs, write }: { timeoutMs: number; write: boolean }): Promise<unknown> {
  const noAnswer = () =>
    write ? new UnknownOutcomeError() : new ApiError(0, "Can't reach the server. Check your connection and try again.");
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let res: Response | undefined;
  let text = "";
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, signal: controller.signal });
    text = await res.text();
  } catch {
    // The status line of a refusal is a definite answer even if its body got lost.
    if (!res || res.status < 400 || res.status >= 500) throw noAnswer();
  } finally {
    window.clearTimeout(timer);
  }
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in (data as object) ? (data as { detail: unknown }).detail : data;
    if (res.status >= 500 && write) throw new UnknownOutcomeError(res.status, detail);
    throw new ApiError(res.status, detail);
  }
  return data;
}

/** The API's 404 for "platform admin not configured" carries this exact detail. */
export const NOT_ENABLED_DETAIL = "platform admin not enabled";
const isOff = (e: ApiError) => e.detail === NOT_ENABLED_DETAIL;

export function PlatformProvider({ children }: { children: ReactNode }) {
  const [stored, setStored] = useState<Stored | null>(read);
  const [disabled, setDisabled] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const clear = useCallback((message: string | null) => {
    write(null);
    setStored(null);
    setNotice(message);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    try {
      // Signing in changes nothing a person could do twice, so it fails plainly.
      const init = {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ email, password }),
      };
      const out = (await call("/platform/auth/login", init, { timeoutMs: TIME_LIMIT_MS.write, write: false })) as { access_token: string; expires_at: string | null };
      const s = { token: out.access_token, expiresAt: out.expires_at ?? null };
      write(s);
      setStored(s);
      setNotice(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404 && isOff(err)) setDisabled(true);
      throw err;
    }
  }, []);

  const token = stored?.token ?? null;
  const expiresAt = stored?.expiresAt ?? null;
  // A token that runs out while the page is open is dropped, not kept until the next 401.
  useEffect(() => {
    if (!token || !expiresAt) return;
    const ms = new Date(expiresAt).getTime() - Date.now();
    if (Number.isNaN(ms)) return;
    const id = window.setTimeout(() => clear("Your session has ended. Please sign in again."), Math.max(0, Math.min(ms, 2 ** 31 - 1)));
    return () => window.clearTimeout(id);
  }, [token, expiresAt, clear]);
  const request = useCallback(
    async <T,>(path: string, init: RequestInit, timeoutMs?: number): Promise<T> => {
      if (!token) throw new ApiError(401, "not authenticated");
      try {
        const write = init.method !== undefined;
        const headers = { Accept: "application/json", ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` };
        const limit = timeoutMs ?? (write ? TIME_LIMIT_MS.write : TIME_LIMIT_MS.read);
        return (await call(`/platform${path}`, { ...init, headers }, { timeoutMs: limit, write })) as T;
      } catch (err) {
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          clear("Your session has ended. Please sign in again.");
        } else if (err instanceof ApiError && err.status === 404 && isOff(err)) {
          // Only the server's feature-off answer means "not enabled"; any other 404 is an error.
          clear(null);
          setDisabled(true);
        }
        throw err;
      }
    },
    [token, clear],
  );
  const get = useCallback(<T,>(path: string) => request<T>(path, {}), [request]);
  const send = useCallback(
    <T,>(method: "POST" | "PUT", path: string, body: unknown, opts?: { timeoutMs?: number }) =>
      request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }, opts?.timeoutMs),
    [request],
  );

  const value = useMemo<PlatformValue>(
    () => ({ signedIn: token !== null, disabled, notice, signIn, signOut: () => {
        writeDraft(null); // unsaved text must not wait for the next person; an expired session keeps it
        clear(null);
      }, get, send }),
    [token, disabled, notice, signIn, clear, get, send],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
