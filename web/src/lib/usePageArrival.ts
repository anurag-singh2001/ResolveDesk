import { useEffect, useLayoutEffect, useRef } from "react";
import type { RefObject } from "react";
import { matchPath, useLocation, useNavigationType } from "react-router-dom";
import { focusQuietly } from "./headerClearance";

const PRODUCT = "ResolveDesk";

// Mirrors the route table in App.tsx and the portal's in platform/PlatformApp.tsx. A title names
// the kind of page, never the record: tab titles end up in browser history and screen shares.
const TITLES: [pattern: string, title: string, customerTitle?: string][] = [
  ["/login", "Sign in"],
  ["/orders", "My orders"],
  ["/orders/:orderId", "Order"],
  ["/orders/:orderId/report", "Report a problem"],
  ["/privacy", "Privacy & data"],
  ["/privacy/export", "Your data"],
  ["/privacy-requests", "Privacy requests"],
  ["/queue", "Cases to handle"],
  ["/cases", "Cases", "My cases"],
  ["/cases/:caseId", "Case"],
  ["/approvals", "Cases to handle"],
  ["/approvals/:proposalId", "Approval"],
  ["/home", "Home"],
  ["/insights", "Insights"],
  ["/channels", "Channels"],
  ["/dashboard", "Dashboard"],
  ["/segments", "Segments"],
  ["/growth", "Growth"],
  ["/growth/calendar", "Campaign calendar"],
  ["/growth/brands", "Brand signals"],
  ["/dev", "Demo controls"],
  ["/demo", "Demo controls"],
  ["/policies", "Policies", "Our policies"],
  ["/help", "Help"],
  ["/platform", "Health · Platform"],
  ["/platform/jobs", "Scheduled jobs · Platform"],
  ["/platform/logs", "Logs and alerts · Platform"],
  ["/platform/ai", "AI performance · Platform"],
  ["/platform/lab", "Scenario lab · Platform"],
  ["/platform/channel-requests", "Channel requests · Platform"],
];

const isDocs = (pathname: string) => pathname === "/docs" || pathname.startsWith("/docs/");

/** The page name for an address; null when no page has it. */
export function pageTitle(pathname: string, customer = false): string | null {
  if (isDocs(pathname)) return "Developer docs";
  const found = TITLES.find(([pattern]) => matchPath(pattern, pathname));
  return found ? ((customer && found[2]) || found[1]) : null;
}

/** Sets the browser tab title; null leaves the product name alone. */
export function useDocumentTitle(title: string | null) {
  useEffect(() => {
    document.title = title ? `${title} · ${PRODUCT}` : PRODUCT;
  }, [title]);
}

/** Pages fetch before they show a heading. As long as a read may take (api/client.ts). */
const HEADING_WAIT_MS = 30_000;
/** Going back waits this long for the page to be tall enough, then leaves it where it is: a
 * jump after that would move the page under someone who has started reading. */
const RESTORE_WAIT_MS = 5_000;
const RESTORE_EVERY_MS = 50;
const POSITIONS_KEY = "resolvedesk.scroll";
const POSITIONS_KEPT = 50;

type Stop = () => void;

/** While a lazy page loads, React keeps the page before it in the document, hidden. Its heading
 * must not count. */
function isShown(el: HTMLElement): boolean {
  for (let node: HTMLElement | null = el; node; node = node.parentElement) {
    if (getComputedStyle(node).display === "none") return false;
  }
  return true;
}

function readPositions(): Map<string, number> {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(POSITIONS_KEY) ?? "[]");
    if (Array.isArray(saved)) {
      return new Map(saved.filter((e): e is [string, number] => Array.isArray(e) && typeof e[0] === "string" && typeof e[1] === "number"));
    }
  } catch {
    /* Storage blocked or damaged: positions last until the next reload. */
  }
  return new Map();
}

function writePositions(positions: Map<string, number>) {
  try {
    sessionStorage.setItem(POSITIONS_KEY, JSON.stringify([...positions].slice(-POSITIONS_KEPT)));
  } catch {
    /* As above. */
  }
}

/** The first h1 that is really on screen, made focusable for as long as it has focus. */
function readyHeading(): HTMLElement | null {
  const heading = [...document.querySelectorAll("h1")].find(isShown);
  if (!heading) return null;
  if (!heading.hasAttribute("tabindex")) {
    heading.tabIndex = -1;
    heading.addEventListener("blur", () => heading.removeAttribute("tabindex"), { once: true });
  }
  return heading;
}

/** For a page whose first load failed: "Try again" goes away when it works, so its focus moves to
 * the heading of what loaded. Does nothing if the person has moved on. */
export function useHeadingAfterRetry(state: { loading: boolean; error: unknown }) {
  const failed = useRef(false);
  const { loading } = state;
  const hasError = state.error != null;
  useEffect(() => {
    if (hasError) failed.current = true;
    else if (!loading && failed.current) {
      failed.current = false;
      if (!document.activeElement || document.activeElement === document.body) readyHeading()?.focus();
    }
  }, [loading, hasError]);
}

/** Moves focus to the page's h1 as soon as there is one. Stops for good once the person has
 * moved focus themselves, so a slow page never pulls them away from what they are doing. */
function focusHeading(): Stop {
  const before = document.activeElement;
  let focused: HTMLElement | null = null;

  const look = () => {
    const active = document.activeElement;
    if (focused?.isConnected) {
      if (active !== focused) stop();
      return;
    }
    // Focus is elsewhere than where the navigation left it: the person, or the page, moved it.
    if (active && active !== document.body && (focused || active !== before)) return stop();
    const heading = readyHeading();
    if (!heading) return;
    focused = heading;
    focusQuietly(heading);
  };

  // Watching goes on after the first heading: a page may replace it when its data arrives, and
  // focus would then drop to the start of the page.
  const watch = new MutationObserver(look);
  // One task later: a page that shows another record first clears the old one in its effects.
  const first = window.setTimeout(() => {
    watch.observe(document.body, { childList: true, subtree: true });
    look();
  }, 0);
  const limit = window.setTimeout(() => stop(), HEADING_WAIT_MS);
  function stop() {
    window.clearTimeout(first);
    window.clearTimeout(limit);
    watch.disconnect();
  }
  return stop;
}

const HANDS_ON = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

/** Scrolls back to `top` once the page is tall enough, and holds it there while late content
 * settles. Ends at the time limit or as soon as the person scrolls, clicks or types. */
function restoreScroll(top: number, done: () => void): Stop {
  let height = -1;
  let reached = false;
  const place = () => {
    const now = document.documentElement.scrollHeight;
    const moved = Math.abs(window.scrollY - top) > 1;
    // It was in place, the page did not change, and yet it moved: the scrollbar was dragged.
    if (reached && moved && now === height) return stop();
    height = now;
    if (now - window.innerHeight < top) {
      reached = false;
      return;
    }
    if (moved) window.scrollTo(0, top);
    reached = true;
  };
  const every = window.setInterval(place, RESTORE_EVERY_MS);
  const limit = window.setTimeout(() => stop(), RESTORE_WAIT_MS);
  for (const e of HANDS_ON) window.addEventListener(e, stop, { passive: true, capture: true });
  function stop() {
    window.clearInterval(every);
    window.clearTimeout(limit);
    for (const e of HANDS_ON) window.removeEventListener(e, stop, { capture: true });
    done();
  }
  place();
  return stop;
}

/** True when this document was opened by a reload or by Back from another site, where the
 * browser would normally put the scroll position back itself. */
function reopened(): boolean {
  const entry = performance.getEntriesByType?.("navigation")[0] as PerformanceNavigationTiming | undefined;
  return entry?.type === "reload" || entry?.type === "back_forward";
}

/** What a browser does when you follow a link, for a router that swaps pages in place. Our own
 * because React Router's ScrollRestoration needs a data router. Used once, in App.
 *
 * - A new page starts at the top and focus moves to its h1.
 * - Back and Forward put the scroll position back.
 * - A first load, a query change and a link to a section leave focus alone; a section link is
 *   handled by the page (useHashTarget). */
export function usePageArrival() {
  const location = useLocation();
  const type = useNavigationType();
  const previous = useRef<typeof location | null>(null);
  const positions = useRef<Map<string, number>>();
  positions.current ??= readPositions();
  const entry = useRef("");
  const touched = useRef(false);
  const stopFocus = useRef<Stop | null>(null);
  const stopScroll = useRef<Stop | null>(null);

  useLayoutEffect(() => {
    // Otherwise the browser restores too, at a moment when the page is still empty.
    const native = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    const touch = () => {
      touched.current = true;
    };
    const save = () => writePositions(positions.current!);
    const onScroll = () => {
      // While restoring, the position is on its way back; do not store the steps.
      if (!stopScroll.current) positions.current!.set(entry.current, window.scrollY);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("pagehide", save);
    for (const e of ["pointerdown", "keydown"]) window.addEventListener(e, touch, true);
    return () => {
      window.history.scrollRestoration = native;
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("pagehide", save);
      for (const e of ["pointerdown", "keydown"]) window.removeEventListener(e, touch, true);
      stopFocus.current?.();
      stopScroll.current?.();
      previous.current = null;
    };
  }, []);

  useLayoutEffect(() => {
    const from = previous.current;
    if (from === location) return;
    const lastEntry = entry.current;
    previous.current = location;
    const saved = positions.current!;
    // Entries the router did not make (a typed address, a plain #anchor) all share one key.
    const key = location.key === "default" ? `default:${location.pathname}${location.search}${location.hash}` : location.key;
    const newPage = from === null || from.pathname !== location.pathname;
    entry.current = key;

    // A plain <a href="#main"> also arrives here as POP. The browser has already scrolled.
    const anchor = !newPage && location.key === "default" && location.hash !== "";
    const back = from === null ? reopened() : type === "POP" && !anchor;
    const top = back ? saved.get(key) : undefined;

    if (newPage || top !== undefined) {
      stopScroll.current?.();
      stopScroll.current = null;
    }
    if (from !== null && newPage && !top && window.scrollY !== 0) window.scrollTo(0, 0);
    if (top) {
      let ended = false;
      const stop = restoreScroll(top, () => {
        ended = true;
        stopScroll.current = null;
        // The person took over, or it gave up: from now on this is their position.
        if (entry.current === key) saved.set(key, window.scrollY);
      });
      if (!ended) stopScroll.current = stop;
      // Not tall enough yet: start at the top, not wherever the last page was.
      if (newPage && from !== null && window.scrollY !== top && window.scrollY !== 0) window.scrollTo(0, 0);
    } else if (!stopScroll.current) {
      // Re-inserting keeps the newest entries last, for the limit on what is stored.
      saved.delete(key);
      saved.set(key, window.scrollY);
    } else {
      // The same page got a new entry while its position is still on its way back.
      saved.set(key, saved.get(lastEntry) ?? 0);
    }

    if (!newPage) return;
    stopFocus.current?.();
    stopFocus.current = null;
    // A redirect before the person has done anything is still part of the first load.
    const firstLoad = from === null || (type === "REPLACE" && !touched.current);
    if (firstLoad || location.hash || isDocs(location.pathname)) return;
    stopFocus.current = focusHeading();
  }, [location, type]);
}

/** The shared motion token from index.css, in ms. A build may shorten "200ms" to ".2s". */
function motionBase(): number {
  const raw = getComputedStyle(document.documentElement).getPropertyValue("--motion-base").trim();
  const value = parseFloat(raw);
  return Number.isFinite(value) ? (raw.endsWith("ms") ? value : value * 1000) : 200;
}

/** Opacity only: the content is in place and usable from the first frame. The Web Animations API
 * does not follow the reduced-motion rule in index.css, so this asks for itself.
 * Fades in the content of `ref` when `pathname` changes. Call it inside the Suspense boundary:
 * React then runs it when a lazy page is really shown, not when its spinner is. */
export function usePageFade(ref: RefObject<HTMLElement>, pathname: string) {
  const shown = useRef<string | null>(null);
  useLayoutEffect(() => {
    const first = shown.current === null;
    if (shown.current === pathname) return;
    shown.current = pathname;
    if (first || !ref.current?.animate) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const fade = ref.current.animate([{ opacity: 0 }, { opacity: 1 }], { duration: motionBase(), easing: "ease-out" });
    return () => fade.cancel();
  }, [ref, pathname]);
}
