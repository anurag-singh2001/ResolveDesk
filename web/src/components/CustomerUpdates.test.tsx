import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import type { CustomerUpdate } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const update: CustomerUpdate = {
  case_id: "case-1", transaction_id: "order-1", order_ref: "O0042",
  stage: "confirmed", action: "refund", amount_paise: 21000,
  message: "The provider processed your refund of ₹210.00.",
  updated_at: "2026-12-21T09:00:00Z", update_id: "opaque-1", awaiting_choice: false,
};
const bell = /^Notifications/;

afterEach(() => localStorage.clear());

function mount(getUpdates: () => { status?: number; body?: unknown }, userId = "customer-1") {
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("customer", { user_id: userId }) },
    "GET /customer/updates": getUpdates,
    "GET /cases": { body: [] },
  });
  return renderApp("/cases");
}

it("links to the affected case and marks only the opened update as read", async () => {
  const user = userEvent.setup();
  mount(() => ({ body: [update, { ...update, case_id: "case-2", update_id: "opaque-2", order_ref: "O0043" }] }));
  await user.click(await screen.findByRole("button", { name: /Notifications, 2 unread/ }));
  const panel = screen.getByRole("region", { name: "Notifications" });
  const link = within(panel).getByRole("link", { name: /O0042/ });
  expect(link).toHaveAttribute("href", "/cases/case-1");
  expect(link).toHaveTextContent(update.message);
  await user.click(link);
  expect(await screen.findByRole("button", { name: /Notifications, 1 unread/ })).toHaveAttribute("aria-expanded", "false");
  expect(Object.values(localStorage)).toEqual([JSON.stringify(["opaque-1"])]);
});

it("persists read state only for this account and counts later updates on the same case", async () => {
  const user = userEvent.setup();
  let current = update;
  const response = () => ({ body: [current] });
  const view = mount(response);
  await user.click(await screen.findByRole("button", { name: /Notifications, 1 unread/ }));
  await user.click(screen.getByRole("button", { name: /Mark all as read/ }));
  await user.keyboard("{Escape}");
  expect(screen.getByRole("button", { name: "Notifications" })).toHaveFocus();
  view.unmount();
  const second = mount(response);
  await user.click(await screen.findByRole("button", { name: bell }));
  await screen.findByText(update.message);
  expect(screen.getByRole("button", { name: "Notifications" })).toBeVisible();
  current = { ...update, update_id: "opaque-3" };
  fireEvent.focus(window);
  await screen.findByRole("button", { name: /Notifications, 1 unread/ });
  second.unmount();
  mount(() => ({ body: [update] }), "customer-2");
  expect(await screen.findByRole("button", { name: /Notifications, 1 unread/ })).toBeVisible();
});

it("keeps request failures distinct from a genuinely empty feed", async () => {
  const user = userEvent.setup();
  let failed = true;
  mount(() => failed ? { status: 503 } : { body: [] });
  await user.click(await screen.findByRole("button", { name: bell }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  failed = false;
  await user.click(retry);
  expect(await screen.findByText("No case updates yet.")).toBeVisible();
});

it("never fetches or renders a customer inbox for a staff account", async () => {
  seedSession();
  const { calls } = mockFetch({ "GET /me": { body: makeMe("location_manager") }, "GET /cases": { body: [] } });
  renderApp("/cases");
  await screen.findByRole("button", { name: "Sign out" });
  expect(screen.queryByRole("button", { name: bell })).toBeNull();
  expect(calls.some(c => c.path === "/customer/updates")).toBe(false);
});

it("says so when a later refresh fails, instead of showing old updates as current", async () => {
  const user = userEvent.setup();
  let down = false;
  mount(() => (down ? { status: 503 } : { body: [update] }));
  await user.click(await screen.findByRole("button", { name: /Notifications, 1 unread/ }));
  await screen.findByText(update.message);
  down = true;
  fireEvent.focus(window);
  expect(await screen.findByText(/Couldn’t load updates/)).toBeVisible();
  expect(screen.queryByText(update.message)).toBeNull();
  down = false;
  await user.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText(update.message)).toBeVisible();
});
