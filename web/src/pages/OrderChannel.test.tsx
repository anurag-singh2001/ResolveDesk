import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Case, Order, OrderDetail } from "../api/types";
import { channelLabel } from "../lib/format";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const appOrder: Order = {
  id: "tx-agg", external_ref: "AGG-001", brand_id: "b-1", location_id: "l-1",
  brand_name: "Zesty Bowls", location_name: "Indiranagar",
  placed_at: "2026-12-24T08:00:00Z", total_paise: 47000, status: "completed",
  source: "swiggy", via_delivery_app: true,
};
const storeOrder: Order = {
  ...appOrder, id: "tx-pos", external_ref: "O0000042", source: "pos", via_delivery_app: false,
};
const oldApiOrder: Order = { ...appOrder, id: "tx-old", external_ref: "O0000007" };
delete oldApiOrder.source;
delete oldApiOrder.via_delivery_app;

const detail: OrderDetail = { ...appOrder, items: [], promised_at: null, completed_at: null };

describe("channelLabel", () => {
  it("names generic sources and shows any other source by its own name", () => {
    expect(channelLabel("pos")).toBe("In store");
    expect(channelLabel("delivery_app")).toBe("Own delivery app");
    expect(channelLabel("zomato")).toBe("Zomato");
    expect(channelLabel(null)).toBeNull();
  });
});

it("shows each order's channel on the customer's order cards, marking delivery apps", async () => {
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("customer") },
    "GET /orders": { body: [appOrder, storeOrder, oldApiOrder] },
    "GET /customer/updates": { body: [] },
  });
  renderApp("/orders");
  const main = within(await screen.findByRole("main"));
  expect(await main.findByRole("link", { name: /AGG-001/ })).toHaveTextContent("Ordered on Swiggy · delivery app");
  expect(main.getByRole("link", { name: /O0000042/ })).toHaveTextContent("In store");
  expect(main.getByRole("link", { name: /O0000042/ })).not.toHaveTextContent("delivery app");
  expect(main.getByRole("link", { name: /O0000007/ })).not.toHaveTextContent("Ordered on");
});

it("shows the channel, and who refunds it, in the order card on the staff case page", async () => {
  const kase: Case = {
    id: "c-1", transaction_id: "tx-agg", order_ref: "AGG-001", category: "late_delivery",
    stage: "escalated", message: "A member of staff is looking at this.", action: null,
    amount_paise: null, proposal_id: null, created_at: "2026-12-24T10:00:00Z",
  };
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("location_manager") },
    "GET /me/preferences": { body: { language: "en" } },
    "GET /cases/c-1": { body: kase },
    "GET /cases/c-1/timeline": { body: [] },
    "GET /cases/c-1/events": { body: [] },
    "GET /orders/tx-agg": { body: detail },
  });
  renderApp("/cases/c-1");
  const channel = await screen.findByText("Channel");
  expect(channel.parentElement).toHaveTextContent("Swiggy (delivery app: Swiggy handles refunds for this order)");
});
