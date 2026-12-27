import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PrivacyDryRun, PrivacyQueue, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const queue: PrivacyQueue = {
  target_days: 30,
  truncated: false,
  items: [
    {
      id: "r-1",
      kind: "erasure",
      customer_ref: "C0****42",
      status: "pending_approval",
      stage: "received",
      received_at: "2026-10-01T10:00:00Z",
      target_at: "2026-10-31T10:00:00Z",
      days_left: 4,
      overdue: false,
      deferred_until: null,
      reason_code: null,
      reason: null,
    },
    {
      id: "r-2",
      kind: "erasure",
      customer_ref: "C0****77",
      status: "deferred",
      stage: "deferred",
      received_at: "2026-09-01T10:00:00Z",
      target_at: "2026-10-01T10:00:00Z",
      days_left: -3,
      overdue: true,
      deferred_until: null,
      reason_code: "open_case",
      reason: "You have a case that is still being handled.",
    },
  ],
};

const dry: PrivacyDryRun = {
  request_id: "r-1",
  status: "pending_approval",
  remove: { messages: 3, name: 1, contact_fields: 2, profile_fields: 0, login: 1, marketing_consents: 1 },
  keep: { orders: 5, refund_operations: 1, cases: 2, tickets: 2, proposals: 1, approvals: 1, executions: 1, consent_history: 2, completion_contact: 1 },
  deferred: null,
  payload_hash: "h".repeat(64),
  approval_token: "1.tok",
  expires_at: "2026-10-27T11:00:00Z",
};

function setup(role: Role = "hq_owner", approve: { status?: number; body?: unknown } = { body: {} }) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /data-requests/queue": { body: queue },
    "GET /data-requests/r-1/dry-run": { body: dry },
    "POST /data-requests/r-1/approve": approve,
  });
}

describe("privacy requests queue", () => {
  it("marks and focuses the request a home-page link opened", async () => {
    setup();
    renderApp("/privacy-requests#request-r-2");
    const row = (await screen.findByText("C0****77")).closest("tr")!;
    expect(row).toHaveAttribute("id", "request-r-2");
    await waitFor(() => expect(row).toHaveFocus());
    expect(row.className).toContain("outline");
    expect(screen.getByText("C0****42").closest("tr")!.className).not.toContain("outline");
  });

  it("lists open requests with stage, dates, time left, overdue and why deferred", async () => {
    setup();
    renderApp("/privacy-requests");
    expect(await screen.findByRole("heading", { name: "Privacy requests" })).toBeInTheDocument();
    expect(await screen.findByText("C0****42")).toBeInTheDocument();
    expect(screen.getByText("4 days left")).toBeInTheDocument();
    expect(screen.getByText("3 days late")).toBeInTheDocument();
    expect(screen.getByText("You have a case that is still being handled.")).toBeInTheDocument();
    expect(screen.getByText("Deferred")).toBeInTheDocument();
  });

  it("is not shown to roles other than the HQ owner", async () => {
    setup("location_manager");
    renderApp("/privacy-requests");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });

  it("shows counts, asks to confirm with Cancel focused, and sends the bound approval", async () => {
    const { calls } = setup();
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    expect(await screen.findByText("Will be removed")).toBeInTheDocument();
    expect(screen.getByText("Will be kept")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve erasure" }));
    const dialog = await screen.findByTestId("pq-confirm");
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.click(within(dialog).getByRole("button", { name: /Erase now/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/data-requests/r-1/approve")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ payload_hash: dry.payload_hash, approval_token: dry.approval_token });
  });

  it("rejects only with a chosen reason and after a confirmation", async () => {
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /data-requests/queue": { body: queue },
      "GET /data-requests/r-1/dry-run": { body: dry },
      "POST /data-requests/r-1/reject": { body: { id: "r-1", status: "rejected" } },
    });
    const user = userEvent.setup();
    renderApp("/privacy-requests");
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    const start = await screen.findByRole("button", { name: "Reject…" });
    expect(start).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Reason shown to the customer"), "duplicate");
    await user.click(start);
    expect(calls.some((c) => c.path.endsWith("/reject"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Yes, reject" }));
    await waitFor(() => {
      const sent = calls.find((c) => c.method === "POST" && c.path === "/data-requests/r-1/reject");
      expect(sent?.body).toEqual({ reason: "duplicate" });
    });
  });

  it("says so when the data changed since the review and offers to review again", async () => {
    setup("hq_owner", { status: 409, body: { detail: "the request or the customer's data changed since you reviewed it; review again" } });
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await user.click(await screen.findByRole("button", { name: "Approve erasure" }));
    await user.click(within(await screen.findByTestId("pq-confirm")).getByRole("button", { name: /Erase now/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/changed since you reviewed/);
    expect(screen.getByRole("button", { name: "Review again" })).toBeInTheDocument();
  });

  it("lets the owner approve after reviewing again", async () => {
    let answers = 0;
    const { calls } = setup("hq_owner", (() => (answers++ === 0 ? { status: 409, body: { detail: "review again" } } : { body: { status: "completed" } })) as never);
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    const erase = async () => {
      await user.click(await screen.findByRole("button", { name: "Approve erasure" }));
      await user.click(within(await screen.findByTestId("pq-confirm")).getByRole("button", { name: /Erase now/ }));
    };
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await erase();
    const again = await screen.findByRole("button", { name: "Review again" });
    expect(screen.getByRole("button", { name: "Approve erasure" })).toBeDisabled();
    await user.click(again);
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve erasure" })).toBeEnabled());
    await erase();
    expect(await screen.findByText("Request approved. The listed data was erased.")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
  });

  it("keeps the keyboard on the decision after Escape and after a refusal", async () => {
    setup("hq_owner", { status: 409, body: { detail: "changed" } });
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await user.click(await screen.findByRole("button", { name: "Approve erasure" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Approve erasure" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Approve erasure" }));
    await user.click(screen.getByRole("button", { name: /Erase now/ }));
    expect(await screen.findByRole("button", { name: "Review again" })).toHaveFocus();
  });

  it("allows one decision at a time, and no other review while one is open", async () => {
    const { calls } = setup();
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await user.selectOptions(await screen.findByLabelText("Reason shown to the customer"), "duplicate");
    await user.click(screen.getByRole("button", { name: "Reject…" }));
    expect(screen.getByRole("button", { name: "Approve erasure" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Review" })) expect(b).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Approve erasure" }));
    expect(screen.getByRole("button", { name: "Reject…" })).toBeDisabled();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("claims neither erasure nor failure when the answer is lost and the request is gone", async () => {
    let gone = false;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /data-requests/queue": () => ({ body: gone ? { ...queue, items: [queue.items[1]] } : queue }),
      "GET /data-requests/r-1/dry-run": { body: dry },
      "POST /data-requests/r-1/approve": () => {
        gone = true;
        return { status: 502 };
      },
    });
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await user.click(await screen.findByRole("button", { name: "Approve erasure" }));
    await user.click(within(await screen.findByTestId("pq-confirm")).getByRole("button", { name: /Erase now/ }));
    expect(await screen.findByText(/we can't say whether it was yours that closed it/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("shows the held completion contact and says when the list is cut short", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /data-requests/queue": { body: { ...queue, truncated: true } },
      "GET /data-requests/r-1/dry-run": { body: dry },
    });
    renderApp("/privacy-requests");
    const user = userEvent.setup();
    expect(await screen.findByText(/More are waiting/)).toBeInTheDocument();
    await user.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    expect(await screen.findByText(/held for the completion message/)).toBeInTheDocument();
  });

  it("uses no em dashes", () => {
    expect(JSON.stringify([queue, dry])).not.toContain("—");
  });
});

describe("a failed re-read", () => {
  function failing(path: string, approve: { status?: number; body?: unknown }) {
    const state = { down: false };
    const body = path.endsWith("queue") ? queue : dry;
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /data-requests/queue": { body: queue },
      "GET /data-requests/r-1/dry-run": { body: dry },
      "POST /data-requests/r-1/approve": () => {
        state.down = true;
        return approve;
      },
      [`GET ${path}`]: () => (state.down ? { status: 503 } : { body }),
    });
    renderApp("/privacy-requests");
  }
  async function approve() {
    await userEvent.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    await userEvent.click(await screen.findByRole("button", { name: "Approve erasure" }));
    await userEvent.click(within(await screen.findByTestId("pq-confirm")).getByRole("button", { name: /Erase now/ }));
  }

  it("marks the queue as not updated after an approval", async () => {
    failing("/data-requests/queue", { body: {} });
    await approve();
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  });

  it("marks the review's counts as not updated, and keeps approval blocked", async () => {
    failing("/data-requests/r-1/dry-run", { status: 409, body: { detail: "changed" } });
    await approve();
    await userEvent.click(await screen.findByRole("button", { name: "Review again" }));
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve erasure" })).toBeDisabled();
  });
});
