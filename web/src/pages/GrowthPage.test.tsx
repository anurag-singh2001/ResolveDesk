import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Campaign, GrowthSignal, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { pct } from "./GrowthPage";

const signal: GrowthSignal = {
  id: "s-1",
  location_id: "l-1",
  metric: "repeat_rate",
  baseline_bp: 4000,
  recent_bp: 2500,
  baseline_n: 300,
  recent_n: 120,
  drop_bp: 1500,
  status: "open",
  diagnosis: { findings: ["Tickets in 'late_delivery' went from 2 to 9."], hypotheses: ["Service problems may be pushing regulars away."] },
  diagnosis_source: "template",
  recent_end: "2026-10-01T00:00:00Z",
  campaign_id: null,
};

const campaign: Campaign = {
  id: "c-1",
  signal_id: "s-1",
  location_id: "l-1",
  status: "pending_approval",
  payload_hash: "a".repeat(64),
  params: {},
  budget_paise: 250000,
  expires_at: "2999-01-01T00:00:00Z",
  sent_at: null,
  treatment_n: 45,
  holdout_n: 5,
  approvals: [{ decided_by: "u-9", role: "franchisee_owner", decision: "approved", expires_at: "2999-01-01T00:00:00Z" }],
  fully_approved: false,
  playbook: null,
  overlap_customers: 0,
  frequency_cap_customers: 0,
};

function setup(role: Role, growth: boolean, extra: Record<string, { status?: number; body?: unknown }> = {}) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role, { growth_enabled: growth }) },
    "GET /approvals": { body: [] },
    "GET /orders": { body: [] },
    "GET /locations": { body: [{ id: "l-1", slug: "main", name: "Main Street" }] },
    "GET /growth/signals": { body: [signal] },
    ...extra,
  });
}

describe("growth page", () => {
  it("marks and focuses the signal a home-page link opened", async () => {
    setup("hq_owner", true);
    renderApp("/growth#signal-s-1");
    const card = (await screen.findByText("Main Street: repeat customers down")).closest("li")!;
    expect(card).toHaveAttribute("id", "signal-s-1");
    await waitFor(() => expect(card).toHaveFocus());
    expect(card.className).toContain("outline");
  });

  it.each<Role>(["location_manager", "franchisee_owner", "hq_owner"])("staff (%s) see Growth when the flag is on", async (role) => {
    setup(role, true);
    renderApp("/growth");
    expect(await screen.findByText("Main Street: repeat customers down")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Growth" }).length).toBeGreaterThan(0);
  });

  it("highlights Calendar, not Growth, in the side nav on /growth/calendar", async () => {
    setup("hq_owner", true, { "GET /growth/calendar": { body: { as_of: "2026-10-30T00:00:00Z", campaigns: [] } } });
    renderApp("/growth/calendar");
    const nav = await screen.findByTestId("side-nav");
    await within(nav).findByRole("link", { name: "Campaign calendar" });
    expect(within(nav).getByRole("link", { name: "Campaign calendar" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Growth" })).not.toHaveAttribute("aria-current");
  });

  it("hides Growth when the tenant's flag is off", async () => {
    const { calls } = setup("hq_owner", false);
    renderApp("/growth");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Growth" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith("/growth"))).toBe(false);
  });

  it("hides Growth from customers even with the flag on", async () => {
    setup("customer", true);
    renderApp("/growth");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
  });

  it("proposes a campaign and shows audience, holdout, budget and approvals so far", async () => {
    const { calls } = setup("hq_owner", true, {
      "POST /growth/signals/s-1/campaign": { status: 201, body: campaign },
      "GET /growth/campaigns/c-1": { body: campaign },
    });
    renderApp("/growth");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Propose win-back campaign" }));
    expect(await screen.findByText("45 customers")).toBeInTheDocument();
    expect(screen.getByText("5 customers")).toBeInTheDocument();
    expect(screen.getByText("₹2,500.00")).toBeInTheDocument();
    expect(screen.getByText(/1 of 2: Franchisee owner/)).toBeInTheDocument();
    expect(screen.getByText(/two different approvers, and at least one must be an HQ owner/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/growth/signals/s-1/campaign")).toBe(true);
  });

  it("shows calendar warnings on the approval screen, and none when there are none", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: { ...campaign, overlap_customers: 3, frequency_cap_customers: 1 } },
    });
    renderApp("/growth");
    const warning = await screen.findByTestId("calendar-warning");
    expect(warning).toHaveTextContent("3 customers also in an overlapping campaign");
    expect(warning).toHaveTextContent("1 inside the 30-day frequency cap");
    expect(within(warning).getByRole("link", { name: "campaign calendar" })).toHaveAttribute("href", "/growth/calendar");
  });

  it("says warnings are unavailable, not zero, when the server does not know", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: { ...campaign, overlap_customers: null, frequency_cap_customers: null } },
    });
    renderApp("/growth");
    expect(await screen.findByTestId("calendar-warning-unavailable")).toBeInTheDocument();
    expect(screen.queryByTestId("calendar-warning")).not.toBeInTheDocument();
  });

  it("shows no warning when the campaign has no clashes", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: campaign },
    });
    renderApp("/growth");
    await screen.findByRole("button", { name: "Approve campaign" });
    expect(screen.queryByTestId("calendar-warning")).not.toBeInTheDocument();
  });

  it("shows the server's error when the approval is refused", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: campaign },
      "POST /growth/campaigns/c-1/approve": { status: 422, body: { detail: "you already approved this campaign" } },
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    await user.click(screen.getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByText("You already approved this campaign.")).toBeInTheDocument();
  });

  it("gives the reason when a person may not approve, and says when HQ must still approve", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": {
        body: { ...campaign, approvals: [{ role: "location_manager" }, { role: "franchisee_owner" }].map((a) => ({ ...campaign.approvals[0], ...a })) },
      },
      "POST /growth/campaigns/c-1/approve": {
        status: 403,
        body: { detail: "you proposed this campaign, so someone else must approve it" },
      },
    });
    const user = userEvent.setup();
    renderApp("/growth");
    expect(await screen.findByText(/An HQ owner must still approve/)).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    const yes = screen.queryByRole("button", { name: /^(yes|confirm)/i });
    if (yes) await user.click(yes);
    expect(await screen.findByText(/someone else must approve it/)).toBeInTheDocument();
  });

  it("shows the updated campaign after an approval", async () => {
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: campaign },
      "POST /growth/campaigns/c-1/approve": {
        body: { ...campaign, status: "approved", fully_approved: true, approvals: [...campaign.approvals, { ...campaign.approvals[0], role: "hq_owner" }] },
      },
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    await user.click(screen.getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByText(/2 of 2/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve campaign" })).not.toBeInTheDocument();
  });

  const open = { "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] } };
  const mine = { ...campaign.approvals[0], role: "hq_owner", name: "Asha Rao", by_me: true, decided_at: "2026-10-30T10:00:00Z" };

  it("sends nothing until the person confirms, and says what approving does", async () => {
    const { calls } = setup("hq_owner", true, { ...open, "GET /growth/campaigns/c-1": { body: campaign } });
    renderApp("/growth");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("45 customers, up to ₹2,500.00 in total");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("names who approved and who rejected", async () => {
    setup("hq_owner", true, {
      ...open,
      "GET /growth/campaigns/c-1": {
        body: { ...campaign, status: "rejected", approvals: [{ ...campaign.approvals[0], name: "Dev Shah" }, { ...mine, by_me: false, name: null, decision: "rejected" }] },
      },
    });
    renderApp("/growth");
    expect(await screen.findByText("1 of 2: Dev Shah (Franchisee owner)")).toBeInTheDocument();
    expect(screen.getAllByText("HQ owner").length).toBeGreaterThan(1); // the header, and here: the account was erased
    expect(screen.queryByRole("button", { name: "Approve campaign" })).not.toBeInTheDocument();
  });

  it("after a lost answer reads the campaign, never sends again, and shows a decision that was saved", async () => {
    let saved = false;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
      "GET /locations": { body: [{ id: "l-1", slug: "main", name: "Main Street" }] },
      ...open,
      "GET /growth/campaigns/c-1": () => ({ body: saved ? { ...campaign, approvals: [...campaign.approvals, mine] } : campaign }),
      "POST /growth/campaigns/c-1/approve": () => {
        saved = true;
        return { status: 502 };
      },
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    await user.click(screen.getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByText(/You approved this campaign on/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("stays unknown while the campaign cannot be read, and Check again only reads", async () => {
    let down = false;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
      "GET /locations": { body: [{ id: "l-1", slug: "main", name: "Main Street" }] },
      ...open,
      "GET /growth/campaigns/c-1": () => (down ? { status: 503 } : { body: campaign }),
      "POST /growth/campaigns/c-1/approve": () => {
        down = true;
        return { status: 502 };
      },
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve campaign" }));
    await user.click(screen.getByRole("button", { name: "Yes, approve" }));
    expect(await screen.findByText(/couldn't confirm what happened/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve campaign" })).not.toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText(/has not gone through so far/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("finds the campaign after a lost answer to a proposal", async () => {
    let made = false;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
      "GET /locations": { body: [{ id: "l-1", slug: "main", name: "Main Street" }] },
      "GET /growth/signals": () => ({ body: [{ ...signal, campaign_id: made ? "c-1" : null }] }),
      "GET /growth/campaigns/c-1": { body: campaign },
      "POST /growth/signals/s-1/campaign": () => {
        made = true;
        return { status: 502 };
      },
    });
    renderApp("/growth");
    await userEvent.click(await screen.findByRole("button", { name: "Propose win-back campaign" }));
    expect(await screen.findByText("45 customers")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("still shows the signals when the outlet names fail, and says so", async () => {
    setup("hq_owner", true, { "GET /locations": { status: 503 } });
    renderApp("/growth");
    expect(await screen.findByText("We couldn't load the outlet names.")).toBeInTheDocument();
    expect(screen.getByText(/name not loaded.*repeat customers down/)).toBeInTheDocument();
  });

  it("does not claim a refresh worked when no answer came", async () => {
    setup("hq_owner", true, { "POST /growth/signals/refresh": { status: 502 } });
    renderApp("/growth");
    await userEvent.click(await screen.findByRole("button", { name: "Refresh signals" }));
    expect(await screen.findByText(/We got no answer to the refresh/)).toBeInTheDocument();
  });

  it("shows the verdict and playbook lesson", async () => {
    const done: Campaign = {
      ...campaign,
      status: "approved",
      sent_at: "2026-10-05T00:00:00Z",
      playbook: { verdict: "worked", uplift_bp: 800, treatment_n: 45, holdout_n: 5, confidence_note: "Small holdout; treat as a hint.", lesson: "Win-back offers helped at this outlet." },
    };
    setup("hq_owner", true, {
      "GET /growth/signals": { body: [{ ...signal, campaign_id: "c-1" }] },
      "GET /growth/campaigns/c-1": { body: done },
    });
    renderApp("/growth");
    expect(await screen.findByTestId("playbook")).toHaveTextContent("Verdict: Worked");
    expect(screen.getByText("Win-back offers helped at this outlet.")).toBeInTheDocument();
  });

  it("refreshes signals (HQ only)", async () => {
    const { calls } = setup("hq_owner", true, { "POST /growth/signals/refresh": { body: [{ ...signal, id: "s-2" }] } });
    renderApp("/growth");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Refresh signals" }));
    expect(calls.some((c) => c.path === "/growth/signals/refresh")).toBe(true);
  });
});

describe("pct", () => {
  it("rounds basis points half up, matching the server's diagnosis text", () => {
    expect(pct(7645)).toBe("76.5%");
    expect(pct(4085)).toBe("40.9%");
    expect(pct(7644)).toBe("76.4%");
    expect(pct(0)).toBe("0.0%");
  });
});
