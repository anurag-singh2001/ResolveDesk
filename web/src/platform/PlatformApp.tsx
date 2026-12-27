import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { ApiError } from "../api/client";
import { Logo } from "../components/AppShell";
import { ThemeSwitcher } from "../components/theme";
import { OfflineNotice } from "../components/states";
import { Alert, Button, Field, PageHeader, cx, inputClass, useInvalidFocus } from "../components/ui";
import { pageTitle, useDocumentTitle } from "../lib/usePageArrival";
import { AiPage } from "./AiPage";
import { ChannelRequestsPage } from "./ChannelRequestsPage";
import { HealthPage } from "./HealthPage";
import { JobsPage } from "./JobsPage";
import { LabPage } from "./LabPage";
import { LogsPage } from "./LogsPage";
import { ReadsProvider } from "./parts";
import { NOT_ENABLED_DETAIL, PlatformProvider, usePlatform } from "./session";

export const NOT_ENABLED = "The platform portal is not enabled";
const NOT_FOUND = "Page not found";

const NAV = [
  { to: "/platform", label: "Health", end: true },
  { to: "/platform/jobs", label: "Scheduled jobs", end: false },
  { to: "/platform/logs", label: "Logs and alerts", end: false },
  { to: "/platform/ai", label: "AI performance", end: false },
  { to: "/platform/lab", label: "Scenario lab", end: false },
  { to: "/platform/channel-requests", label: "Channel requests", end: false },
];

function NotEnabled() {
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <PageHeader title={NOT_ENABLED} subtitle="This server has no platform admin set up. Nothing here is available until the owner turns it on." />
    </main>
  );
}

function NotFound() {
  return (
    <>
      <PageHeader title={NOT_FOUND} subtitle="That portal page does not exist." />
      <Link to="/platform" className="inline-flex min-h-6 items-center text-sm font-medium text-foreground underline underline-offset-2 transition-colors duration-200 hover:text-brand">
        Go to Health
      </Link>
    </>
  );
}

const LOGIN_ERROR_ID = "platform-login-error";

function PlatformLogin() {
  const { signIn, notice } = usePlatform();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** The server refused this email and password, so both fields are marked. */
  const [wrong, setWrong] = useState(false);
  const [missing, setMissing] = useState<{ email?: string; password?: string }>({});
  const { formRef, focusInvalid } = useInvalidFocus();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setWrong(false);
    const found: typeof missing = {};
    if (!email.trim()) found.email = "Enter your email.";
    else if (!/^[^@\s]+@[^@\s]+$/.test(email.trim())) found.email = "Enter an email address, like name@example.com.";
    if (!password) found.password = "Enter your password.";
    setMissing(found);
    if (found.email || found.password) {
      focusInvalid();
      return;
    }
    setBusy(true);
    try {
      await signIn(email.trim(), password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError("Too many attempts, try again in a few minutes.");
      else if (err instanceof ApiError && err.status === 401) {
        setError("Wrong email or password.");
        setWrong(true);
        focusInvalid();
      } else if (err instanceof ApiError && err.status === 0) setError(err.message);
      else if (!(err instanceof ApiError && err.detail === NOT_ENABLED_DETAIL)) setError("Could not sign in. Please try again.");
      setBusy(false);
    }
  }

  const invalid = wrong ? { "aria-invalid": true, "aria-describedby": LOGIN_ERROR_ID } : {};
  return (
    <main className="mx-auto max-w-sm px-6 py-16">
      <div className="mb-6 text-center"><Logo /></div>
      <h1 className="mb-1 text-center text-2xl font-medium text-foreground">Platform sign in</h1>
      <p className="mb-6 text-center text-sm text-muted-foreground">For the platform owner. This is separate from the business sign in.</p>
      <form ref={formRef} onSubmit={onSubmit} noValidate className="card-chai space-y-4 p-5">
        {(error || notice) && (
          <div id={LOGIN_ERROR_ID}>
            <Alert tone={error ? "danger" : "info"}>{error ?? notice}</Alert>
          </div>
        )}
        <Field label="Email" htmlFor="platform-email" error={missing.email}>
          <input id="platform-email" {...invalid} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Password" htmlFor="platform-password" error={missing.password}>
          <input id="platform-password" {...invalid} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass} />
        </Field>
        <Button type="submit" loading={busy} busyLabel="Signing in…" className="w-full">Sign in</Button>
      </form>
    </main>
  );
}

function Shell() {
  const { signOut } = usePlatform();
  const link = ({ isActive }: { isActive: boolean }) =>
    cx(
      "block whitespace-nowrap rounded-md border px-3 py-2 text-sm font-medium transition-colors duration-200",
      isActive ? "border-card-edge text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
    );
  return (
    <div className="min-h-screen bg-background text-foreground">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-skip-link focus:rounded focus:bg-background focus:px-3 focus:py-2 focus:text-foreground">
        Skip to content
      </a>
      <header className="border-b border-border">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-1 px-2 sm:gap-3 sm:px-12">
          <Logo />
          <span className="hidden text-sm text-muted-foreground min-[405px]:block">Platform</span>
          <div className="ml-auto flex items-center gap-1 sm:gap-3">
            <ThemeSwitcher />
            <Button variant="outline" onClick={signOut} className="h-8 shrink-0 whitespace-nowrap px-3 max-[359px]:!px-1.5">Sign out</Button>
          </div>
        </div>
        <nav aria-label="Platform" className="mx-auto max-w-6xl">
          <ul className="flex gap-1 overflow-x-auto px-3 py-2 sm:px-9 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {NAV.map((n) => (
              <li key={n.to} className="shrink-0"><NavLink to={n.to} end={n.end} className={link}>{n.label}</NavLink></li>
            ))}
          </ul>
        </nav>
      </header>
      <main id="main" className="page-frame mx-auto min-w-0 max-w-6xl px-6 py-6 sm:px-12 sm:py-8">
        <ReadsProvider>
        <Routes>
          <Route path="/platform" element={<HealthPage />} />
          <Route path="/platform/jobs" element={<JobsPage />} />
          <Route path="/platform/logs" element={<LogsPage />} />
          <Route path="/platform/ai" element={<AiPage />} />
          <Route path="/platform/lab" element={<LabPage />} />
          <Route path="/platform/channel-requests" element={<ChannelRequestsPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
        </ReadsProvider>
      </main>
    </div>
  );
}

function Title({ text }: { text: string }) {
  useDocumentTitle(text);
  return null;
}

function Gate() {
  const { signedIn, disabled } = usePlatform();
  const { pathname } = useLocation();
  const view = disabled ? "off" : signedIn ? "in" : "out";
  const shown = useRef(view);
  const box = useRef<HTMLDivElement>(null);
  // Signing in or out swaps the page without a navigation, and the control that had focus is gone.
  useEffect(() => {
    if (shown.current === view) return;
    shown.current = view;
    const heading = box.current?.querySelector("h1");
    if (!heading || (document.activeElement && document.activeElement !== document.body)) return;
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }, [view]);
  const title = { off: "Not enabled · Platform", out: "Sign in · Platform", in: pageTitle(pathname) ?? NOT_FOUND }[view];
  return (
    <div ref={box}>
      {/* Keyed, so that it has the last word after App sets the title for a new address. */}
      <Title key={pathname} text={title} />
      {view === "off" ? <NotEnabled /> : view === "in" ? <Shell /> : <PlatformLogin />}
      <OfflineNotice />
    </div>
  );
}

export function PlatformApp() {
  return (
    <PlatformProvider>
      <Gate />
    </PlatformProvider>
  );
}
