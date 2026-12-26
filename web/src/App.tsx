import { lazy, Suspense, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/session";
import { developerMode } from "./lib/developerMode";
import { useClientMode } from "./lib/clientMode";
import { AppShell } from "./components/AppShell";
import { useOnline } from "./components/states";
import { Button, Loading } from "./components/ui";
import { canOpen, canSeeGrowth, canSeeHome, canSeeInsights, homePath, isStaff } from "./lib/roles";
import { pageTitle, useDocumentTitle, usePageArrival } from "./lib/usePageArrival";
import { LoginPage } from "./pages/LoginPage";

/** Route-level code splitting (S12.4): a page's code (and heavy libraries like the charts)
 * loads when its route opens. The pages export named components, hence the `default` mapping. */
const BrandSignalsPage = lazy(() => import("./pages/BrandSignalsPage").then((m) => ({ default: m.BrandSignalsPage })));
const GrowthPage = lazy(() => import("./pages/GrowthPage").then((m) => ({ default: m.GrowthPage })));
const GrowthCalendarPage = lazy(() => import("./pages/GrowthCalendarPage").then((m) => ({ default: m.GrowthCalendarPage })));
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const SegmentsPage = lazy(() => import("./pages/SegmentsPage").then((m) => ({ default: m.SegmentsPage })));
const HomePage = lazy(() => import("./pages/HomePage").then((m) => ({ default: m.HomePage })));
const ChannelsPage = lazy(() => import("./pages/ChannelsPage").then((m) => ({ default: m.ChannelsPage })));
const InsightsPage = lazy(() => import("./pages/InsightsPage").then((m) => ({ default: m.InsightsPage })));
const ApprovalDetailPage = lazy(() => import("./pages/ApprovalDetailPage").then((m) => ({ default: m.ApprovalDetailPage })));
const CasePage = lazy(() => import("./pages/CasePage").then((m) => ({ default: m.CasePage })));
const CasesPage = lazy(() => import("./pages/CasesPage").then((m) => ({ default: m.CasesPage })));
const DevPage = lazy(() => import("./pages/DevPage").then((m) => ({ default: m.DevPage })));
const HelpPage = lazy(() => import("./pages/HelpPage").then((m) => ({ default: m.HelpPage })));
const QueuePage = lazy(() => import("./pages/QueuePage").then((m) => ({ default: m.QueuePage })));
const OrderDetailPage = lazy(() => import("./pages/OrderDetailPage").then((m) => ({ default: m.OrderDetailPage })));
const OrdersPage = lazy(() => import("./pages/OrdersPage").then((m) => ({ default: m.OrdersPage })));
const PoliciesPage = lazy(() => import("./pages/PoliciesPage").then((m) => ({ default: m.PoliciesPage })));
const PrivacyPage = lazy(() => import("./pages/PrivacyPage").then((m) => ({ default: m.PrivacyPage })));
const PrivacyRequestsPage = lazy(() => import("./pages/PrivacyRequestsPage").then((m) => ({ default: m.PrivacyRequestsPage })));
const ReadableExportPage = lazy(() => import("./pages/ReadableExportPage").then((m) => ({ default: m.ReadableExportPage })));
const ReportProblemPage = lazy(() => import("./pages/ReportProblemPage").then((m) => ({ default: m.ReportProblemPage })));
const PlatformApp = lazy(() => import("./platform/PlatformApp").then((m) => ({ default: m.PlatformApp })));
const DeveloperDocs = import.meta.env.DEV ? lazy(() => import("./developer/DeveloperDocs")) : null;

const NOT_FOUND = "Page not found";

/** Hides screens a role has no use for. Access itself is enforced by the API on every call. */
function Only({ when, children }: { when: boolean; children: ReactNode }) {
  return when ? <>{children}</> : <NotFound />;
}

function NotFound() {
  const { me } = useAuth();
  return (
    <div className="card-chai px-6 py-14 text-center">
      <h1 className="text-2xl font-medium tracking-tight text-foreground sm:text-3xl">{NOT_FOUND}</h1>
      <p className="mt-1.5 text-sm text-muted-foreground">The page you're looking for doesn't exist or isn't available to you.</p>
      <Link to={homePath(me?.role ?? "")} className="mt-4 inline-flex min-h-6 items-center text-sm font-medium text-foreground underline underline-offset-2 transition-colors duration-200 hover:text-brand">
        Go to your home page
      </Link>
    </div>
  );
}

/** A stored session the server has not confirmed yet: no name, no business, no data. */
function Unreachable() {
  const { retry, retrying, signOut } = useAuth();
  const offline = !useOnline();
  return (
    <main id="main" className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-2xl font-medium tracking-tight text-foreground sm:text-3xl">{offline ? "You're offline" : "We can't reach the server"}</h1>
      <p role="status" className="mt-1.5 text-sm text-muted-foreground">
        {retrying
          ? "Checking your sign-in…"
          : offline
            ? "We couldn't check your sign-in. We'll try again when you're back online. You don't need to sign in again for now."
            : "We couldn't check your sign-in. You don't need to sign in again for now. Try again in a moment."}
      </p>
      <div className="mt-6 flex flex-wrap gap-3">
        <Button onClick={retry} loading={retrying}>Try again</Button>
        <Button variant="outline" onClick={signOut}>Sign out</Button>
      </div>
    </main>
  );
}

function Title({ text }: { text: string | null }) {
  useDocumentTitle(text);
  return null;
}

/** The page to return to after signing in, from the state a redirect left; null unless it is an
 * address in this app. Normalised, so what `canOpen` checks is what the router opens. */
export function returnPath(state: unknown): string | null {
  const from = (state as { from?: unknown } | null)?.from;
  if (typeof from !== "string" || !from.startsWith("/")) return null;
  try {
    // "//host" and "/\host" are other sites to a browser.
    const url = new URL(from, window.location.origin);
    // "/..//host" only becomes "//host" once it is resolved.
    if (url.origin !== window.location.origin || url.pathname.startsWith("//")) return null;
    return url.pathname + url.search + url.hash;
  } catch {
    return null;
  }
}

/** The platform portal is its own area with its own sign-in: it never waits for, or shares, a
 * business session. */
export function App() {
  const { pathname } = useLocation();
  // Reads ?client=1 / ?client=0 before any redirect drops the query (cosmetic only).
  useClientMode();
  usePageArrival();
  if (developerMode && DeveloperDocs && (pathname === "/docs" || pathname.startsWith("/docs/"))) {
    return <Suspense fallback={<Loading />}><Title text={pageTitle(pathname)} /><DeveloperDocs /></Suspense>;
  }
  if (pathname === "/platform" || pathname.startsWith("/platform/")) {
    return (
      <Suspense fallback={<Loading />}>
        <Title text={pageTitle(pathname) ?? NOT_FOUND} />
        <PlatformApp />
      </Suspense>
    );
  }
  return <TenantApp />;
}

function TenantApp() {
  const { status, me, signedOutByUser } = useAuth();
  const location = useLocation();
  const { pathname } = location;
  // "/" and a signed-in "/login" only redirect. canOpen mirrors the routes below, so a page this
  // role has no access to gets the same title as one that does not exist.
  const redirects = pathname === "/" || pathname === "/login";
  useDocumentTitle(
    !me || redirects
      ? pageTitle(pathname)
      : (canOpen(pathname, me.role, me.growth_enabled) ? pageTitle(pathname, me.role === "customer") : null) ?? NOT_FOUND,
  );

  if (status === "loading") return <Loading label="Signing you in…" />;
  if (status === "unreachable") return <Unreachable />;

  if (status === "signed_out" || !me) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {/* Come back to a deep link or an expired session's page; not to the page someone left
            when they signed out. */}
        <Route path="*" element={<Navigate to="/login" replace state={signedOutByUser ? null : { from: pathname + location.search + location.hash }} />} />
      </Routes>
    );
  }

  const customer = me.role === "customer";
  const staff = isStaff(me.role);
  const from = returnPath(location.state);
  // Return to the earlier page only if this person's role can open it; otherwise their home.
  const back = from && canOpen(from, me.role, me.growth_enabled) ? from : homePath(me.role);
  // Keyed by person: when someone else signs in on this tab, every page and its in-memory data
  // is rebuilt from scratch, so nothing fetched for the previous user can show.
  const person = JSON.stringify([me.tenant?.slug, me.user_id]);

  return (
    <Routes key={person}>
      <Route path="/login" element={<Navigate to={back} replace />} />
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={homePath(me.role)} replace />} />
        <Route path="/orders" element={<Only when={customer}><OrdersPage /></Only>} />
        <Route path="/orders/:orderId" element={<Only when={customer}><OrderDetailPage /></Only>} />
        <Route path="/orders/:orderId/report" element={<Only when={customer}><ReportProblemPage /></Only>} />
        <Route path="/privacy" element={<Only when={customer}><PrivacyPage /></Only>} />
        <Route path="/privacy/export" element={<Only when={customer}><ReadableExportPage /></Only>} />
        <Route path="/privacy-requests" element={<Only when={me.role === "hq_owner"}><PrivacyRequestsPage /></Only>} />
        <Route path="/queue" element={<Only when={staff}><QueuePage /></Only>} />
        <Route path="/cases" element={<CasesPage />} />
        <Route path="/cases/:caseId" element={<CasePage />} />
        <Route path="/approvals" element={<Only when={staff}><Navigate to="/queue?reason=awaiting_approval" replace /></Only>} />
        <Route path="/approvals/:proposalId" element={<Only when={staff}><ApprovalDetailPage /></Only>} />
        <Route path="/home" element={<Only when={canSeeHome(me.role)}><HomePage /></Only>} />
        <Route path="/insights" element={<Only when={canSeeInsights(me.role)}><InsightsPage /></Only>} />
        <Route path="/channels" element={<Only when={canSeeInsights(me.role)}><ChannelsPage /></Only>} />
        <Route path="/dashboard" element={<Only when={staff}><DashboardPage /></Only>} />
        <Route path="/segments" element={<Only when={staff}><SegmentsPage /></Only>} />
        <Route path="/growth/calendar" element={<Only when={canSeeGrowth(me.role, me.growth_enabled)}><GrowthCalendarPage /></Only>} />
        <Route path="/growth" element={<Only when={canSeeGrowth(me.role, me.growth_enabled)}><GrowthPage /></Only>} />
        <Route path="/growth/brands" element={<Only when={me.role === "hq_owner" && canSeeGrowth(me.role, me.growth_enabled)}><BrandSignalsPage /></Only>} />
        <Route path="/dev" element={<Navigate to="/demo" replace />} />
        <Route path="/demo" element={<Only when={me.role === "hq_owner"}><DevPage /></Only>} />
        <Route path="/policies" element={<PoliciesPage />} />
        <Route path="/help" element={<HelpPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
