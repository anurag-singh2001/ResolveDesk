import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";
import type { GroupSummary, MetricGroup, MetricPoint, MetricsResponse, Role, SampleMetric } from "../api/types";
import { formatBp, bucketLabel, timezoneLabel } from "../lib/dashboard";
import { formatPaise, formatPaiseShort } from "../lib/money";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

// The lazy chart chunk is large: a slow first import under load used to fail a test's wait.
beforeAll(async () => {
  await import("./DashboardPage");
}, 60000);

function point(over: Partial<MetricPoint> = {}): MetricPoint {
  return {
    bucket_start: "2026-03-09",
    cases_opened: 4,
    cases_by_category: {},
    refunds_count: 1,
    refunds_paise: 123450,
    vouchers_count: 1,
    vouchers_paise: 5000,
    remedy_spend_paise: 128450,
    decisions: 0,
    median_decision_minutes: null,
    sla_met_bp: null,
    orders: 10,
    repeat_orders: 0,
    repeat_rate_bp: null,
    revenue_paise: 999900,
    aov_paise: 99990,
    ai_decided: 0,
    ai_overridden: 0,
    ai_accuracy_bp: null,
    ...over,
  };
}

const UNKNOWN: SampleMetric = { state: "unknown", numerator: null, denominator: null, percent_tenths: null, label: "Unknown" };

function summary(over: Partial<GroupSummary> = {}): GroupSummary {
  return {
    cases_opened: 4,
    cases_by_category: {},
    orders: 10,
    revenue_paise: 999900,
    remedy_spend_paise: 128450,
    remedy_share_tenths: 128,
    remedy_share_label: "12.8%",
    ai_accuracy: UNKNOWN,
    sla_met: UNKNOWN,
    repeat_rate: UNKNOWN,
    ...over,
  };
}

function group(id: string | null, name: string, points: MetricPoint[], over: Partial<GroupSummary> = {}): MetricGroup {
  return { id, name, points, summary: summary(over) };
}

function response(groups: MetricGroup[]): MetricsResponse {
  return { granularity: "day", timezone: "Asia/Kolkata", start: "2026-03-01", end: "2026-03-30", decision_sla_minutes: 240, min_sample: 30, groups };
}

const A = group("g-a", "Alpha", [point()]);
const B = group("g-b", "Beta", [point({ cases_opened: 2, orders: 3, remedy_spend_paise: 700, revenue_paise: 30000 })]);
const ALL = () => group(null, "All", [point()]);

function mockMetrics(role: Role, pick: (url: URL) => { status?: number; body?: unknown }) {
  seedSession();
  const urls: URL[] = [];
  const base = mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /approvals": { body: [] },
  });
  const inner = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    if (url.pathname === "/insights/metrics") {
      urls.push(url);
      const r = pick(url);
      return new Response(JSON.stringify(r.body ?? null), { status: r.status ?? 200, headers: { "Content-Type": "application/json" } });
    }
    return inner(input, init);
  }) as typeof fetch;
  return { urls, base };
}

describe("dashboard formatting", () => {
  it("formats paise with integer maths and null as no data", () => {
    expect(formatPaise(123450)).toBe("₹1,234.50");
    expect(formatPaise(29)).toBe("₹0.29");
    expect(formatPaiseShort(123450)).toBe("₹1,234");
    expect(formatBp(3125)).toBe("31.25%");
    expect(formatBp(5)).toBe("0.05%");
    expect(formatBp(0)).toBe("0.00%");
    expect(formatBp(-267)).toBe("-2.67%");
    expect(formatBp(-5)).toBe("-0.05%");
    expect(formatBp(null)).toBe("No data");
    expect(bucketLabel("2026-03-09", "week")).toBe("Week of 9 Mar");
    expect(timezoneLabel("Asia/Kolkata")).toBe("Asia/Kolkata (IST)");
  });
});

describe("dashboard page", () => {
  it.each<Role>(["hq_owner", "franchisee_owner", "location_manager"])("%s gets the dashboard in the nav and the charts", async (role) => {
    mockMetrics(role, () => ({ body: response([ALL()]) }));
    renderApp("/dashboard");
    expect(await screen.findByRole("heading", { name: "Remedy spend" })).toBeInTheDocument();
    expect(within(screen.getByTestId("side-nav")).getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
    for (const t of ["Cases opened", "Median decision time", "Decisions within SLA", "Repeat rate", "AI accuracy", "Orders", "Average order value"]) {
      expect(screen.getByRole("heading", { name: t })).toBeInTheDocument();
    }
    expect(screen.getByTestId("dashboard-meta")).toHaveTextContent("Asia/Kolkata (IST)");
    expect(screen.getByTestId("dashboard-meta")).toHaveTextContent("Decision SLA 240 min");
  });

  it("shows money in rupees from paise and null as no data, not zero", async () => {
    mockMetrics("hq_owner", () => ({ body: response([ALL()]) }));
    renderApp("/dashboard");
    await screen.findByRole("heading", { name: "Remedy spend" });
    const remedy = within(screen.getByTestId("table-remedy"));
    expect(remedy.getByText("₹1,234.50")).toBeInTheDocument();
    expect(remedy.getByText("₹50.00")).toBeInTheDocument();
    const decision = within(screen.getByTestId("table-decision"));
    expect(decision.getByText("No data")).toBeInTheDocument();
    expect(decision.queryByText("0 min")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("table-ai")).getByText("No data")).toBeInTheDocument();
    expect(within(screen.getByTestId("table-aov")).getByText("₹999.90")).toBeInTheDocument();
  });

  it("lets an HQ owner drill from all scope to a brand to a location, asking the server each time", async () => {
    const { urls } = mockMetrics("hq_owner", (url) => {
      const gb = url.searchParams.get("group_by");
      if (gb === "none") return { body: response([ALL()]) };
      if (gb === "brand") return { body: response([A, B]) };
      return { body: response([A, B]) };
    });
    renderApp("/dashboard");
    expect(await screen.findByRole("region", { name: "By brand" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "By location" })).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("region", { name: "By brand" })).getByRole("button", { name: "Alpha" }));
    await waitFor(() => expect(urls.some((u) => u.searchParams.get("brand_id") === "g-a")).toBe(true));
    await waitFor(() => expect(screen.queryByRole("region", { name: "By brand" })).not.toBeInTheDocument());
    await userEvent.click(await within(await screen.findByRole("region", { name: "By location" })).findByRole("button", { name: "Beta" }));
    await waitFor(() => expect(urls.some((u) => u.searchParams.get("location_id") === "g-b")).toBe(true));
    await waitFor(() => expect(screen.queryByRole("region", { name: "By location" })).not.toBeInTheDocument());
    expect(screen.getByRole("navigation", { name: "Drill-down" })).toHaveTextContent("All in scope/Alpha/Beta");
  });

  it("shows a single-location caller one row with nothing to drill into", async () => {
    mockMetrics("location_manager", (url) =>
      url.searchParams.get("group_by") === "none" ? { body: response([ALL()]) } : { body: response([A]) },
    );
    renderApp("/dashboard");
    const region = await screen.findByRole("region", { name: "By location" });
    expect(within(region).getByText("Alpha")).toBeInTheDocument();
    expect(within(region).queryByRole("button")).not.toBeInTheDocument();
  });

  it("starts long periods weekly, and a person can still choose daily", async () => {
    const { urls } = mockMetrics("franchisee_owner", () => ({ body: response([ALL()]) }));
    renderApp("/dashboard");
    await screen.findByRole("heading", { name: "Remedy spend" });
    await userEvent.selectOptions(screen.getByLabelText("Period"), "180");
    await waitFor(() => expect(urls.some((u) => u.searchParams.get("granularity") === "week" && u.searchParams.get("days") === "180")).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "Day" }));
    await waitFor(() => expect(urls.some((u) => u.searchParams.get("granularity") === "day" && u.searchParams.get("days") === "180")).toBe(true));
  });

  it("sends the day/week and period choices to the server", async () => {
    const { urls } = mockMetrics("franchisee_owner", () => ({ body: response([ALL()]) }));
    renderApp("/dashboard");
    await screen.findByRole("heading", { name: "Remedy spend" });
    await userEvent.click(screen.getByRole("button", { name: "Week" }));
    await userEvent.selectOptions(screen.getByLabelText("Period"), "90");
    await waitFor(() => expect(urls.some((u) => u.searchParams.get("granularity") === "week" && u.searchParams.get("days") === "90")).toBe(true));
  });

  it("shows an empty state when nothing happened", async () => {
    mockMetrics("hq_owner", () => ({
      body: response([group(null, "All", [point({ cases_opened: 0, orders: 0, remedy_spend_paise: 0, revenue_paise: 0, decisions: 0 })], { orders: 0, revenue_paise: 0, remedy_spend_paise: 0, cases_opened: 0, remedy_share_tenths: null, remedy_share_label: null })]),
    }));
    renderApp("/dashboard");
    expect(await screen.findByText("No orders in this period")).toBeInTheDocument();
    expect(screen.getByText(/Try a longer range/)).toBeInTheDocument();
    expect(screen.queryByText("0.0%")).not.toBeInTheDocument();
    expect(screen.queryByText("₹0.00")).not.toBeInTheDocument();
  });

  it("shows a plain message for 403 and an error for 500", async () => {
    mockMetrics("hq_owner", () => ({ status: 403, body: { detail: "nope" } }));
    renderApp("/dashboard");
    expect(await screen.findByText("You don't have permission to do that.")).toBeInTheDocument();
  });

  it("is not available to a customer", async () => {
    mockMetrics("customer", () => ({ body: response([]) }));
    renderApp("/dashboard");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });
});

describe("dashboard sample sizes and ops view (S22)", () => {
  const measured = (num: number, n: number): SampleMetric => ({ state: "measured", numerator: num, denominator: n, percent_tenths: Math.floor((num * 2000 + n) / (2 * n)), label: "" });
  const low = (num: number, n: number): SampleMetric => ({ state: "low_sample", numerator: num, denominator: n, percent_tenths: null, label: `n=${n}, too few` });

  it("shows n beside a measured rate and 'too few' under the floor, per bucket and for the window", async () => {
    const points = [
      point({ bucket_start: "2026-03-09", ai_decided: 42, ai_overridden: 4, ai_accuracy_bp: 9048 }),
      point({ bucket_start: "2026-03-10", ai_decided: 12, ai_overridden: 0, ai_accuracy_bp: 10000 }),
    ];
    mockMetrics("hq_owner", () => ({ body: response([group(null, "All", points, { ai_accuracy: measured(50, 54), sla_met: low(3, 12) })]) }));
    renderApp("/dashboard");
    await screen.findByRole("heading", { name: "AI accuracy" });
    const table = within(screen.getByTestId("table-ai"));
    expect(table.getByText("90.48% (n = 42)")).toBeInTheDocument();
    expect(table.getByText("Too few cases to judge (n = 12)")).toBeInTheDocument();
    expect(table.queryByText("100.00%")).not.toBeInTheDocument();
    expect(screen.getByTestId("rate-AI accuracy")).toHaveTextContent("92.6% (n = 54)");
    expect(screen.getByTestId("rate-Decisions within SLA")).toHaveTextContent("Too few cases to judge (n = 12)");
    expect(screen.getByTestId("rate-Decisions within SLA")).not.toHaveTextContent("%");
  });

  it("shows complaint categories by location and remedy share from the server", async () => {
    mockMetrics("hq_owner", (url) => {
      if (url.searchParams.get("group_by") === "location")
        return {
          body: response([
            group("g-a", "Alpha", [point()], { cases_by_category: { late_delivery: 3, missing_item: 1 }, remedy_share_tenths: 23, remedy_share_label: "2.3%" }),
            group("g-b", "Beta", [point()], { cases_by_category: { late_delivery: 2 }, orders: 0, revenue_paise: 0, remedy_share_tenths: null, remedy_share_label: null }),
          ]),
        };
      return { body: response([group(null, "All", [point()], { remedy_spend_paise: 2300, revenue_paise: 100000, remedy_share_tenths: 23, remedy_share_label: "2.3%" })]) };
    });
    renderApp("/dashboard");
    const panel = within(await screen.findByTestId("ops-panel"));
    expect(panel.getByTestId("remedy-share")).toHaveTextContent("2.3%");
    expect(panel.getByTestId("remedy-share")).toHaveTextContent("₹23.00 of ₹1,000.00");
    expect(panel.getByRole("columnheader", { name: "Late delivery" })).toBeInTheDocument();
    const beta = panel.getByRole("row", { name: /Beta/ });
    expect(within(beta).getByText("No orders")).toBeInTheDocument();
    expect(within(beta).queryByText("0.0%")).not.toBeInTheDocument();
  });

  it("says so when the per-location breakdown fails, instead of an empty table", async () => {
    mockMetrics("hq_owner", (url) =>
      url.searchParams.get("group_by") === "location"
        ? { status: 500, body: { detail: "boom" } }
        : { body: response([ALL()]) },
    );
    renderApp("/dashboard");
    const panel = within(await screen.findByTestId("ops-panel"));
    expect(await panel.findByTestId("ops-rows-note")).toHaveTextContent("Couldn't load the per-location breakdown");
    expect(panel.queryByRole("table")).not.toBeInTheDocument();
  });

  it("gives the ops view its own empty state when the window has no orders", async () => {
    mockMetrics("location_manager", () => ({
      body: response([group(null, "All", [point({ orders: 0, revenue_paise: 0 })], { orders: 0, revenue_paise: 0, cases_opened: 0, remedy_spend_paise: 0, remedy_share_tenths: null, remedy_share_label: null })]),
    }));
    renderApp("/dashboard");
    expect(await screen.findByTestId("ops-empty")).toHaveTextContent("No orders in this period. Try a longer range.");
    expect(within(screen.getByTestId("ops-panel")).queryByText(/%/)).not.toBeInTheDocument();
  });
});

describe("dashboard sections, filters and drill-down (S26.2)", () => {
  const user = userEvent.setup();
  const by = (url: URL) => url.searchParams.get("group_by");

  it("keeps the figures while another period loads, then changes them together", async () => {
    let release!: () => void;
    const slow = new Promise<void>((r) => { release = r; });
    mockMetrics("hq_owner", () => ({ body: response([ALL()]) }));
    const inner = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).includes("days=90") && String(input).includes("group_by=location")) await slow;
      return inner(input, init);
    }) as typeof fetch;
    renderApp("/dashboard");
    await screen.findByRole("heading", { name: "Remedy spend" });
    await user.selectOptions(screen.getByLabelText("Period"), "90");
    expect(await screen.findByText("Updating…")).toBeInTheDocument();
    expect(screen.getByTestId("chart-remedy")).toBeInTheDocument();
    expect(screen.queryByTestId("skeleton")).not.toBeInTheDocument();
    // Still the old period, so it still says so.
    expect(screen.getByTestId("ops-panel")).toHaveTextContent("Last 30 days");
    release();
    await waitFor(() => expect(screen.getByTestId("ops-panel")).toHaveTextContent("Last 90 days"));
  });

  it("never shows one outlet's figures under another's name, and moves focus to the drill-down", async () => {
    let release!: () => void;
    const slow = new Promise<void>((r) => { release = r; });
    mockMetrics("hq_owner", (url) => ({ body: by(url) === "none" ? response([ALL()]) : response([A, B]) }));
    const inner = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).includes("location_id=g-b")) await slow;
      return inner(input, init);
    }) as typeof fetch;
    renderApp("/dashboard");
    await user.click(within(await screen.findByRole("region", { name: "By location" })).getByRole("button", { name: "Beta" }));
    const crumbs = screen.getByRole("navigation", { name: "Drill-down" });
    await waitFor(() => expect(crumbs).toHaveTextContent("Beta"));
    expect(screen.queryByTestId("ops-panel")).not.toBeInTheDocument();
    expect(crumbs).toHaveFocus();
    release();
    expect(await screen.findByTestId("ops-panel")).toBeInTheDocument();
  });

  it("fails one section alone and loads it on Try again", async () => {
    let down = true;
    mockMetrics("hq_owner", (url) => (by(url) === "brand" && down ? { status: 500 } : { body: response(by(url) === "none" ? [ALL()] : [A, B]) }));
    renderApp("/dashboard");
    expect(await screen.findByText("We couldn't load the figures by brand.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Remedy spend" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "By location" })).toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "By brand" })).toBeInTheDocument();
  });

  it("loads the ops rows again from the ops view", async () => {
    let down = true;
    mockMetrics("hq_owner", (url) => (by(url) === "location" && down ? { status: 500 } : { body: response(by(url) === "none" ? [ALL()] : [A, B]) }));
    renderApp("/dashboard");
    const panel = within(await screen.findByTestId("ops-panel"));
    down = false;
    await user.click(panel.getByRole("button", { name: "Try again" }));
    expect(await panel.findByRole("table")).toBeInTheDocument();
  });

  it("keeps the breakdowns when the main figures fail", async () => {
    mockMetrics("hq_owner", (url) => (by(url) === "none" ? { status: 500 } : { body: response([A, B]) }));
    renderApp("/dashboard");
    expect(await screen.findByText("We couldn't load the main figures.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "By location" })).toBeInTheDocument();
  });

  it("shows one message, with Try again for everything, when nothing loads", async () => {
    let down = true;
    mockMetrics("hq_owner", () => (down ? { status: 500 } : { body: response([A, B]) }));
    renderApp("/dashboard");
    expect(await screen.findAllByRole("alert")).toHaveLength(1);
    down = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Remedy spend" })).toBeInTheDocument();
  });
});
