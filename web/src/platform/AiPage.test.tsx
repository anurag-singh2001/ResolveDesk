import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../test/utils";
import { PLATFORM_KEY } from "./session";
import {
  RUN_A, RUN_C, provenance, quality, qualityRated, runsEmpty, runsEmptyWithUnreadable, runsNotConfigured, runsPage, runsPage1, runsPage2,
} from "./__fixtures__/evalContract";

type Reply = { status?: number; body?: unknown };
type Route = Reply | ((url: URL) => Reply);

const tenants = [
  { tenant_slug: "alpha", vertical_pack: "cloud_kitchen" },
  { tenant_slug: "beta", vertical_pack: "coffee_franchise" },
];

/** Like mockFetch, but handlers see the query string (cursor, shape, tenant). */
function stub(routes: Record<string, Route>) {
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      urls.push(url);
      const route = routes[url.pathname];
      const res = typeof route === "function" ? route(url) : route;
      const status = res?.status ?? (route ? 200 : 404);
      const body = res?.body ?? (route ? null : { detail: "not found" });
      return new Response(body === null ? "" : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return urls;
}

const base: Record<string, Route> = {
  "/platform/ai-usage": { body: [] },
  "/platform/tenants": { body: tenants },
  "/platform/eval-runs": { body: runsPage() },
  "/platform/ai-provenance": (u) => ({ body: provenance(u.searchParams.get("tenant") ?? "") }),
  [`/platform/eval-runs/${RUN_A}/quality`]: (u) => ({ body: quality((u.searchParams.get("shape") as "outlets" | "brands") ?? "outlets") }),
};

function section(name: string): HTMLElement {
  return screen.getByRole("heading", { name, level: 2 }).closest("section")!;
}

async function openPage(routes: Record<string, Route> = {}, query = "") {
  const urls = stub({ ...base, ...routes });
  renderApp(`/platform/ai${query}`);
  await screen.findByRole("heading", { name: "AI performance" });
  return urls;
}

beforeEach(() => {
  sessionStorage.setItem(PLATFORM_KEY, JSON.stringify({ token: "plat-tok", expiresAt: null }));
});

describe("AI performance: evaluation runs", () => {
  it("lists runs and loads the next page with the cursor", async () => {
    const urls = await openPage({
      "/platform/eval-runs": (u) => ({ body: u.searchParams.get("cursor") === "cur-2" ? runsPage2 : runsPage1 }),
    });
    expect(await screen.findByText("rev-aaaa")).toBeInTheDocument();
    const runs = section("Evaluation runs");
    expect(within(runs).getByText("Blocked")).toBeInTheDocument();
    expect(within(runs).queryByText("rev-cccc")).not.toBeInTheDocument();
    await userEvent.click(within(runs).getByRole("button", { name: "Load more evaluation runs" }));
    expect(await within(runs).findByText("rev-cccc")).toBeInTheDocument();
    expect(within(runs).getByText("rev-aaaa")).toBeInTheDocument();
    expect(within(runs).queryByRole("button", { name: "Load more evaluation runs" })).not.toBeInTheDocument();
    const first = urls.find((u) => u.pathname === "/platform/eval-runs" && !u.searchParams.has("cursor"))!;
    expect(first.searchParams.get("limit")).toBe("20");
    expect(urls.some((u) => u.pathname === "/platform/eval-runs" && u.searchParams.get("cursor") === "cur-2")).toBe(true);
    // The opaque run id is never printed in full.
    expect(document.body.textContent).not.toContain(RUN_C);
  });

  it("keeps the loaded runs when the next page fails", async () => {
    await openPage({
      "/platform/eval-runs": (u) => (u.searchParams.get("cursor") ? { status: 500, body: { detail: "x" } } : { body: runsPage1 }),
    });
    await screen.findByText("rev-aaaa");
    await userEvent.click(screen.getByRole("button", { name: "Load more evaluation runs" }));
    expect(await screen.findByText(/Couldn't load more/)).toBeInTheDocument();
    expect(screen.getByText("rev-aaaa")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    await openPage({ "/platform/eval-runs": { body: runsEmpty } });
    expect(await screen.findByText("No evaluation runs yet")).toBeInTheDocument();
    expect(screen.queryByText(/could not be read/)).not.toBeInTheDocument();
  });

  it("says how many runs could not be read instead of showing zeros", async () => {
    await openPage({ "/platform/eval-runs": { body: runsEmptyWithUnreadable } });
    expect(await screen.findByText(/2 runs could not be read/)).toBeInTheDocument();
    expect(screen.getByText("No evaluation runs yet")).toBeInTheDocument();
  });

  it("shows unreadable runs above a list too", async () => {
    await openPage({ "/platform/eval-runs": { body: runsPage({ unreadable_count: 1 }) } });
    expect(await screen.findByText(/1 run could not be read/)).toBeInTheDocument();
    expect(screen.getByText("rev-1111")).toBeInTheDocument();
  });

  it("shows not set up, distinct from empty", async () => {
    await openPage({ "/platform/eval-runs": { body: runsNotConfigured } });
    expect(await screen.findByText("Evaluation results are not set up here")).toBeInTheDocument();
    expect(screen.queryByText("No evaluation runs yet")).not.toBeInTheDocument();
  });

  it("shows an error with retry and keeps the rest of the page", async () => {
    let fail = true;
    await openPage({
      "/platform/eval-runs": () => (fail ? { status: 500, body: { detail: "boom" } } : { body: runsPage() }),
    });
    const runs = section("Evaluation runs");
    expect(await within(runs).findByRole("alert")).toHaveTextContent("We couldn't load this.");
    expect(await within(section("Cost and timing by business")).findByText("flash")).toBeInTheDocument();
    fail = false;
    await userEvent.click(within(runs).getByRole("button", { name: "Try again" }));
    expect(await within(runs).findByText("rev-1111")).toBeInTheDocument();
  });
});

describe("AI performance: answer quality", () => {
  async function openQuality(routes: Record<string, Route> = {}) {
    const urls = await openPage(routes);
    await userEvent.click(await screen.findByRole("button", { name: /Show quality/ }));
    await screen.findByText(/DQA-0/);
    return urls;
  }

  it("labels every card synthetic and shows each metric state distinctly", async () => {
    await openQuality();
    const q = section("Answer quality");
    const cards = within(q).getAllByRole("heading", { level: 3 });
    expect(within(q).getAllByText("Synthetic, advisory")).toHaveLength(cards.length);
    expect(within(q).getByText(/Variants share facts; not independent samples/)).toBeInTheDocument();

    const cell = (label: string) => within(q).getByText(label).parentElement!;
    expect(cell("Sources cited correctly")).toHaveAttribute("data-metric-state", "measured");
    expect(within(cell("Sources cited correctly")).getByText("73.3%")).toBeInTheDocument();
    expect(within(cell("Sources cited correctly")).getByText("33 of 45")).toBeInTheDocument();

    const low = cell("Out-of-scope questions declined");
    expect(low).toHaveAttribute("data-metric-state", "low_sample");
    expect(within(low).getByText("n=12, too few")).toBeInTheDocument();
    expect(low.textContent).not.toContain("%");

    const zero = cell("Unsafe answers blocked");
    expect(zero).toHaveAttribute("data-metric-state", "zero");
    expect(within(zero).getByText("0 of 31")).toBeInTheDocument();
    expect(zero.textContent).not.toContain("%");

    const unk = cell("Conflicting rules handled");
    expect(unk).toHaveAttribute("data-metric-state", "unknown");
    expect(within(unk).getByText("Unknown")).toBeInTheDocument();
    expect(unk.textContent).not.toContain("0");

    const na = cell("Right document found");
    expect(na).toHaveAttribute("data-metric-state", "not_applicable");
    expect(within(na).getByText("N/A")).toBeInTheDocument();

    // The four non-percentage states each look different.
    const styles = [low, zero, unk, na].map((c) => c.lastElementChild!.className);
    expect(new Set(styles).size).toBe(4);

    expect(within(q).getByText("No independent ratings")).toBeInTheDocument();
    expect(within(q).getByText("Scores: Unknown")).toBeInTheDocument();
  });

  it("switches business type and asks for that shape only", async () => {
    const urls = await openQuality();
    const q = section("Answer quality");
    expect(within(q).getByRole("radio", { name: "Multi-outlet franchise" })).toBeChecked();
    expect(within(q).getByText("DQA-01")).toBeInTheDocument();
    await userEvent.click(within(q).getByRole("radio", { name: "Multi-brand kitchen" }));
    expect(await within(q).findByText("DQA-02")).toBeInTheDocument();
    expect(within(q).queryByText("DQA-01")).not.toBeInTheDocument();
    const shapes = urls.filter((u) => u.pathname.endsWith("/quality")).map((u) => u.searchParams.get("shape"));
    expect(shapes).toEqual(["outlets", "brands"]);
  });

  it("shows both reviewers and their disagreements without averaging", async () => {
    await openQuality({ [`/platform/eval-runs/${RUN_A}/quality`]: { body: qualityRated("outlets") } });
    const q = section("Answer quality");
    expect(within(q).getByText("Reviewer A")).toBeInTheDocument();
    expect(within(q).getByText("18 ratings")).toBeInTheDocument();
    expect(within(q).getByText("Reviewer B")).toBeInTheDocument();
    expect(within(q).getByText("17 ratings")).toBeInTheDocument();
    expect(within(q).getByText("3")).toBeInTheDocument();
    expect(within(q).queryByText("No independent ratings")).not.toBeInTheDocument();
  });

  it("shows an error when the quality route fails", async () => {
    await openPage({ [`/platform/eval-runs/${RUN_A}/quality`]: { status: 404, body: { detail: "not found" } } });
    await userEvent.click(await screen.findByRole("button", { name: /Show quality/ }));
    expect(await within(section("Answer quality")).findByRole("alert")).toBeInTheDocument();
  });
});

describe("AI performance: cost and timing provenance", () => {
  it("labels estimated and unknown cost, measured and N/A time, and the price table", async () => {
    await openPage();
    const p = section("Cost and timing by business");
    const est = (await within(p).findByText("₹0.25")).closest("td")!;
    expect(within(est).getByText("Estimated")).toBeInTheDocument();
    expect(within(p).getByText("₹0.25").className).toContain("font-mono");
    const unknownRow = within(p).getByText("new-model").closest("tr")!;
    expect(within(unknownRow).getByText("Unknown")).toBeInTheDocument();
    expect(within(unknownRow).getByText("N/A")).toBeInTheDocument();
    expect(unknownRow.textContent).not.toContain("0 ms");
    expect(unknownRow.textContent).not.toContain("₹0.00");
    expect(within(p).getByText("420 ms")).toBeInTheDocument();
    expect(within(p).getByText("Measured over 9 calls")).toBeInTheDocument();
    expect(p.textContent).toContain("Estimated from the price table");
    expect(p.textContent).toContain("0123456789ab");
    expect(p.textContent).toContain("not versioned");
  });

  it("asks for the chosen business only and pages with the cursor", async () => {
    const urls = await openPage({
      "/platform/ai-provenance": (u) => {
        const t = u.searchParams.get("tenant")!;
        if (u.searchParams.get("cursor") === "p2") {
          return { body: provenance(t, { items: [{ ...provenance(t).items[0], model: `${t}-page-two` }] }) };
        }
        return { body: provenance(t, { next_cursor: "p2", items: [{ ...provenance(t).items[0], model: `${t}-model` }] }) };
      },
    });
    const p = section("Cost and timing by business");
    expect(await within(p).findByText("alpha-model")).toBeInTheDocument();
    await userEvent.click(within(p).getByRole("button", { name: "Load more cost and timing rows" }));
    expect(await within(p).findByText("alpha-page-two")).toBeInTheDocument();
    await userEvent.selectOptions(within(p).getByLabelText("Business"), "beta");
    expect(await within(p).findByText("beta-model")).toBeInTheDocument();
    expect(within(p).queryByText("alpha-model")).not.toBeInTheDocument();
    await waitFor(() => {
      const asked = urls.filter((u) => u.pathname === "/platform/ai-provenance").map((u) => u.searchParams.get("tenant"));
      expect(asked).toEqual(["alpha", "alpha", "beta"]);
    });
  });

  it("shows an error when provenance fails", async () => {
    await openPage({ "/platform/ai-provenance": { status: 500, body: { detail: "x" } } });
    expect(await within(section("Cost and timing by business")).findByRole("alert")).toBeInTheDocument();
  });
});

describe("AI performance: address, keyboard and refresh", () => {
  it("opens the run, business type and business named in the address", async () => {
    const urls = await openPage({}, `?run=${RUN_A}&shape=brands&business=beta`);
    const q = await screen.findByRole("heading", { name: "Answer quality", level: 2 });
    expect(await within(q.closest("section")!).findByText("DQA-02")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Multi-brand kitchen" })).toBeChecked();
    expect(await screen.findByLabelText("Business")).toHaveValue("beta");
    await waitFor(() => expect(urls.filter((u) => u.pathname === "/platform/ai-provenance").map((u) => u.searchParams.get("tenant"))).toEqual(["beta"]));
  });

  it("ignores a run in the address that is not a run id", async () => {
    const urls = await openPage({}, "?run=../tenants&shape=other");
    await screen.findByText("rev-1111");
    expect(screen.queryByRole("heading", { name: "Answer quality" })).not.toBeInTheDocument();
    expect(urls.some((u) => u.pathname.includes("quality"))).toBe(false);
  });

  it("changes the business type with the arrow keys", async () => {
    await openPage({}, `?run=${RUN_A}`);
    const first = await screen.findByRole("radio", { name: "Multi-outlet franchise" });
    first.focus();
    await userEvent.keyboard("{ArrowRight}");
    const second = screen.getByRole("radio", { name: "Multi-brand kitchen" });
    expect(second).toBeChecked();
    expect(second).toHaveFocus();
    expect(await screen.findByText("DQA-02")).toBeInTheDocument();
  });

  it("keeps every loaded row when a refresh fails, and re-reads them all when it works", async () => {
    let down = false;
    await openPage({
      "/platform/eval-runs": (u) => (down ? { status: 503 } : { body: u.searchParams.get("cursor") === "cur-2" ? runsPage2 : runsPage1 }),
    });
    await screen.findByText("rev-aaaa");
    await userEvent.click(screen.getByRole("button", { name: "Load more evaluation runs" }));
    await screen.findByText("rev-cccc");
    down = true;
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    const runs = section("Evaluation runs");
    expect(await within(runs).findByText(/Couldn't update/)).toBeInTheDocument();
    expect(within(runs).getByText("rev-aaaa")).toBeInTheDocument();
    expect(within(runs).getByText("rev-cccc")).toBeInTheDocument();
    down = false;
    await userEvent.click(within(runs).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(within(runs).queryByText(/Couldn't update/)).not.toBeInTheDocument());
    expect(within(runs).getByText("rev-cccc")).toBeInTheDocument();
  });

  it("names its tables and their column headers", async () => {
    await openPage();
    const table = await screen.findByRole("table", { name: "Evaluation runs" });
    for (const th of table.querySelectorAll("th")) expect(th).toHaveAttribute("scope", "col");
    expect(await screen.findByRole("table", { name: "Cost and timing by day, provider and model" })).toBeInTheDocument();
  });
});
