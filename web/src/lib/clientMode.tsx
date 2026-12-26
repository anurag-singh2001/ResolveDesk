import { useLocation } from "react-router-dom";

/** Client mode hides developer-facing UI (demo accounts, developer docs, demo controls) for a
 * clean client demo. It is cosmetic only: the server still guards every route exactly as before.
 *
 * Order: `?client=1` / `?client=0` on any URL (remembered in localStorage) → the remembered
 * choice → the build setting `VITE_CLIENT_MODE=1`. Default off. */
export const CLIENT_MODE_KEY = "resolvedesk.clientMode";

export function envClientMode(): boolean {
  return import.meta.env.VITE_CLIENT_MODE === "1";
}

export function resolveClientMode(search: string, env: boolean = envClientMode()): boolean {
  const q = new URLSearchParams(search).get("client");
  const asked = q === "1" || q === "0" ? q : null;
  try {
    // Written during render on purpose: the signed-out redirect to /login drops the query, so
    // the choice has to be stored before that redirect happens. Idempotent.
    if (asked) localStorage.setItem(CLIENT_MODE_KEY, asked);
    const stored = localStorage.getItem(CLIENT_MODE_KEY);
    if (stored === "1" || stored === "0") return stored === "1";
  } catch {
    // Storage blocked (private mode): honour this URL's query, else the build setting.
  }
  return asked ? asked === "1" : env;
}

/** True when client mode is on. Re-reads on every navigation, so `?client=1` works in-app too. */
export function useClientMode(): boolean {
  const { search } = useLocation();
  return resolveClientMode(search);
}

/** Small marker so the owner can tell client mode is on. Shown only when it is. */
export function ClientModeIndicator({ className = "" }: { className?: string }) {
  return (
    <span data-testid="client-mode-indicator" title="Client view: developer tools are hidden. Turn off with ?client=0" className={`inline-flex items-center gap-1.5 text-xs text-muted-foreground ${className}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-brand" aria-hidden="true" />
      Client view
    </span>
  );
}
