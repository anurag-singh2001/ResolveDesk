import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { HomeDayCount, HomeResponse, HomeYesterdayGroup, NeedsItem, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const measured = (actual: number, label: string): HomeDayCount => ({
  actual,
  usual: { state: "measured", usual_tenths: 100, change_percent_tenths: 200, direction: "up", label },
});
const tooFew = (actual: number): HomeDayCount => ({
  actual,
  usual: { state: "low_sample", usual_tenths: null, change_percent_tenths: null, direction: null, label: "Too few to judge" },
});

function group(id: string | null, name: string, small = false): HomeYesterdayGroup {
  const c = small ? tooFew : (n: number) => measured(n, "+20% vs usual 10");
  return {
    id,
    name,
    orders: c(small ? 6 : 120),
    late: c(small ? 2 : 9),
    complaints: c(small ? 1 : 4),
    refunds: c(small ? 1 : 2),
    late_share: small
      ? { state: "low_sample", numerator: 2, denominator: 6, percent_tenths: null, label: "n=6, too few" }
      : { state: "measured", numerator: 9, denominator: 120, percent_tenths: 75, label: "9 of 120 (7.5%)" },
    baseline_orders: small ? 20 : 480,
  };
}

const week = {
  start: "2026-12-18",
  end: "2026-12-24",
  refunds_count: 3,
  refunds_paise: 104700,
  vouchers_count: 2,
  vouchers_paise: 20000,
  total_paise: 124700,
  deductions: { state: "unknown" as const, paise: null, label: "No payout data yet" },
};

const items: NeedsItem[] = [
  { kind: "privacy_request", id: "dr-1", since: "2026-11-20T10:00:00Z", due_at: "2026-12-20T10:00:00Z", overdue: true, days_left: -5, customer_ref: "CU****42" },
  { kind: "campaign_approval", id: "cmp-1", signal_id: "sig-9", location_name: "Hill Road", since: "2026-12-24T08:00:00Z", due_at: "2026-12-26T08:00:00Z", overdue: false, budget_paise: 500000 },
  { kind: "approval", id: "prop-1", case_id: "case-1", location_name: "Hill Road", since: "2026-12-25T06:00:00Z", due_at: "2026-12-25T10:00:00Z", overdue: false, action: "refund", amount_paise: 34900, order_ref: "OX-0001" },
  { kind: "signal", id: "sig-2", location_name: "Lake View", since: "2026-12-23T00:00:00Z", overdue: false, metric: "repeat_rate", drop_bp: 812 },
];

function home(extra: Partial<HomeResponse> = {}): HomeResponse {
  return {
    as_of: "2026-12-25T09:00:00Z",
    demo_data: true,
    growth_enabled: true,
    needs_you: { items, total: items.length, truncated: false },
    yesterday: {
      date: "2026-12-24",
      timezone: "Asia/Kolkata",
      group_by: "location",
      channel: null,
      channels: ["pos", "pickup_app"],
      baseline_days: ["2026-12-17", "2026-12-10", "2026-12-03", "2026-11-26"],
      late_after_minutes: 15,
      min_sample: 30,
      groups: [group("l-1", "Hill Road"), group("l-2", "Small Lane", true)],
      total: group(null, "Total"),
    },
    money_lost: { channel: null, yesterday: { ...week, start: "2026-12-24", refunds_count: 1, refunds_paise: 34900, vouchers_count: 0, vouchers_paise: 0, total_paise: 34900 }, last_7_days: week },
    fix_this_week: {
      state: "signal",
      signal: {
        id: "sig-2",
        location_id: "l-3",
        location_name: "Lake View",
        metric: "repeat_rate",
        baseline_bp: 3400,
        recent_bp: 2588,
        baseline_n: 400,
        recent_n: 210,
        drop_bp: 812,
        findings: ["Repeat-customer rate fell from 34.0% to 25.9%."],
        hypotheses: ["Service problems may be pushing regulars away."],
        diagnosis_source: "template",
        recent_end: "2026-12-23T00:00:00Z",
      },
    },
    ...extra,
  };
}

const quiet = (): HomeResponse =>
  home({
    needs_you: { items: [], total: 0, truncated: false },
    fix_this_week: { state: "none", signal: null },
  });

function setup(role: Role, body: HomeResponse | ((path: string) => HomeResponse) = home(), growth = true) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role, { growth_enabled: growth }) },
    "GET /approvals": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /home": (call) => ({ body: typeof body === "function" ? body(call.path) : body }),
  });
}

describe("HQ home", () => {
  it.each<Role>(["hq_owner", "franchisee_owner"])("%s lands on the home page and sees it in the side nav", async (role) => {
    setup(role);
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Home", level: 1 })).toBeInTheDocument();
    expect(within(screen.getByTestId("side-nav")).getByRole("link", { name: "Home" })).toBeInTheDocument();
    await screen.findByRole("heading", { name: "Needs you now", level: 2 });
    for (const name of ["Needs you now", "Yesterday", "Money lost", "Fix this week"]) {
      expect(screen.getByRole("heading", { name, level: 2 })).toBeInTheDocument();
    }
  });

  it("keeps location managers on the queue and hides the home from them", async () => {
    const { calls } = setup("location_manager");
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Cases to handle" })).toBeInTheDocument();
    expect(within(screen.getByTestId("side-nav")).queryByRole("link", { name: "Home" })).not.toBeInTheDocument();
    renderApp("/home");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/home")).toBe(false);
  });

  it("links every item to the exact record, most urgent first as the server ranked them", async () => {
    setup("hq_owner");
    renderApp("/home");
    const list = await screen.findAllByTestId("needs-item");
    expect(list.map((li) => li.dataset.kind)).toEqual(["privacy_request", "campaign_approval", "approval", "signal"]);
    const hrefs = list.map((li) => within(li).getByRole("link").getAttribute("href"));
    expect(hrefs).toEqual(["/privacy-requests#request-dr-1", "/growth#signal-sig-9", "/approvals/prop-1", "/growth#signal-sig-2"]);
    expect(within(list[2]).getByText("Decide a refund of ₹349.00 at Hill Road")).toBeInTheDocument();
    expect(within(list[0]).getByText("5 days past our target")).toBeInTheDocument();
    expect(within(screen.getByTestId("fix-signal")).getByRole("link", { name: "Open this signal" })).toHaveAttribute("href", "/growth#signal-sig-2");
  });

  it("says nothing needs you on a quiet day and invents no work", async () => {
    setup("hq_owner", quiet());
    renderApp("/home");
    expect(await screen.findByTestId("needs-quiet")).toHaveTextContent("Nothing needs you right now.");
    expect(screen.queryAllByTestId("needs-item")).toHaveLength(0);
    expect(screen.getByTestId("fix-none")).toHaveTextContent("Nothing to fix this week.");
  });

  it("always shows the counts, with too few to judge only on the comparison", async () => {
    setup("hq_owner");
    renderApp("/home");
    const rows = await screen.findAllByTestId("yesterday-group");
    const small = rows.find((r) => within(r).queryByText("Small Lane"))!;
    const orders = within(small).getByTestId("count-Orders");
    expect(orders).toHaveTextContent("6");
    expect(orders).toHaveTextContent("Too few to judge");
    expect(orders.dataset.usualState).toBe("low_sample");
    expect(within(small).getByText("Share: too few to judge")).toBeInTheDocument();
    const big = rows.find((r) => within(r).queryByText("Hill Road"))!;
    expect(within(big).getByTestId("count-Late orders")).toHaveTextContent("7.5% of orders");
    expect(screen.getByTestId("yesterday-total")).toHaveTextContent("120");
  });

  it("shows money in rupees and deductions as unknown, never ₹0", async () => {
    setup("hq_owner");
    renderApp("/home");
    const weekCol = await screen.findByTestId("money-week");
    expect(weekCol).toHaveTextContent("₹1,047.00");
    expect(weekCol).toHaveTextContent("₹1,247.00");
    for (const d of screen.getAllByTestId("deductions")) {
      expect(d).toHaveTextContent("No payout data yet");
      expect(d).not.toHaveTextContent("₹");
    }
  });

  it("shows the demo label only when the server says the data is demo data", async () => {
    setup("hq_owner", home({ demo_data: false }));
    renderApp("/home");
    await screen.findByTestId("home-needs");
    expect(screen.queryByText("Demo data")).not.toBeInTheDocument();
  });

  it("labels demo data", async () => {
    setup("hq_owner");
    renderApp("/home");
    expect(await screen.findByText("Demo data")).toBeInTheDocument();
  });

  it("drops the growth section when the module is off", async () => {
    setup("hq_owner", home({ growth_enabled: false, fix_this_week: { state: "module_off", signal: null }, needs_you: { items: [items[2]], total: 1, truncated: false } }), false);
    renderApp("/home");
    await screen.findByTestId("home-needs");
    expect(screen.queryByRole("heading", { name: "Fix this week" })).not.toBeInTheDocument();
    expect(screen.getAllByTestId("needs-item")).toHaveLength(1);
  });

  it("filters by channel through the server", async () => {
    const { fn } = setup("hq_owner");
    renderApp("/home");
    const select = await screen.findByTestId("channel-filter");
    expect(within(select).getByRole("option", { name: "In store" })).toBeInTheDocument();
    fireEvent.change(select, { target: { value: "pos" } });
    await waitFor(() => expect(fn.mock.calls.some((args) => String(args[0]).endsWith("/home?channel=pos"))).toBe(true));
  });

  it("says when the list is capped", async () => {
    setup("hq_owner", home({ needs_you: { items, total: 31, truncated: true } }));
    renderApp("/home");
    expect(await screen.findByTestId("needs-more")).toHaveTextContent("Showing the 4 most urgent of 31.");
  });

  it("uses stacked tiles, not a wide table, so it fits a phone", async () => {
    setup("hq_owner");
    const { container } = renderApp("/home");
    await screen.findByTestId("home-yesterday");
    expect(container.querySelector("table")).toBeNull();
    expect(container.innerHTML).not.toMatch(/\bmin-w-\[\d|\bw-\[\d{3,}px\]/);
  });
});

it("marks the page as not updated when a refresh fails", async () => {
  let down = false;
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
    "GET /cases/queue": { body: [] },
    "GET /home": () => (down ? { status: 503 } : { body: home() }),
  });
  renderApp("/");
  await screen.findByRole("heading", { name: "Money lost", level: 2 });
  down = true;
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Money lost", level: 2 })).toBeInTheDocument();
});

it("keeps the other sections when one can't be drawn", async () => {
  setup("hq_owner", { ...home(), money_lost: null as unknown as HomeResponse["money_lost"] });
  vi.spyOn(console, "error").mockImplementation(() => {});
  renderApp("/home");
  expect(await screen.findByText("We couldn't load the money figures.")).toBeInTheDocument();
  expect(screen.getAllByTestId("needs-item")).toHaveLength(4);
  expect(screen.getByTestId("yesterday-total")).toBeInTheDocument();
});

it("takes the channel from the address, keeps the page while another loads, and offers a way back if it fails", async () => {
  const urls: string[] = [];
  let down = false;
  seedSession();
  const { fn } = mockFetch({
    "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
    "GET /cases/queue": { body: [] },
    "GET /home": () => (down ? { status: 503 } : { body: home() }),
  });
  renderApp("/home?channel=pos");
  const select = await screen.findByTestId("channel-filter");
  expect(select).toHaveValue("pos");
  down = true;
  fireEvent.change(select, { target: { value: "pickup_app" } });
  expect(screen.getByTestId("home-money")).toBeInTheDocument(); // no skeleton in between
  expect(await screen.findByText("We couldn't load your home page.")).toBeInTheDocument();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Show all channels" }));
  expect(await screen.findByTestId("home-money")).toBeInTheDocument();
  for (const [url] of fn.mock.calls) if (String(url).includes("/home")) urls.push(String(url).split("/home")[1]);
  expect(urls).toEqual(["?channel=pos", "?channel=pickup_app", ""]);
});
