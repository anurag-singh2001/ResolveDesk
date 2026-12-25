import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PendingApproval } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { ApprovalExpiry } from "./ApprovalDetailPage";

const proposal: PendingApproval = {
  proposal_id: "p-1",
  case_id: "c-1",
  category: "late_delivery",
  action: "refund",
  risk: "high",
  amount_paise: 34900,
  order_ref: "O0000077",
  order_total_paise: 69800,
  order_source: "delivery_app",
  approval_valid_minutes: 240,
  reason: "Late by more than the policy threshold.",
  checks: { fair_use_ok: true, refund_cap_ok: true, amount_paise: 34900, refundable_paise: 69800, needs_hq: false },
  eligible: true,
  errors: [],
  created_at: new Date(Date.now() - 60000).toISOString(),
  customer_message: "It came an hour late.",
  location_name: "Main Street",
  citations: [],
};

function setup(decision: { status?: number; body?: unknown } = { body: {} }, caseBody: unknown = { id: "c-1", message: "We are checking your order. A person will confirm the outcome." }) {
  seedSession();
  const mock = mockFetch({
    "GET /me": { body: makeMe("location_manager") },
    "GET /approvals": { body: [proposal] },
    "GET /cases/c-1/timeline": { body: [] },
    "GET /cases/c-1": caseBody === null ? { status: 404, body: { detail: "not found" } } : { body: caseBody },
    "POST /approvals/p-1/decision": decision,
  });
  renderApp("/approvals/p-1");
  return mock;
}

describe("approval card clarity", () => {
  it("shows the channel, the configured validity and what the customer was told", async () => {
    setup();
    await screen.findByText("It came an hour late.");
    expect(screen.getByText("Order channel")).toBeInTheDocument();
    expect(screen.getAllByText(/Own delivery app/).length).toBeGreaterThan(0);
    expect(screen.getByText(/valid for 4 hours once given/)).toBeInTheDocument();
    expect(await screen.findByTestId("customer-told")).toHaveTextContent("A person will confirm the outcome.");
  });

  it("labels every check and fact in plain words, with a title-case fallback", async () => {
    setup();
    const checks = await screen.findByRole("list", { name: "Checks" });
    expect(checks).toHaveTextContent("Customer within the repeat-claim limit");
    expect(checks).toHaveTextContent("Refund Cap Ok");
    expect(checks).not.toHaveTextContent("refund_cap_ok");
    const facts = screen.getByLabelText("Details");
    expect(facts).toHaveTextContent("Still refundable on this order");
    expect(facts).toHaveTextContent("Needs HQ approval");
    expect(facts).not.toHaveTextContent("_");
  });

  it("says Not available when the case status can't be read", async () => {
    setup({ body: {} }, null);
    await screen.findByText("It came an hour late.");
    expect(await screen.findByText("Not available.", { selector: "p" })).toBeInTheDocument();
  });

  it("shows the server's expiry after approving", async () => {
    setup({ body: { proposal_id: "p-1", decision: "approved", expires_at: "2999-01-01T00:00:00Z", execution: "queued" } });
    const user = userEvent.setup();
    await screen.findByText("It came an hour late.");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await user.click(screen.getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByTestId("approval-expiry")).toHaveTextContent(/Approval valid until/);
  });
});

describe("ApprovalExpiry", () => {
  it("shows the expired state honestly", () => {
    render(<ApprovalExpiry expiresAt="2000-01-01T00:00:00Z" />);
    expect(screen.getByTestId("approval-expiry")).toHaveTextContent("Expired, needs a fresh decision.");
  });

  it("shows nothing without a server expiry", () => {
    const { container } = render(<ApprovalExpiry expiresAt={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
