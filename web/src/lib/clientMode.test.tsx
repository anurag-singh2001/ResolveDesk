import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { CLIENT_MODE_KEY, resolveClientMode } from "./clientMode";

const businesses = [{ slug: "acme", name: "Acme Foods", vertical: "cloud_kitchen" }];
const demoAccounts = [{ tenant: "acme", email: "mgr@acme.co", name: "Ravi", role: "location_manager", password: "demo-pass" }];
const zero = { timeout_rate: 0, transient_error_rate: 0, accept_then_timeout_rate: 0, error_rate: 0, processing_rate: 0, settle_after_polls: 2, delay_ms: 0, seed: 0 };

function signedOut() {
  return mockFetch({
    "GET /auth/businesses": { body: businesses },
    "GET /auth/demo-accounts": { body: demoAccounts },
  });
}

function signedInHq() {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /approvals": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /admin/chaos": { body: { payment: zero } },
  });
}

beforeEach(() => localStorage.removeItem(CLIENT_MODE_KEY));
afterEach(() => {
  localStorage.removeItem(CLIENT_MODE_KEY);
  vi.unstubAllEnvs();
});

describe("resolveClientMode", () => {
  it("is off by default and follows the build setting", () => {
    expect(resolveClientMode("", false)).toBe(false);
    expect(resolveClientMode("", true)).toBe(true);
  });

  it("?client=1 turns it on and is remembered; ?client=0 turns it off", () => {
    expect(resolveClientMode("?client=1", false)).toBe(true);
    expect(localStorage.getItem(CLIENT_MODE_KEY)).toBe("1");
    expect(resolveClientMode("", false)).toBe(true); // remembered on later pages
    expect(resolveClientMode("?client=0", true)).toBe(false); // the runtime choice beats the build
    expect(resolveClientMode("", true)).toBe(false);
  });

  it("ignores other values", () => {
    expect(resolveClientMode("?client=yes", false)).toBe(false);
    expect(localStorage.getItem(CLIENT_MODE_KEY)).toBeNull();
  });
});

describe("client mode on the sign-in page", () => {
  it("off: shows the demo accounts panel and the developer docs link, no indicator", async () => {
    signedOut();
    renderApp("/login");
    expect(await screen.findByRole("complementary", { name: "Demo accounts" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Developer docs" })).toBeInTheDocument();
    expect(screen.queryByTestId("client-mode-indicator")).not.toBeInTheDocument();
  });

  it("on via ?client=1: hides demo accounts and developer docs, shows the indicator", async () => {
    const { calls } = signedOut();
    renderApp("/login?client=1");
    expect(await screen.findByTestId("client-mode-indicator")).toHaveTextContent("Client view");
    await waitFor(() => expect(calls.some((c) => c.path === "/auth/demo-accounts")).toBe(true));
    await waitFor(() => expect(screen.getByLabelText("Business")).toBeEnabled());
    expect(screen.queryByText("Demo accounts")).not.toBeInTheDocument();
    expect(screen.queryByText("Dev only")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Developer docs" })).not.toBeInTheDocument();
  });

  it("survives the signed-out redirect that drops the query", async () => {
    signedOut();
    renderApp("/queue?client=1");
    expect(await screen.findByTestId("client-mode-indicator")).toBeInTheDocument();
    expect(localStorage.getItem(CLIENT_MODE_KEY)).toBe("1");
  });

  it("on via the build setting VITE_CLIENT_MODE=1", async () => {
    vi.stubEnv("VITE_CLIENT_MODE", "1");
    signedOut();
    renderApp("/login");
    expect(await screen.findByTestId("client-mode-indicator")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Business")).toBeEnabled());
    expect(screen.queryByText("Demo accounts")).not.toBeInTheDocument();
  });

  it("?client=0 turns it back off", async () => {
    localStorage.setItem(CLIENT_MODE_KEY, "1");
    signedOut();
    renderApp("/login?client=0");
    expect(await screen.findByRole("complementary", { name: "Demo accounts" })).toBeInTheDocument();
    expect(screen.queryByTestId("client-mode-indicator")).not.toBeInTheDocument();
  });
});

describe("client mode in the signed-in shell", () => {
  it("off: demo controls stay in the nav and there is no indicator", async () => {
    signedInHq();
    renderApp("/approvals");
    expect(await within(await screen.findByTestId("side-nav")).findByText("Demo controls")).toBeInTheDocument();
    expect(screen.queryByTestId("client-mode-indicator")).not.toBeInTheDocument();
  });

  it("on: demo controls leave the nav and the footer shows the indicator", async () => {
    const { calls } = signedInHq();
    renderApp("/approvals?client=1");
    const nav = await screen.findByTestId("side-nav");
    await waitFor(() => expect(calls.some((c) => c.path === "/admin/chaos")).toBe(true));
    expect(within(nav).queryByText("Demo controls")).not.toBeInTheDocument();
    expect(within(screen.getByRole("contentinfo")).getByTestId("client-mode-indicator")).toBeInTheDocument();
  });

  it("on: the demo controls page hides its developer docs link", async () => {
    signedInHq();
    renderApp("/demo?client=1");
    expect(await screen.findByRole("heading", { name: "Demo controls" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Developer docs" })).not.toBeInTheDocument();
  });
});
