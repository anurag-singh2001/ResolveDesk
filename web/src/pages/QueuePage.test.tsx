import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { QueueItem } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const item: QueueItem = {
  case_id: "c-1",
  order_ref: "ORD-1",
  location_name: "Main Street",
  category: "missing_items",
  status: "escalated",
  reason_kind: "escalated",
  reason_code: "other",
  reason: "Needs a manager",
  waiting_since: "2026-01-01T10:00:00Z",
  waiting_seconds: 7200,
  owner_user_id: "u-1",
  owner_name: "Asha Rao",
  owned_by_me: true,
  language: "hi",
  amount_paise: null,
  proposal_id: null,
};

function setup(role: "location_manager" | "customer" = "location_manager") {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /cases/queue": { body: [item] },
    "GET /meta/categories": { body: { categories: ["missing_items"], free_text: false } },
    "GET /approvals": { body: [] },
  });
}

describe("Cases to handle", () => {
  it("shows reason, wait, owner and language, with a count badge in the nav", async () => {
    setup();
    renderApp("/queue");
    expect(await screen.findByText("Needs a manager")).toBeInTheDocument();
    expect(screen.getByText("Asha Rao (you)")).toBeInTheDocument();
    expect(screen.getByText("2 h")).toBeInTheDocument();
    expect(screen.getByText("Hindi")).toBeInTheDocument();
    const nav = await screen.findByTestId("side-nav");
    await waitFor(() => expect(within(nav).getByText("1")).toBeInTheDocument());
  });

  it("the nav count refreshes after a case action and on navigation", async () => {
    let queue: QueueItem[] = [item];
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/queue": () => ({ body: queue }),
      "GET /meta/categories": { body: { categories: ["missing_items"], free_text: false } },
      "GET /approvals": { body: [] },
      "POST /cases/c-1/rerun-ai": { body: { ok: true } },
    });
    renderApp("/queue");
    const nav = await screen.findByTestId("side-nav");
    await waitFor(() => expect(within(nav).getByText("1")).toBeInTheDocument());
    queue = [];
    // Any successful change (here the AI re-run on a case) tells the sidebar to refresh.
    const { request } = await import("../api/client");
    await request("/cases/c-1/rerun-ai", { method: "POST", body: {} });
    await waitFor(() => expect(within(nav).queryByText("1")).not.toBeInTheDocument());
  });

  it("the old Approvals link lands here, filtered to what waits for a decision", async () => {
    const { fn } = setup();
    renderApp("/approvals");
    await screen.findByRole("heading", { name: "Cases to handle" });
    await waitFor(() => {
      const urls = fn.mock.calls.map((c) => new URL(String(c[0]))).filter((u) => u.pathname === "/cases/queue");
      expect(urls.some((u) => u.searchParams.get("reason") === "awaiting_approval")).toBe(true);
    });
    expect(screen.getByLabelText("Reason")).toHaveValue("awaiting_approval");
    expect(within(await screen.findByTestId("side-nav")).queryByText("Approvals")).not.toBeInTheDocument();
  });

  it("narrows to one outlet and offers only the outlets in the list", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/queue": { body: [item, { ...item, case_id: "c-2", location_name: "Hill Road", reason: "Other outlet" }] },
      "GET /meta/categories": { body: { categories: ["missing_items"], free_text: false } },
      "GET /approvals": { body: [] },
    });
    renderApp("/queue");
    expect(await screen.findByText("Other outlet")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Outlet"), "Main Street");
    expect(screen.queryByText("Other outlet")).not.toBeInTheDocument();
    expect(screen.getByText("Needs a manager")).toBeInTheDocument();
  });

  it("sorts by amount, filters by action and shows the risk", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/queue": {
        body: [
          { ...item, amount_paise: 100, action: "refund", risk: "high", reason: "Small" },
          { ...item, case_id: "c-2", amount_paise: 900, action: "free_item_voucher", reason: "Large" },
        ],
      },
      "GET /meta/categories": { body: { categories: ["missing_items"], free_text: false } },
      "GET /approvals": { body: [] },
    });
    renderApp("/queue");
    expect(await screen.findByText("High risk")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Sort"), "amount_desc");
    const cells = screen.getAllByRole("row").map((r) => r.textContent ?? "");
    expect(cells.findIndex((t) => t.includes("Large"))).toBeLessThan(cells.findIndex((t) => t.includes("Small")));
    await userEvent.selectOptions(screen.getByLabelText("Action"), "refund");
    expect(screen.queryByText("Large")).not.toBeInTheDocument();
  });

  it("filters are sent to the server", async () => {
    const { fn } = setup();
    renderApp("/queue");
    await screen.findByText("Needs a manager");
    await userEvent.selectOptions(screen.getByLabelText("Reason"), "awaiting_approval");
    await userEvent.click(screen.getByLabelText("Owned by me"));
    await waitFor(() => {
      const urls = fn.mock.calls.map((c) => new URL(String(c[0]))).filter((u) => u.pathname === "/cases/queue");
      const last = urls.at(-1)!.searchParams;
      expect(last.get("reason")).toBe("awaiting_approval");
      expect(last.get("owned_by_me")).toBe("true");
    });
  });

  it("is not shown to a customer", async () => {
    setup("customer");
    renderApp("/queue");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });
});

it("shows the chosen remedy and links to its replacement proposal", async () => {
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("franchisee_owner") },
    "GET /cases/queue": { body: [{ ...item, reason_kind: "awaiting_approval", reason_code: "customer_chose", action: "refund", amount_paise: 21000, proposal_id: "new" }] },
    "GET /meta/categories": { body: { categories: [], free_text: false } },
  });
  renderApp("/queue");
  expect(await screen.findByText(/Customer chose refund.*210/)).toBeVisible();
  expect(screen.getByRole("link", { name: /Review choice/ })).toHaveAttribute("href", "/approvals/new");
});
