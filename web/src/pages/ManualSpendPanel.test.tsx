import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const mix = {
  whatsapp: { campaigns: 0, budget_cap_paise: 0, treatment_sends: 0, succeeded_sends: 0, note: "" },
  manual_spend: [] as unknown[],
  manual_spend_note: "entered by hand, not verified",
};

function setup(role: Role) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role, { growth_enabled: true }) },
    "GET /approvals": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /growth/signals": { body: [] },
    "GET /locations": { body: [] },
    "GET /growth/channel-mix": { body: mix },
    "POST /growth/spend": {
      status: 201,
      body: { id: "m-1", channel: "aggregator_ads", amount_paise: 150050, period_start: "2026-10-01", period_end: "2026-10-31", verification: "x" },
    },
  });
}

async function fill(user: ReturnType<typeof userEvent.setup>, amount: string) {
  const box = await screen.findByLabelText("Amount (₹)");
  if (amount) await user.type(box, amount);
  await user.type(screen.getByLabelText("From"), "2026-10-01");
  await user.type(screen.getByLabelText("To"), "2026-10-31");
  await user.click(screen.getByRole("button", { name: "Save spend" }));
}

describe("manual spend form", () => {
  it("sends the rupee amount as integer paise", async () => {
    const { calls } = setup("hq_owner");
    renderApp("/growth");
    await fill(userEvent.setup(), "1500.50");
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/growth/spend")).toBe(true));
    const body = calls.find((c) => c.path === "/growth/spend")?.body as Record<string, unknown>;
    expect(body.amount_paise).toBe(150050);
    expect(Number.isInteger(body.amount_paise)).toBe(true);
    expect(await screen.findByText(/Saved/)).toBeInTheDocument();
  });

  it.each(["-5", "0", "abc", "10.555", ""])("rejects %j with a message and sends nothing", async (bad) => {
    const { calls } = setup("hq_owner");
    renderApp("/growth");
    await fill(userEvent.setup(), bad);
    expect(await screen.findByText(/Enter an amount in rupees above zero/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("is not offered to anyone but HQ", async () => {
    setup("location_manager");
    renderApp("/growth");
    await screen.findByText("No signals right now");
    expect(screen.queryByText("Add spend by hand")).not.toBeInTheDocument();
  });
});

it("says the list is not updated when the re-read after saving fails", async () => {
  let down = false;
  const old = { id: "m-0", channel: "leaflets", amount_paise: 5000, period_start: "2026-09-01", period_end: "2026-09-30" };
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
    "GET /growth/signals": { body: [] },
    "GET /locations": { body: [] },
    "GET /growth/channel-mix": () => (down ? { status: 503 } : { body: { ...mix, manual_spend: [old] } }),
    "POST /growth/spend": () => {
      down = true;
      return { status: 201, body: { id: "m-1" } };
    },
  });
  renderApp("/growth");
  await screen.findByText(/on leaflets/);
  await fill(userEvent.setup(), "1500");
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByText(/on leaflets/)).toBeInTheDocument();
});

describe("one form is one entry", () => {
  type Row = Record<string, unknown>;
  const posts = (calls: { method: string; path: string; body?: unknown }[]) =>
    calls.filter((c) => c.method === "POST" && c.path === "/growth/spend").map((c) => c.body as Row);

  /** A server that keeps one entry per key. `answer` decides what the page gets to hear. */
  function server(answer: (n: number) => "ok" | "saved_but_lost" | "lost" | "conflict") {
    const saved: Row[] = [];
    let n = 0;
    let listDown = false;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
      "GET /growth/signals": { body: [] },
      "GET /locations": { body: [] },
      "GET /growth/channel-mix": () => (listDown ? { status: 503 } : { body: { ...mix, manual_spend: [...saved] } }),
      "POST /growth/spend": () => {
        const how = answer(++n);
        const body = posts(calls).at(-1)!;
        if (how === "conflict") return { status: 409, body: { detail: "x" } };
        if (how !== "lost") saved.push({ ...body, id: `m-${n}`, verification: "x" });
        return how === "ok" ? { status: 201, body: saved.at(-1) } : { status: 503 };
      },
    });
    return { calls, listFails: (down: boolean) => (listDown = down) };
  }
  const save = () => screen.getByRole("button", { name: "Save spend" });

  it("finds its own entry after a lost answer and does not send twice", async () => {
    const { calls } = server(() => "saved_but_lost");
    renderApp("/growth");
    await fill(userEvent.setup(), "1500");
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
    expect(posts(calls)).toHaveLength(1);
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("");
  });

  it("keeps the same key when the entry has to be sent again", async () => {
    const { calls } = server((n) => (n === 1 ? "lost" : "ok"));
    renderApp("/growth");
    const user = userEvent.setup();
    await fill(user, "1500");
    expect(await screen.findByText(/it will count only once/)).toBeInTheDocument();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("1500");
    await user.click(save());
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
    const [first, second] = posts(calls);
    expect(second.idempotency_key).toBe(first.idempotency_key);
  });

  it("only checks, never sends, while the outcome is unknown", async () => {
    const { calls, listFails } = server(() => {
      listFails(true);
      return "saved_but_lost";
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await fill(user, "1500");
    const check = await screen.findByRole("button", { name: "Check again" });
    expect(check).toHaveFocus();
    expect(screen.getByLabelText("Amount (₹)")).toHaveAttribute("readonly");
    listFails(false);
    await user.click(check);
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
    expect(posts(calls)).toHaveLength(1);
  });

  it("never says saved when an earlier send landed with another amount", async () => {
    const saved: Row[] = [];
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner", { growth_enabled: true }) },
      "GET /growth/signals": { body: [] },
      "GET /locations": { body: [] },
      "GET /growth/channel-mix": () => ({ body: { ...mix, manual_spend: [...saved] } }),
      "POST /growth/spend": () => {
        // The first send lands only once the second is on its way; both answers are lost.
        if (posts(calls).length === 2) saved.push({ ...posts(calls)[0], id: "m-1", verification: "x" });
        return { status: 503 };
      },
    });
    renderApp("/growth");
    const user = userEvent.setup();
    await fill(user, "1500");
    await screen.findByText(/it will count only once/);
    const amount = screen.getByLabelText("Amount (₹)");
    await user.clear(amount);
    await user.type(amount, "2000");
    await user.click(save());
    expect(await screen.findByText(/already saved with other details/)).toBeInTheDocument();
    expect(screen.queryByText(/^Saved\./)).not.toBeInTheDocument();
    expect(amount).toHaveValue("2000");
  });

  it("uses a new key for the next entry", async () => {
    const { calls } = server(() => "ok");
    renderApp("/growth");
    const user = userEvent.setup();
    await fill(user, "1500");
    await screen.findByText(/^Saved\./);
    await user.type(screen.getByLabelText("Amount (₹)"), "20");
    await user.click(save());
    await waitFor(() => expect(posts(calls)).toHaveLength(2));
    const [first, second] = posts(calls);
    expect(second.idempotency_key).not.toBe(first.idempotency_key);
  });

  it("explains a conflict and lets a separate entry through", async () => {
    const { calls } = server((n) => (n === 1 ? "conflict" : "ok"));
    renderApp("/growth");
    const user = userEvent.setup();
    await fill(user, "1500");
    expect(await screen.findByText(/already saved with other details/)).toBeInTheDocument();
    await user.click(save());
    expect(await screen.findByText(/^Saved\./)).toBeInTheDocument();
    const [first, second] = posts(calls);
    expect(second.idempotency_key).not.toBe(first.idempotency_key);
  });
});
