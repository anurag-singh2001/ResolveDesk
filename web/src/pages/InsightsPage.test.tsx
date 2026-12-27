import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { OutletInsight, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const row: OutletInsight = {
  location_id: "l-1",
  name: "Main Street",
  cases_opened: 12,
  refunds_confirmed_count: 3,
  refunds_confirmed_paise: 123450,
  vouchers_issued_count: 0,
  vouchers_issued_paise: 0,
  median_decision_minutes: null,
  orders: 200,
  repeat_rate_bp: 3125,
};

function setup(role: Role) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /approvals": { body: [] },
    "GET /orders": { body: [] },
    "GET /insights/outlets": { body: [row] },
  });
}

describe("insights page", () => {
  it.each<Role>(["hq_owner", "franchisee_owner"])("%s sees the nav item and the metrics in rupees", async (role) => {
    setup(role);
    renderApp("/insights");
    const table = await screen.findByRole("table");
    expect(within(screen.getByTestId("side-nav")).getByRole("link", { name: "Insights" })).toBeInTheDocument();
    expect(within(table).getByText("Main Street")).toBeInTheDocument();
    expect(within(table).getByText("₹1,234.50")).toBeInTheDocument();
    expect(within(table).getByText("31.2%")).toBeInTheDocument();
    expect(within(table).getByText("n/a")).toBeInTheDocument(); // no decisions yet
  });

  it("uses the sample floor the server sends, not the client constant", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /approvals": { body: [] },
      "GET /insights/outlets": {
        body: [
          { ...row, location_id: "l-2", name: "Below floor", orders: 40, min_sample: 50 },
          { ...row, location_id: "l-3", name: "Low floor", orders: 12, repeat_rate_bp: 2500, min_sample: 10 },
        ],
      },
    });
    renderApp("/insights");
    const table = await screen.findByRole("table");
    // 40 orders is above the old client constant (30) but below the server's floor of 50.
    expect(within(within(table).getByText("Below floor").closest("tr")!).getByText("Too few cases to judge (n = 40)")).toBeInTheDocument();
    // 12 orders is below 30 but at or above the server's floor of 10, so a rate shows.
    expect(within(within(table).getByText("Low floor").closest("tr")!).getByText("25.0%")).toBeInTheDocument();
  });

  it("falls back to the client constant when the server sends no floor", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /approvals": { body: [] },
      "GET /insights/outlets": { body: [{ ...row, orders: 12 }] },
    });
    renderApp("/insights");
    expect(await within(await screen.findByRole("table")).findByText("Too few cases to judge (n = 12)")).toBeInTheDocument();
  });

  it.each<Role>(["location_manager", "customer"])("%s has no nav item and gets page not found", async (role) => {
    const { calls } = setup(role);
    renderApp("/insights");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Insights" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/insights/outlets")).toBe(false);
  });
});

it("marks the figures as not updated when a refresh fails", async () => {
  let down = false;
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /insights/outlets": () => (down ? { status: 503 } : { body: [row] }),
  });
  renderApp("/insights");
  await screen.findByText("Main Street");
  down = true;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByText("Main Street")).toBeInTheDocument();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByText(/Couldn't update/)).not.toBeInTheDocument());
});

it("says so when there is no outlet, one heading level below the page title", async () => {
  seedSession();
  mockFetch({ "GET /me": { body: makeMe("hq_owner") }, "GET /insights/outlets": { body: [] } });
  renderApp("/insights");
  expect(await screen.findByRole("heading", { name: "No outlets in your scope", level: 2 })).toBeInTheDocument();
});

it("offers Try again when the first load fails, and re-reads", async () => {
  let down = true;
  seedSession();
  mockFetch({ "GET /me": { body: makeMe("hq_owner") }, "GET /insights/outlets": () => (down ? { status: 503 } : { body: [row] }) });
  renderApp("/insights");
  expect(await screen.findByText("We couldn't load the outlet figures.")).toBeInTheDocument();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("table", { name: "Outlet metrics, last 30 days" })).toBeInTheDocument();
});
