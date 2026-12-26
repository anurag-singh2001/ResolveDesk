import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { Link, MemoryRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pageTitle, usePageArrival, usePageFade } from "./usePageArrival";
import { useHashTarget } from "./useHashTarget";

let height: number;
let scrollTo: ReturnType<typeof vi.fn>;

/** jsdom has no layout: a page of `height` px whose scroll position is clamped like a real one. */
function scrollBy(y: number) {
  const top = Math.max(0, Math.min(y, height - window.innerHeight));
  if (top === window.scrollY) return;
  Object.defineProperty(window, "scrollY", { value: top, configurable: true });
  fireEvent.scroll(window);
}

beforeEach(() => {
  height = 5000;
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  Object.defineProperty(document.documentElement, "scrollHeight", { get: () => height, configurable: true });
  scrollTo = vi.fn((_x: number, y: number) => scrollBy(y));
  vi.stubGlobal("scrollTo", scrollTo);
});
afterEach(() => {
  vi.useRealTimers();
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  Reflect.deleteProperty(document.documentElement, "scrollHeight");
});

let finishLoading: () => void;
let go: ReturnType<typeof useNavigate>;

function Late() {
  const [ready, setReady] = useState(false);
  useEffect(() => { finishLoading = () => setReady(true); }, []);
  return ready ? <h1>Late page</h1> : <p>Loading</p>;
}

function Record() {
  const { pathname } = useLocation();
  const [shown, setShown] = useState<string | null>(null);
  useEffect(() => { setShown(null); const t = setTimeout(() => setShown(pathname), 10); return () => clearTimeout(t); }, [pathname]);
  return shown ? <h1 key={shown}>Record {shown}</h1> : null;
}

function Section() {
  useHashTarget(true);
  return <><h1>Sections</h1><p id="target" tabIndex={-1}>Target</p></>;
}

function Site() {
  usePageArrival();
  go = useNavigate();
  return (
    <>
      <nav><Link to="/list">List</Link><Link to="/late">Late</Link><Link to="/section#target">Section</Link><button>Other</button></nav>
      <Routes>
        <Route path="/" element={<Navigate to="/list" replace />} />
        <Route path="/list" element={<h1>List page</h1>} />
        <Route path="/late" element={<Late />} />
        <Route path="/section" element={<Section />} />
        <Route path="/record/:id" element={<Record />} />
      </Routes>
    </>
  );
}

const open = (...entries: string[]) => render(<MemoryRouter initialEntries={entries}><Site /></MemoryRouter>);
const pause = (ms = 60) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
function follow(name: string) {
  const link = screen.getByRole("link", { name });
  link.focus();
  fireEvent.click(link);
  return link;
}

describe("page titles", () => {
  it("names the kind of page, and nothing for an unknown address", () => {
    expect(pageTitle("/approvals/123")).toBe("Approval");
    expect(pageTitle("/cases", true)).toBe("My cases");
    expect(pageTitle("/cases")).toBe("Cases");
    expect(pageTitle("/growth/calendar/")).toBe("Campaign calendar");
    expect(pageTitle("/platform/jobs")).toBe("Scheduled jobs · Platform");
    expect(pageTitle("/nowhere")).toBeNull();
  });
});

describe("focus on arrival", () => {
  it("moves to the heading of the new page, even when it arrives late", async () => {
    open("/list");
    const link = follow("Late");
    await pause();
    expect(link).toHaveFocus();
    act(() => finishLoading());
    await waitFor(() => expect(screen.getByRole("heading", { name: "Late page" })).toHaveFocus());
  });

  it("leaves focus alone when the person has moved it before the heading arrives", async () => {
    open("/list");
    follow("Late");
    await pause();
    screen.getByRole("button", { name: "Other" }).focus();
    act(() => finishLoading());
    await pause();
    expect(screen.getByRole("button", { name: "Other" })).toHaveFocus();
  });

  it("does nothing on a first load, a redirect during it, or a query change", async () => {
    open("/");
    expect(screen.getByRole("heading", { name: "List page" })).toBeInTheDocument();
    await pause();
    expect(document.body).toHaveFocus();
    const link = screen.getByRole("link", { name: "List" });
    link.focus();
    act(() => go("/list?reason=x"));
    await pause();
    expect(link).toHaveFocus();
  });

  it("follows the heading when one record replaces another on the same page", async () => {
    open("/list");
    act(() => go("/record/1"));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Record /record/1" })).toHaveFocus());
    act(() => go("/record/2"));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Record /record/2" })).toHaveFocus());
  });

  it("ignores the old page's heading that React keeps hidden while a lazy page loads", async () => {
    let load!: (m: { default: () => JSX.Element }) => void;
    const Lazy = lazy(() => new Promise<{ default: () => JSX.Element }>((r) => { load = r; }));
    function LazySite() {
      usePageArrival();
      go = useNavigate();
      return (
        <Suspense fallback={<p>Loading</p>}>
          <Routes>
            <Route element={<Outlet />}>
              <Route path="/a" element={<h1>Old</h1>} />
              <Route path="/b" element={<Lazy />} />
            </Route>
          </Routes>
        </Suspense>
      );
    }
    render(<MemoryRouter initialEntries={["/a"]}><LazySite /></MemoryRouter>);
    act(() => go("/b"));
    await pause();
    expect(document.body).toHaveFocus();
    await act(async () => load({ default: () => <h1>New</h1> }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "New" })).toHaveFocus());
  });
});

describe("scroll on arrival", () => {
  it("opens a new page at the top", () => {
    open("/list");
    act(() => scrollBy(281));
    follow("Late");
    expect(window.scrollY).toBe(0);
  });

  it("leaves the position alone on a query change", () => {
    open("/list");
    act(() => scrollBy(281));
    act(() => go("/list?reason=x", { replace: true }));
    expect(window.scrollY).toBe(281);
  });

  it("goes back to the old position once late content is tall enough", async () => {
    open("/list");
    act(() => scrollBy(1200));
    follow("Late");
    expect(window.scrollY).toBe(0);
    height = 700;
    act(() => go(-1));
    await pause();
    expect(window.scrollY).toBe(0);
    height = 5000;
    await waitFor(() => expect(window.scrollY).toBe(1200));
  });

  it("keeps the position while a placeholder is swapped for the real content", async () => {
    open("/list");
    act(() => scrollBy(1200));
    follow("Late");
    act(() => go(-1));
    expect(window.scrollY).toBe(1200);
    height = 900;
    act(() => scrollBy(1200));
    await pause(120);
    height = 5000;
    await waitFor(() => expect(window.scrollY).toBe(1200));
  });

  it("gives up as soon as the person scrolls", async () => {
    open("/list");
    act(() => scrollBy(1200));
    follow("Late");
    height = 700;
    act(() => go(-1));
    fireEvent.wheel(window);
    height = 5000;
    await pause(150);
    expect(window.scrollY).toBe(0);
  });

  it("gives up when the scrollbar is dragged", async () => {
    open("/list");
    act(() => scrollBy(1200));
    follow("Late");
    act(() => go(-1));
    await pause(120);
    act(() => scrollBy(400));
    await pause(150);
    expect(window.scrollY).toBe(400);
  });

  it("gives up after a short limit", async () => {
    vi.useFakeTimers();
    open("/list");
    act(() => scrollBy(1200));
    follow("Late");
    height = 700;
    act(() => go(-1));
    await act(() => vi.advanceTimersByTimeAsync(5_100));
    height = 5000;
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(window.scrollY).toBe(0);
  });

  it("restores after a reload, but not on a freshly typed address", async () => {
    sessionStorage.setItem("resolvedesk.scroll", JSON.stringify([["default:/list", 900]]));
    const typed = open("/list");
    await pause();
    expect(window.scrollY).toBe(0);
    typed.unmount();
    sessionStorage.setItem("resolvedesk.scroll", JSON.stringify([["default:/list", 900]]));
    // jsdom has no getEntriesByType at all.
    Object.defineProperty(performance, "getEntriesByType", { value: () => [{ type: "reload" }], configurable: true });
    open("/list");
    Reflect.deleteProperty(performance, "getEntriesByType");
    await waitFor(() => expect(window.scrollY).toBe(900));
  });

  it("lets a link to a section go to its section", async () => {
    const into = vi.fn();
    Element.prototype.scrollIntoView = into;
    open("/list");
    act(() => scrollBy(281));
    follow("Section");
    await pause();
    expect(into).toHaveBeenCalledOnce();
    expect(screen.getByText("Target")).toHaveFocus();
    expect(scrollTo).toHaveBeenCalledTimes(1);
    Reflect.deleteProperty(Element.prototype, "scrollIntoView");
  });
});

describe("page fade", () => {
  const animate = vi.fn(() => ({ cancel: () => {} }));
  function Fading({ path }: { path: string }) {
    const ref = useRef<HTMLDivElement>(null);
    usePageFade(ref, path);
    return <div ref={ref}>{path}</div>;
  }
  beforeEach(() => {
    animate.mockClear();
    Object.defineProperty(Element.prototype, "animate", { value: animate, configurable: true });
  });
  afterEach(() => void Reflect.deleteProperty(Element.prototype, "animate"));

  it("fades by opacity for 150 to 300 ms on a new page, with the content already there", () => {
    const { rerender } = render(<Fading path="/a" />);
    expect(animate).not.toHaveBeenCalled();
    rerender(<Fading path="/b" />);
    expect(screen.getByText("/b")).toBeInTheDocument();
    const [frames, options] = animate.mock.calls[0] as unknown as [Keyframe[], { duration: number }];
    expect(frames.flatMap(Object.keys)).toEqual(["opacity", "opacity"]);
    expect(options.duration).toBeGreaterThanOrEqual(150);
    expect(options.duration).toBeLessThanOrEqual(300);
  });

  it("does nothing under reduced motion", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { rerender } = render(<Fading path="/a" />);
    rerender(<Fading path="/b" />);
    expect(animate).not.toHaveBeenCalled();
  });
});
