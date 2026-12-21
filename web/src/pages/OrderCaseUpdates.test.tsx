import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { CustomerUpdate, OrderDetail } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const order: OrderDetail = {
  id: "tx1", external_ref: "ORDER-1", brand_id: null, location_id: null,
  placed_at: "2026-11-01T10:00:00Z", total_paise: 27000, status: "completed",
  promised_at: null, completed_at: null, items: [],
};
const refund: CustomerUpdate = {
  case_id: "case1", transaction_id: order.id, order_ref: order.external_ref,
  stage: "confirmed", action: "refund", amount_paise: 5005,
  updated_at: "2026-11-01T11:00:00Z", update_id: "event1", awaiting_choice: false,
  message: "The payment provider processed your refund.",
};

function setup(updates: CustomerUpdate[], status = 200) {
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("customer") },
    "GET /orders": { body: [order] },
    "GET /orders/tx1": { body: order },
    "GET /customer/updates": { body: updates, status },
  });
  renderApp("/orders");
}

it("links every matching case separately from fulfilment in the list and order detail", async () => {
  const user = userEvent.setup();
  setup([
    refund,
    { ...refund, case_id: "case2", update_id: "event2", stage: "processing", message: "Still processing." },
    { ...refund, case_id: "case3", update_id: "event3", transaction_id: "other", stage: "declined" },
  ]);
  const main = within(await screen.findByRole("main"));
  const orderLink = await main.findByRole("link", { name: /ORDER-1/ });
  expect(orderLink).toHaveTextContent("Completed");
  expect(orderLink.querySelector("a")).toBeNull();
  const confirmed = await main.findByRole("link", { name: /Refund confirmed/ });
  expect(confirmed).toHaveAttribute("href", "/cases/case1");
  expect(confirmed).toHaveTextContent("₹50.05");
  expect(main.getByRole("link", { name: /Refund processing/ })).toHaveAttribute("href", "/cases/case2");
  expect(main.queryByText("Refund declined")).toBeNull();
  await user.click(orderLink);
  const detail = within(await screen.findByRole("main"));
  expect(await detail.findByText(refund.message)).toBeVisible();
  expect(detail.getByRole("link", { name: /Refund confirmed/ })).toHaveAttribute("href", "/cases/case1");
  expect(detail.getAllByText(/View case/)).toHaveLength(2);
});

it.each([
  ["awaiting_approval", true, "refund", "Choose an option"],
  ["awaiting_approval", false, "refund", "Refund awaiting approval"],
  ["declined", false, "refund", "Refund declined"],
  ["escalated", false, "refund", "With our team"],
  ["confirmed", false, "free_item_voucher", "Free item voucher confirmed"],
] as const)("keeps %s, choice=%s, %s distinct from a confirmed refund", async (stage, awaiting_choice, action, label) => {
  setup([{ ...refund, stage, awaiting_choice, action }]);
  const main = within(await screen.findByRole("main"));
  expect(await main.findByText(label)).toBeVisible();
  expect(main.queryByText("Refund confirmed")).toBeNull();
  if (awaiting_choice) expect(main.queryByText("₹50.05")).toBeNull();
});

it("leaves the order accessible when status is unavailable", async () => {
  setup([], 503);
  const main = within(await screen.findByRole("main"));
  expect(await main.findByRole("button", { name: "Retry updates" })).toBeVisible();
  expect(await main.findByRole("link", { name: /ORDER-1/ })).toHaveAttribute("href", "/orders/tx1");
  expect(main.queryByText("Refund confirmed")).toBeNull();
});
