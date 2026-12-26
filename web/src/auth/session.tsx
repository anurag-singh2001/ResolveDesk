import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ApiError, configureClient } from "../api/client";
import { api } from "../api/endpoints";
import type { Business, Me } from "../api/types";

// Token lives in memory and sessionStorage (never localStorage, per the contract): it survives
// a reload of this tab but not a new tab or a closed browser.
const STORAGE_KEY = "resolvedesk.session";
export const SESSION_ENDED = "Your session has ended. Please sign in again.";

interface Stored {
  token: string;
  expiresAt: string | null;
  tenant: string;
  businessName: string | null;
}

function readStored(): Stored | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Stored;
    if (!s.token) return null;
    if (s.expiresAt && new Date(s.expiresAt).getTime() <= Date.now()) return null;
    return s;
  } catch {
    return null;
  }
}

function writeStored(s: Stored | null) {
  try {
    if (s) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(s));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage blocked: the in-memory token still works for this page */
  }
}

/** "unreachable": this tab has a stored session, but the server has not confirmed it, because
 * GET /me got no usable answer. Nothing of the business may show until it does. */
type Status = "loading" | "signed_out" | "signed_in" | "unreachable";

interface AuthValue {
  status: Status;
  me: Me | null;
  businessName: string;
  /** Shown on the login page after a 401 ("Your session has ended"). */
  notice: string | null;
  /** True after the user signed out themselves: the next sign-in (maybe another person) starts
   * on their home page, not on the page the last user had open. */
  signedOutByUser: boolean;
  signIn: (tenant: string, email: string, password: string, business?: Business) => Promise<void>;
  signOut: () => void;
  /** Ask GET /me again while "unreachable". A read, so it is safe to repeat. */
  retry: () => void;
  /** A retry is on its way. */
  retrying: boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const initial = useRef<Stored | null>(readStored());
  const tokenRef = useRef<string | null>(initial.current?.token ?? null);
  const [stored, setStored] = useState<Stored | null>(initial.current);
  const [me, setMe] = useState<Me | null>(null);
  const [status, setStatus] = useState<Status>(initial.current ? "loading" : "signed_out");
  const [notice, setNotice] = useState<string | null>(null);
  const [signedOutByUser, setSignedOutByUser] = useState(false);

  const [retrying, setRetrying] = useState(false);

  const clear = useCallback((why: string | null, byUser = false) => {
    tokenRef.current = null;
    writeStored(null);
    setStored(null);
    setMe(null);
    setStatus("signed_out");
    setNotice(why);
    setSignedOutByUser(byUser);
    setRetrying(false);
  }, []);

  useEffect(() => {
    configureClient({
      getToken: () => tokenRef.current,
      onUnauthorized: () => {
        if (tokenRef.current) clear(SESSION_ENDED);
      },
    });
  }, [clear]);

  // Restore a session from this tab's storage. Only a 401 ends it (the client reports that to
  // onUnauthorized above). Any other failure says nothing about the session, so keep the token
  // and let the person try again.
  const restoring = useRef(0);
  const restore = useCallback(async () => {
    const token = tokenRef.current;
    if (!token) return;
    const mine = ++restoring.current;
    // Late answers are dropped after a newer attempt, a sign-out or another sign-in.
    const current = () => mine === restoring.current && tokenRef.current === token;
    setRetrying(true);
    try {
      const m = await api.me();
      if (!current()) return;
      setMe(m);
      setStatus("signed_in");
    } catch (err) {
      if (!current()) return;
      if (err instanceof ApiError && err.status === 401) clear(SESSION_ENDED);
      else setStatus("unreachable");
    } finally {
      if (current()) setRetrying(false);
    }
  }, [clear]);
  const retry = useCallback(() => void restore(), [restore]);

  useEffect(() => {
    if (!initial.current) return;
    void restore();
    return () => {
      restoring.current++;
    };
  }, [restore]);

  // Back online: check again without waiting for a click.
  useEffect(() => {
    if (status !== "unreachable") return;
    window.addEventListener("online", retry);
    return () => window.removeEventListener("online", retry);
  }, [status, retry]);

  // End the session at expires_at even if no request is made.
  useEffect(() => {
    if (!stored?.expiresAt) return;
    const ms = new Date(stored.expiresAt).getTime() - Date.now();
    if (ms <= 0) return;
    const t = window.setTimeout(() => clear(SESSION_ENDED), Math.min(ms, 2 ** 31 - 1));
    return () => window.clearTimeout(t);
  }, [stored, clear]);

  const signIn = useCallback(
    async (tenant: string, email: string, password: string, business?: Business) => {
      const res = await api.login(tenant, email, password);
      tokenRef.current = res.access_token;
      try {
        const m = await api.me();
        const s: Stored = {
          token: res.access_token,
          expiresAt: res.expires_at ?? null,
          tenant,
          businessName: m.tenant?.name ?? business?.name ?? null,
        };
        writeStored(s);
        setStored(s);
        setMe(m);
        setNotice(null);
        setSignedOutByUser(false);
        setStatus("signed_in");
      } catch (err) {
        tokenRef.current = null;
        throw err;
      }
    },
    [],
  );

  const signOut = useCallback(() => clear(null, true), [clear]);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      me,
      businessName: me?.tenant?.name ?? stored?.businessName ?? stored?.tenant ?? "",
      notice,
      signedOutByUser,
      signIn,
      signOut,
      retry,
      retrying,
    }),
    [status, me, stored, notice, signedOutByUser, signIn, signOut, retry, retrying],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
