import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/endpoints";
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

describe("states of the list", () => {
  afterEach(() => vi.restoreAllMocks());

  function start(path: string, role: "location_manager" | "hq_owner" = "location_manager") {
    const server = { queue: { body: [item] } as { status?: number; body?: unknown }, questions: { body: [] } as { status?: number; body?: unknown } };
    seedSession();
    const mock = mockFetch({
      "GET /me": { body: makeMe(role) },
      "GET /cases/queue": () => server.queue,
      "GET /case-question-reviews": () => server.questions,
      "GET /meta/categories": { body: { categories: ["missing_items"], free_text: false } },
    });
    renderApp(path);
    return { server, ...mock };
  }

  it("shows a skeleton while loading, with the filters already there", async () => {
    vi.spyOn(api, "caseQueue").mockReturnValue(new Promise(() => {}));
    start("/queue");
    expect(await screen.findByText("Loading cases…")).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toBeInTheDocument();
    expect(screen.queryByText("No cases awaiting a decision")).toBeNull();
  });

  it("tells nothing waiting from no match, and clears the filters", async () => {
    const { server } = start("/queue?outlet=Elsewhere&sort=newest");
    expect(await screen.findByText("No cases match these filters")).toBeInTheDocument();
    expect(screen.getByLabelText("Outlet")).toHaveValue("Elsewhere");
    await userEvent.click(screen.getAllByRole("button", { name: /Clear/ })[0]);
    expect(await screen.findByText("Needs a manager")).toBeInTheDocument();
    expect(screen.getByLabelText("Sort")).toHaveValue("newest");
    server.queue = { body: [] };
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("No cases awaiting a decision")).toBeInTheDocument();
  });

  it("does not claim an empty queue while the next filter loads", async () => {
    const { server } = start("/queue?reason=awaiting_approval");
    server.queue = { body: [] };
    expect(await screen.findByText(/No cases match these filters|Needs a manager/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await screen.findByText("No cases match these filters");
    vi.spyOn(api, "caseQueue").mockReturnValue(new Promise(() => {}));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "" } });
    expect(await screen.findByText("Loading cases…")).toBeInTheDocument();
    expect(screen.queryByText("No cases awaiting a decision")).toBeNull();
  });

  it("recovers from an error with Try again", async () => {
    const { server } = start("/queue");
    server.queue = { status: 503 }; // before the first read: /me is answered first
    expect(await screen.findByText("We couldn't load the cases.")).toBeInTheDocument();
    server.queue = { body: [item] };
    await userEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(await screen.findByText("Needs a manager")).toBeInTheDocument();
  });

  it("keeps the list when a refresh fails or the connection drops", async () => {
    const { server, fn } = start("/queue");
    await screen.findByText("Needs a manager");
    server.queue = { status: 503 };
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.getByText("Needs a manager")).toBeInTheDocument();
    fn.mockRejectedValue(new TypeError("offline"));
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.getByText("Needs a manager")).toBeInTheDocument();
  });

  it("drops the list when access is lost", async () => {
    const { server } = start("/queue");
    await screen.findByText("Needs a manager");
    server.queue = { status: 403, body: { detail: "forbidden" } };
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("We couldn't load the cases.")).toBeInTheDocument();
    expect(screen.queryByText("Needs a manager")).toBeNull();
    expect(screen.queryByRole("button", { name: /Try again/ })).toBeNull();
  });

  it("the case list and the HQ questions fail separately", async () => {
    const { server } = start("/queue", "hq_owner");
    server.questions = { status: 503 };
    await userEvent.click(await screen.findByRole("button", { name: "Refresh questions" }));
    expect(await screen.findByText("Needs a manager")).toBeInTheDocument();
    expect(await screen.findByText(/Couldn't update|Couldn’t load review requests/)).toBeInTheDocument();
  });

  it("says when the server's limit may hide more cases", async () => {
    const { server } = start("/queue");
    await screen.findByText("Needs a manager");
    server.queue = { body: Array.from({ length: 100 }, (_, i) => ({ ...item, case_id: `c-${i}` })) };
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(/Showing the 100 cases that have waited longest/)).toBeInTheDocument();
  });
});
