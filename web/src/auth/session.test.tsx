import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { App, returnPath } from "../App";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { AuthProvider, SESSION_ENDED } from "./session";

const KEY = "resolvedesk.session";
const BASE = { "GET /orders": { body: [] }, "GET /cases": { body: [] }, "GET /auth/businesses": { body: [{ slug: "acme", name: "Acme Foods" }] } };

function offline(value: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(!value);
}

describe("reloading a signed-in tab", () => {
  it("keeps the session when offline, shows nothing of the business, and recovers on Try again", async () => {
    seedSession();
    offline(true);
    const fetch = vi.fn(async () => Promise.reject(new TypeError("Failed to fetch")));
    vi.stubGlobal("fetch", fetch);
    renderApp("/cases");
    expect(await screen.findByRole("heading", { name: "You're offline", level: 1 })).toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toContain("tok-1");
    expect(screen.queryByText(/Acme/)).toBeNull();
    expect(screen.getAllByText(/offline/i)).toHaveLength(1);
    expect(screen.queryByRole("navigation")).toBeNull();
    // Nothing else was asked for with a session the server has not confirmed.
    expect(fetch).toHaveBeenCalledOnce();

    offline(false);
    mockFetch({ ...BASE, "GET /me": { body: makeMe("customer") } });
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "My cases" })).toBeInTheDocument();
  });

  it("keeps the session on a server error, and stays put when trying again fails too", async () => {
    seedSession();
    const { calls } = mockFetch({ "GET /me": { status: 503 } });
    renderApp("/cases");
    expect(await screen.findByRole("heading", { name: "We can't reach the server" })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(await screen.findByRole("button", { name: "Try again" })).toBeEnabled();
    expect(sessionStorage.getItem(KEY)).toContain("tok-1");
  });

  it("checks again by itself when the connection returns", async () => {
    seedSession();
    mockFetch({ "GET /me": { status: 503 } });
    renderApp("/cases");
    await screen.findByRole("button", { name: "Try again" });
    mockFetch({ ...BASE, "GET /me": { body: makeMe("customer") } });
    fireEvent(window, new Event("online"));
    expect(await screen.findByRole("heading", { name: "My cases" })).toBeInTheDocument();
  });

  it("ends the session on a 401 only", async () => {
    seedSession();
    mockFetch({ ...BASE, "GET /me": { status: 401, body: { detail: "not authenticated" } } });
    renderApp("/cases");
    expect(await screen.findByText(SESSION_ENDED)).toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("drops an answer that arrives after signing out", async () => {
    seedSession();
    mockFetch({ "GET /me": { status: 503 }, ...BASE });
    renderApp("/cases");
    const again = await screen.findByRole("button", { name: "Try again" });
    let answer!: (r: Response) => void;
    vi.stubGlobal("fetch", vi.fn((url: string) =>
      url.endsWith("/me") ? new Promise<Response>((r) => { answer = r; }) : Promise.resolve(new Response("[]"))));
    const user = userEvent.setup();
    await user.click(again);
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await act(async () => answer(new Response(JSON.stringify(makeMe("customer")))));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });
});

it("says it is offline once, over the page that is already open", async () => {
  seedSession();
  mockFetch({ ...BASE, "GET /me": { body: makeMe("customer") } });
  renderApp("/cases");
  await screen.findByRole("heading", { name: "My cases" });
  offline(true);
  act(() => void window.dispatchEvent(new Event("offline")));
  expect(screen.getAllByText(/offline/i)).toHaveLength(1);
  expect(screen.getByRole("heading", { name: "My cases" })).toBeInTheDocument();
});

describe("the way back after signing in", () => {
  function Where() {
    const { pathname, search, hash } = useLocation();
    return <output>{pathname + search + hash}</output>;
  }
  function openAt(path: string) {
    render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /><Where /></AuthProvider></MemoryRouter>);
  }
  async function signIn() {
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getByLabelText("Business")).toHaveValue("acme"));
    await user.type(screen.getByLabelText("Email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), "secret");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
  }
  const routes = { ...BASE, "POST /auth/login": { body: { access_token: "tok-2" } }, "GET /me": { body: makeMe("customer") } };

  it("keeps the query and the section, names the tab and focuses the heading", async () => {
    mockFetch(routes);
    openAt("/cases?status=open");
    await screen.findByRole("heading", { name: "Sign in" });
    expect(document.title).toBe("Sign in · ResolveDesk");
    await signIn();
    await waitFor(() => expect(screen.getByRole("heading", { name: "My cases" })).toHaveFocus());
    expect(document.querySelector("output")).toHaveTextContent("/cases?status=open");
    expect(document.title).toBe("My cases · ResolveDesk");
  });

  it("starts at home after signing out by choice", async () => {
    seedSession();
    mockFetch(routes);
    openAt("/cases?status=open#x");
    await screen.findByRole("heading", { name: "My cases" });
    await userEvent.setup().click(screen.getByRole("button", { name: "Sign out" }));
    await signIn();
    expect(await screen.findByRole("heading", { name: "My orders" })).toBeInTheDocument();
  });

  it("accepts only addresses in this app", () => {
    expect(returnPath({ from: "/growth?x=1#signal-2" })).toBe("/growth?x=1#signal-2");
    expect(returnPath({ from: "/cases/../demo" })).toBe("/demo");
    for (const from of ["//evil.test/a", "/\\evil.test", "/..//evil.test", "/cases/..//evil.test/a", "https://evil.test", "javascript:alert(1)", "cases", "", 7, null]) {
      expect(returnPath({ from })).toBeNull();
    }
    expect(returnPath(null)).toBeNull();
  });
});

describe("an address with no page", () => {
  it.each(["/nowhere", "/queue"])("%s shows a heading and a way home, whatever the reason", async (path) => {
    seedSession();
    mockFetch({ ...BASE, "GET /me": { body: makeMe("customer") } });
    renderApp(path);
    expect(await screen.findByRole("heading", { name: "Page not found", level: 1 })).toBeInTheDocument();
    expect(document.title).toBe("Page not found · ResolveDesk");
    expect(screen.getByRole("link", { name: "Go to your home page" })).toHaveAttribute("href", "/orders");
  });
});
