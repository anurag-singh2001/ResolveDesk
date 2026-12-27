import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Case, Role, StaffRemedyOptions } from "../api/types";
import { NOT_DONE_GUARDED, STILL_UNKNOWN } from "../lib/useAction";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { MOVED_ON } from "./DecideCase";

const escalated: Case = {
  id: "c-1",
  transaction_id: "t-1",
  order_ref: "O0000042",
  category: null,
  stage: "needs_review",
  message: "A person is looking at this.",
  action: null,
  amount_paise: null,
  proposal_id: null,
  created_at: "2026-10-25T10:00:00Z",
};

const uncategorised: StaffRemedyOptions = {
  categories: ["missing_items", "wrong_item"],
  category: null,
  options: [],
  note: "Choose a category first.",
};
const categorised: StaffRemedyOptions = {
  categories: ["missing_items", "wrong_item"],
  category: "missing_items",
  options: [{ action: "refund", min_paise: 1, max_paise: 12000 }],
  note: null,
};

function setup(role: Role, options: { status?: number; body?: unknown }) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /cases/c-1": { body: escalated },
    "GET /cases/c-1/timeline": { body: [] },
    "GET /cases/c-1/staff-remedy-options": options,
    "GET /orders/t-1": { status: 404, body: { detail: "not found" } },
    "POST /cases/c-1/categorise": { body: categorised },
    "POST /cases/c-1/propose": {
      status: 201,
      body: { proposal_id: "p-1", case_id: "c-1", action: "refund", amount_paise: 12050, created: true, status: "awaiting_approval", needs_hq: false },
    },
  });
}

describe("decide this case", () => {
  it("lets staff categorise, then shows the allowed range and proposes in integer paise", async () => {
    const { calls } = setup("location_manager", { body: uncategorised });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Category"), "missing_items");
    // Choosing saves nothing, and offers no remedy for a category that is not saved.
    expect(calls.some((c) => c.path === "/cases/c-1/categorise")).toBe(false);
    expect(screen.queryByLabelText("Amount (₹)")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save category" }));
    expect(await screen.findByText("Category saved: Missing items.")).toBeInTheDocument();
    expect(screen.getByLabelText("Category")).toHaveFocus();
    expect(calls.find((c) => c.path === "/cases/c-1/categorise")?.body).toEqual({ category: "missing_items" });
    expect(await screen.findByText(/Allowed: ₹0\.01 to ₹120\.00/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("Amount (₹)"), "120.50");
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    const panel = within(await screen.findByRole("alertdialog", { name: "Propose refund of ₹120.50?" }));
    expect(panel.getByText(/Nothing is paid before that/)).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(calls.some((c) => c.path === "/cases/c-1/propose")).toBe(false);
    await user.click(panel.getByRole("button", { name: "Yes, propose it" }));
    const sent = await screen.findByText(/Refund of ₹120.50 is awaiting approval by someone else\./);
    expect(sent).toHaveAttribute("role", "status");
    expect(calls.find((c) => c.path === "/cases/c-1/propose")?.body).toEqual({ action: "refund", amount_paise: 12050 });
  });

  it("does not send an amount that is not rupees and paise", async () => {
    const { calls } = setup("location_manager", { body: categorised });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Amount (₹)"), "12.345");
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    expect(await screen.findByText(/Enter the amount in rupees/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/cases/c-1/propose")).toBe(false);
  });

  it("shows the server's reason when a choice is out of rule", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /cases/c-1": { body: escalated },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/staff-remedy-options": { body: categorised },
      "GET /orders/t-1": { status: 404, body: { detail: "not found" } },
      "POST /cases/c-1/propose": { status: 422, body: { detail: "the amount must be between ₹0.01 and ₹120.00" } },
    });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Amount (₹)"), "500");
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    await user.click(screen.getByRole("button", { name: "Yes, propose it" }));
    expect(await screen.findByText(/must be between/)).toBeInTheDocument();
  });

  it("is hidden when the case does not need a person", async () => {
    setup("location_manager", { status: 409, body: { detail: "this case does not need a person to decide it" } });
    renderApp("/cases/c-1");
    await screen.findByText("Case details");
    await waitFor(() => expect(screen.queryByText("Decide this case")).not.toBeInTheDocument());
  });

  it("is never shown to customers", async () => {
    const { calls } = setup("customer", { body: uncategorised });
    renderApp("/cases/c-1");
    await screen.findByText("Case details");
    expect(screen.queryByText("Decide this case")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/staff-remedy-options"))).toBe(false);
  });
});

describe("decide this case when an answer is lost or a read fails", () => {
  /** One server whose state a test can change. */
  function start(options: StaffRemedyOptions | null = categorised) {
    const server = { kase: { ...escalated, stage: "escalated" } as Case, options, optionsDown: false, caseDown: false, lose: true };
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/c-1": () => (server.caseDown ? { status: 503 } : { body: server.kase }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/staff-remedy-options": () =>
        server.optionsDown ? { status: 503 } : server.options ? { body: server.options } : { status: 409, body: { detail: "no person needed" } },
      "GET /orders/t-1": { status: 404, body: { detail: "not found" } },
      "POST /cases/c-1/categorise": () => {
        if (server.lose) throw new TypeError("connection reset");
        return { body: categorised };
      },
      "POST /cases/c-1/propose": () => {
        if (server.lose) throw new TypeError("connection reset");
        return { status: 201, body: { proposal_id: "p-1", case_id: "c-1", action: "refund", amount_paise: 5000, created: true, status: "awaiting_approval", needs_hq: true } };
      },
    });
    renderApp("/cases/c-1");
    return { server, posts: () => calls.filter((c) => c.method === "POST") };
  }
  const user = userEvent.setup();
  async function propose() {
    await user.type(await screen.findByLabelText("Amount (₹)"), "50");
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    await user.click(screen.getByRole("button", { name: "Yes, propose it" }));
  }

  it("sends nothing when the confirm step is cancelled, and returns focus", async () => {
    const { posts } = start();
    await user.type(await screen.findByLabelText("Amount (₹)"), "50");
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Propose for approval" })).toHaveFocus();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("50");
    expect(posts()).toHaveLength(0);
  });

  it("reads the case back and finds its own proposal, without sending twice", async () => {
    const { server, posts } = start();
    await screen.findByLabelText("Amount (₹)");
    server.kase = { ...server.kase, stage: "awaiting_approval", action: "refund", amount_paise: 5000, proposal_id: "p-1", staff_review: { customer_chose: false, proposed_by_me: true, owner_name: null } };
    await propose();
    expect(await screen.findByText(/Refund of ₹50.00 is awaiting approval/)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("offers to send again only when the case shows nothing happened", async () => {
    const { server, posts } = start();
    await propose();
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("50");
    server.lose = false;
    await user.click(screen.getByRole("button", { name: "Propose for approval" }));
    await user.click(screen.getByRole("button", { name: "Yes, propose it" }));
    expect(await screen.findByText(/needs an HQ owner/)).toBeInTheDocument();
    expect(posts()).toHaveLength(2);
  });

  it("stays unknown while the case cannot be read; checking again sends nothing", async () => {
    const { server, posts } = start();
    await screen.findByLabelText("Amount (₹)");
    server.caseDown = true;
    await propose();
    expect(await screen.findByText(STILL_UNKNOWN)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText(STILL_UNKNOWN)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("does not say whose change it was when the case has moved on", async () => {
    const { server, posts } = start();
    await screen.findByLabelText("Amount (₹)");
    server.kase = { ...server.kase, stage: "processing", action: "refund", amount_paise: 5000 };
    server.options = null;
    await propose();
    expect(await screen.findByText(MOVED_ON)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("confirms a category from a read after a lost answer", async () => {
    const { server, posts } = start(uncategorised);
    await user.selectOptions(await screen.findByLabelText("Category"), "missing_items");
    server.options = categorised;
    await user.click(screen.getByRole("button", { name: "Save category" }));
    expect(await screen.findByText("Category saved: Missing items.")).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("says when the choices cannot load, and loads them on Try again", async () => {
    seedSession();
    let down = true;
    mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/c-1": { body: escalated },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/staff-remedy-options": () => (down ? { status: 503 } : { body: categorised }),
    });
    renderApp("/cases/c-1");
    const alert = (await screen.findByText("We couldn't load what you can decide.")).closest("[role=alert]") as HTMLElement;
    down = false;
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Amount (₹)")).toBeInTheDocument();
  });

  it("keeps the typed amount when a re-read of the choices fails", async () => {
    const { server } = start();
    await user.type(await screen.findByLabelText("Amount (₹)"), "50");
    server.optionsDown = true;
    server.kase = { ...server.kase, stage: "received" };
    await act(async () => void window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("50");
  });
});
