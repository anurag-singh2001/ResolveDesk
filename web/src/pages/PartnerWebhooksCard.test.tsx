import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PartnerEvent, PartnerSendResult } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { reasonText, resultLine } from "./PartnerWebhooksCard";

// Made-up sources only: the real catalogue lives in the vertical packs.
const zero = { timeout_rate: 0, transient_error_rate: 0, accept_then_timeout_rate: 0, error_rate: 0, processing_rate: 0, settle_after_polls: 2, delay_ms: 0, seed: 0 };
const endpoints = [
  { endpoint_id: "e-1", source_key: "alpha_app", label: "Alpha App", location_name: "North kitchen", secret: "s3cret-never-shown" },
  { endpoint_id: "e-2", source_key: "beta_app", label: "Beta App", location_name: "North kitchen", secret: "s3cret-never-shown" },
];

const ev = (over: Partial<PartnerEvent> = {}): PartnerEvent => ({
  received_at: "2026-12-26T10:00:00Z",
  source_key: "alpha_app",
  type: "order.placed",
  event_id: "evt-1",
  order_ref: "SIM-1001",
  status: "applied",
  reason: null,
  ...over,
});

const sent = (status: PartnerSendResult["result"]["status"], http_status = 200, reason?: string): PartnerSendResult => ({
  sent: { event_id: "evt-9", type: "order.placed", order_ref: "SIM-1001" },
  result: reason ? { status, reason } : { status },
  http_status,
});

function setup(extra: Parameters<typeof mockFetch>[0] = {}) {
  seedSession();
  const mock = mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /approvals": { body: [] },
    "GET /admin/chaos": { body: { payment: zero } },
    "GET /admin/clock": { body: { now: "2026-12-26T10:00:00Z", offset_seconds: 0 } },
    "GET /admin/partner-endpoints": { body: endpoints },
    "GET /admin/partner-events": { body: [] },
    ...extra,
  });
  renderApp("/demo");
  return mock;
}

const card = async () => screen.findByRole("region", { name: "Partner webhooks (simulated)" });

describe("partner webhooks (simulated) card", () => {
  it("says plainly that it is simulated and never shows the signing secret", async () => {
    setup();
    const c = await card();
    expect(within(c).getByText("Simulated")).toBeInTheDocument();
    expect(within(c).getByText(/Simulated, not a live connection/)).toBeInTheDocument();
    expect(await within(c).findByRole("option", { name: "Alpha App (North kitchen)" })).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain("s3cret-never-shown");
    expect(document.body.textContent).not.toMatch(/\bConnected\b/);
  });

  it("sends a scenario for the picked source, shows the result and refreshes the log", async () => {
    let log: PartnerEvent[] = [];
    const { calls } = setup({
      "GET /admin/partner-events": () => ({ body: log }),
      "POST /admin/partner-sim/send": () => {
        log = [ev({ source_key: "beta_app", event_id: "evt-9" })];
        return { body: sent("applied") };
      },
    });
    const c = await card();
    await userEvent.selectOptions(await within(c).findByLabelText("Source"), "beta_app");
    await userEvent.click(within(c).getByRole("button", { name: "New order" }));
    expect(await within(c).findByTestId("partner-result")).toHaveTextContent("New order: Signature verified. Event applied.");
    const post = calls.find((x) => x.method === "POST" && x.path === "/admin/partner-sim/send");
    expect(post?.body).toEqual({ source_key: "beta_app", scenario: "new_order" });
    const logList = await within(c).findByRole("list", { name: "Partner event log" });
    expect(within(logList).getByText("Applied")).toBeInTheDocument();
    expect(within(logList).getByText("Beta App")).toBeInTheDocument();
    expect(calls.filter((x) => x.path === "/admin/partner-events").length).toBeGreaterThanOrEqual(2);
  });

  it("shows duplicate and rejected sends in plain words", async () => {
    const answers = [sent("duplicate"), sent("rejected", 401)];
    setup({ "POST /admin/partner-sim/send": () => ({ body: answers.shift() }) });
    const c = await card();
    await userEvent.click(await within(c).findByRole("button", { name: "Send the last event again" }));
    await userEvent.click(within(c).getByRole("button", { name: "Bad signature" }));
    const lines = await within(c).findAllByTestId("partner-result");
    expect(lines).toHaveLength(2);
    expect(lines[0]).toHaveTextContent("Bad signature: Rejected: the signature check failed, so nothing was saved.");
    expect(lines[1]).toHaveTextContent("Send the last event again: Signature verified. Duplicate event: already received, nothing changed.");
  });

  it("lists every scenario from the contract", async () => {
    setup();
    const group = await screen.findByRole("group", { name: "Scenarios" });
    expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "New order",
      "Late delivery",
      "On-time delivery",
      "Cancel order",
      "Complaint",
      "Send the last event again",
      "Bad signature",
    ]);
  });

  it("opens an applied order from the log and shows it is in the product", async () => {
    const order = { id: "o-1", external_ref: "SIM-1001", brand_id: null, location_id: null, location_name: "North kitchen", placed_at: "2026-12-26T09:00:00Z", total_paise: 45000, status: "delivered", source: "alpha_app", via_delivery_app: true };
    setup({
      "GET /admin/partner-events": { body: [ev(), ev({ event_id: "evt-2", status: "duplicate" }), ev({ event_id: "evt-3", status: "rejected", order_ref: null, reason: "bad_signature" })] },
      "GET /orders": { body: [{ ...order, id: "o-0", external_ref: "OTHER" }, order] },
      "GET /orders/o-1": { body: { ...order, items: [], promised_at: "2026-12-26T09:30:00Z", completed_at: "2026-12-26T10:20:00Z" } },
    });
    const c = await card();
    const links = await within(c).findAllByRole("button", { name: "View order SIM-1001" });
    expect(links).toHaveLength(1); // only the applied row
    expect(within(c).getByText(/the signature did not match/)).toBeInTheDocument();
    await userEvent.click(links[0]);
    const panel = await within(c).findByTestId("partner-order");
    expect(panel).toHaveTextContent("Order SIM-1001 is in ResolveDesk");
    expect(panel).toHaveTextContent("₹450");
    expect(panel).toHaveTextContent("Refunds for this order stay in the partner app.");
  });

  it("opens the order straight from its id when the log carries one", async () => {
    const order = { id: "o-7", external_ref: "SIM-7", brand_id: null, location_id: null, placed_at: "2026-12-26T09:00:00Z", total_paise: 12000, status: "placed", items: [], promised_at: null, completed_at: null };
    const { calls } = setup({
      "GET /admin/partner-events": { body: [ev({ type: "complaint.raised", status: "duplicate", order_ref: "SIM-7", order_id: "o-7" }), ev({ event_id: "evt-x", status: "ignored", order_ref: "SIM-404", order_id: null, reason: "unknown_order" })] },
      "GET /orders/o-7": { body: order },
    });
    const c = await card();
    expect(within(c).queryByRole("button", { name: "View order SIM-404" })).toBeNull();
    await userEvent.click(await within(c).findByRole("button", { name: "View order SIM-7" }));
    expect(await within(c).findByTestId("partner-order")).toHaveTextContent("Order SIM-7 is in ResolveDesk");
    expect(calls.some((x) => x.path === "/orders")).toBe(false);
  });

  it("shows rejected and invalid rows without an empty event part", async () => {
    setup({
      "GET /admin/partner-events": {
        body: [
          ev({ type: null, event_id: null, order_ref: null, status: "rejected", reason: "bad_signature" }),
          ev({ type: null, event_id: null, order_ref: null, status: "invalid", reason: "schema", received_at: "2026-12-26T09:59:00Z" }),
        ],
      },
    });
    const c = await card();
    const log = await within(c).findByRole("list", { name: "Partner event log" });
    await within(log).findByText(/the signature did not match/);
    const rows = within(log).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    for (const row of rows) {
      expect(row.textContent).not.toMatch(/event\s*(·|$)/);
      expect(row.textContent).not.toContain("null");
      expect(row.textContent).not.toMatch(/·\s*event\b/);
    }
  });

  it("hides itself when the server has no simulator (404)", async () => {
    setup({ "GET /admin/partner-endpoints": { status: 404, body: { detail: "not found" } } });
    expect(await screen.findByRole("heading", { name: "Simulated clock" })).toBeInTheDocument();
    expect(screen.queryByText("Partner webhooks (simulated)")).toBeNull();
  });

  it("explains how to add a test endpoint when there is none", async () => {
    setup({ "GET /admin/partner-endpoints": { body: [] } });
    expect(await screen.findByTestId("partner-no-endpoints")).toHaveTextContent("No test endpoints yet");
    expect(screen.queryByRole("group", { name: "Scenarios" })).toBeNull();
  });

  it("fits a phone: no fixed widths, buttons wrap", async () => {
    setup();
    const group = await screen.findByRole("group", { name: "Scenarios" });
    expect(group.className).toContain("flex-wrap");
    const c = await card();
    expect(c.innerHTML).not.toMatch(/\bw-\[\d{3,}px\]|min-w-\[\d{3,}px\]|\bw-(64|72|80|96)\b/);
  });

  it("names reason codes in plain words", () => {
    expect(reasonText("stale_timestamp")).toBe("the timestamp was too old");
    expect(reasonText("unknown_customer")).toBe("unknown customer");
    expect(resultLine(sent("ignored", 200, "unknown_order"))).toBe(
      "Signature verified. Event ignored: no open order from this partner to update. Send a New order first.",
    );
    expect(resultLine(sent("ignored", 200, "already_delivered"))).toBe("Signature verified. Event ignored: already delivered.");
    expect(resultLine(sent("invalid", 200))).toMatch(/did not match the expected format, so nothing was saved/);
  });
});

it("says the event log is not updated when the re-read after sending fails", async () => {
  let down = false;
  setup({
    "GET /admin/partner-events": () => (down ? { status: 503 } : { body: [ev()] }),
    "POST /admin/partner-sim/send": () => {
      down = true;
      return { body: sent("applied") };
    },
  });
  const c = await card();
  await within(c).findByRole("list", { name: "Partner event log" });
  await userEvent.click(within(c).getByRole("button", { name: "New order" }));
  expect(await within(c).findByText(/Couldn't update/)).toBeInTheDocument();
  expect(within(c).getByRole("list", { name: "Partner event log" })).toBeInTheDocument();
});
