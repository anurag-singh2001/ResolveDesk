import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Case, CasePolicyEvidence, Language, Role } from "../api/types";
import { CHANGED_EVENT } from "../api/client";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const base: Case = {
  id: "c-1",
  transaction_id: "t-1",
  order_ref: "O0000042",
  category: "late_delivery",
  stage: "awaiting_approval",
  message: "We've proposed a refund. A member of staff is reviewing it.",
  action: "refund",
  amount_paise: 12000,
  proposal_id: "p-1",
  created_at: "2026-10-25T10:00:00Z",
};

const order = {
  id: "t-1",
  external_ref: "O0000042",
  brand_id: "b-1",
  location_id: "l-1",
  brand_name: "Zesty Bowls",
  location_name: "Indiranagar",
  placed_at: "2026-10-25T09:00:00Z",
  total_paise: 45000,
  status: "delivered",
  promised_at: "2026-10-25T09:40:00Z",
  completed_at: "2026-10-25T10:05:00Z",
  items: [
    { sku: "a", name: "Chicken biryani", quantity: 2, quantity_fulfilled: 1, total_paise: 30000 },
    { sku: "b", name: "Raita", quantity: 1, quantity_fulfilled: 1, total_paise: 15000 },
  ],
};

const said: Case = {
  ...base,
  customer: { ref: "C-7", name: "Asha Test", phone: "+91 90000 00000", email: null },
  customer_messages: [
    { at: "2026-10-25T10:00:00Z", text: "One biryani was missing." },
    { at: "2026-10-25T10:20:00Z", text: "It was the chicken one." },
  ],
};

function setup(role: Role, kase: Case | (() => Case), timeline: { status?: number; body?: unknown } = { body: [] }, language: Language = "en") {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /me/preferences": { body: { language } },
    "GET /cases/c-1": typeof kase === "function" ? () => ({ body: kase() }) : { body: kase },
    "GET /cases/c-1/timeline": timeline,
    "GET /orders/t-1": { body: order },
    "POST /cases/c-1/messages": { status: 201, body: base },
    "POST /cases/c-1/rerun-ai": { status: 202, body: { status: "started" } },
    "GET /cases/c-1/events": { body: [{ occurred_at: "2026-10-25T10:00:01Z", actor_type: "system", event: "case.opened", payload: { a: 1 } }] },
  });
}

afterEach(() => {
  vi.useRealTimers();
});

const why: Case = {
  ...base,
  basis: ["The voucher is sized to the order total."],
  sources: [{ doc_key: "late_delivery_v3", version: 3, document_title: "Late delivery policy", section_id: "2.1", href: "/policies#late_delivery_v3-2.1", section_changed: false, note: null }],
};

const evidence: CasePolicyEvidence = {
  state: "available", title: "Delivery terms", page: 2, excerpt: "Keep the receipt. <a href='x'>Open</a>",
  staff_key: "internal_v9", staff_version: 9,
};

describe("case policy guidance", () => {
  it.each([
    ["en", "Policy guidance", "Page 2"],
    ["hi", "नीति की जानकारी", "पृष्ठ 2"],
    ["hi-Latn", "Policy ki jaankari", "Panna 2"],
  ] as const)("shows plain text and a localized label separate from the verified status (%s)", async (language, title, page) => {
    setup("customer", { ...base, policy_evidence: evidence }, undefined, language);
    renderApp("/cases/c-1");
    const card = await screen.findByRole("region", { name: title });
    expect(card).toHaveTextContent(`Delivery terms · ${page}`);
    expect(card).toHaveTextContent(evidence.excerpt!);
    expect(card).not.toHaveTextContent(/internal_v9|Version 9/);
    expect(card.querySelector("a, button, input")).toBeNull();
    expect(card).not.toHaveTextContent(base.message);
    expect(screen.getByText(base.message)).toBeInTheDocument();
  });

  it("shows staff the internal reference without requiring a public excerpt or a proposed remedy", async () => {
    setup("location_manager", { ...base, action: null, policy_evidence: { ...evidence, excerpt: null, page: null } });
    renderApp("/cases/c-1");
    const card = await screen.findByRole("region", { name: "Policy guidance" });
    expect(card).toHaveTextContent("Delivery terms");
    expect(card).toHaveTextContent("Version 9");
    expect(card).toHaveTextContent("internal_v9");
    expect(within(card).queryByRole("link")).toBeNull();
  });

  it("identifies the approved page for staff without rendering any excerpt", async () => {
    setup("hq_owner", { ...base, policy_evidence: evidence });
    renderApp("/cases/c-1");
    const card = await screen.findByRole("region", { name: "Policy guidance" });
    expect(card).toHaveTextContent("Page 2");
    expect(card).not.toHaveTextContent("Keep the receipt");
  });

  it.each(["customer", "hq_owner"] as const)("omits every document field if guidance is blocked (%s)", async (role) => {
    setup(role, { ...base, policy_evidence: { ...evidence, state: "blocked" } });
    renderApp("/cases/c-1");
    const card = await screen.findByRole("region", { name: "Policy guidance" });
    expect(card).toHaveTextContent(role === "customer" ? /ask support/i : /Ask HQ/);
    expect(card).not.toHaveTextContent(/internal_v9|Version 9|Delivery terms|Page 2|Keep the receipt/);
    expect(screen.getByText(base.message)).toBeInTheDocument();
  });

  it("hides incomplete customer evidence", async () => {
    setup("customer", { ...base, policy_evidence: { ...evidence, excerpt: null } });
    renderApp("/cases/c-1");
    await screen.findByText(base.message);
    expect(screen.queryByText(/Delivery terms/)).toBeNull();
  });

  it.each(["focus", CHANGED_EVENT, "visibilitychange"])("drops a withdrawn passage after %s even on settled cases", async (event) => {
    let current: CasePolicyEvidence | null = evidence;
    setup("customer", () => ({ ...base, stage: "confirmed", policy_evidence: current }));
    renderApp("/cases/c-1");
    await screen.findByText(/Keep the receipt/);
    current = null;
    await act(async () => { (event === "visibilitychange" ? document : window).dispatchEvent(new Event(event)); });
    expect(screen.queryByText(/Keep the receipt/)).toBeNull();
    expect(screen.getByText(base.message)).toBeInTheDocument();
  });

  it("rechecks a settled case left open when the policy is withdrawn elsewhere", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let current: CasePolicyEvidence | null = evidence;
    setup("customer", () => ({ ...base, stage: "confirmed", policy_evidence: current }));
    renderApp("/cases/c-1");
    await screen.findByText(/Keep the receipt/);
    current = null;
    await act(async () => { await vi.advanceTimersByTimeAsync(30_001); });
    expect(screen.queryByText(/Keep the receipt/)).toBeNull();
  });
});

describe("case page", () => {
  it.each(["customer", "hq_owner"] as Role[])("shows why the amount is what it is, with a link to the policy section (%s)", async (role) => {
    setup(role, why);
    renderApp("/cases/c-1");
    expect(await screen.findByTestId("remedy-basis")).toHaveTextContent("sized to the order total");
    const link = screen.getByRole("link", { name: "Late delivery policy, section 2.1" });
    expect(link).toHaveAttribute("href", "/policies#late_delivery_v3-2.1");
  });

  it("shows the API message, the proposed remedy and the timeline", async () => {
    setup("customer", base, {
      body: [{ at: "2026-10-25T10:00:00Z", stage: "received", title: "We got your report", text: "Thanks for telling us." }],
    });
    renderApp("/cases/c-1");
    expect(await screen.findByText(base.message)).toBeInTheDocument();
    expect(screen.getByText("Proposed remedy")).toBeInTheDocument();
    expect(screen.getByText("₹120.00")).toBeInTheDocument();
    expect(await screen.findByText("We got your report")).toBeInTheDocument();
    expect(screen.queryByText(/Audit trail/)).not.toBeInTheDocument();
  });

  it("shows only the stepper when the timeline endpoint is absent", async () => {
    setup("customer", base, { status: 404, body: { detail: "Not Found" } });
    renderApp("/cases/c-1");
    expect(await screen.findByText(base.message)).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Case progress" })).toBeInTheDocument();
    await screen.findByText("Case details");
    expect(screen.queryByRole("heading", { name: "Case history" })).not.toBeInTheDocument();
  });

  it("shows a reply box only while awaiting info, posts the reply and refreshes", async () => {
    let stage = "awaiting_info";
    const { calls } = setup("customer", () => ({ ...base, stage, action: null, amount_paise: null }));
    renderApp("/cases/c-1");
    const box = await screen.findByLabelText("Your reply");
    const user = userEvent.setup();
    await user.type(box, "The large fries.");
    stage = "investigating";
    await user.click(screen.getByRole("button", { name: "Send reply" }));
    await screen.findByText(/Updating automatically/);
    const post = calls.find((c) => c.method === "POST");
    expect(post?.path).toBe("/cases/c-1/messages");
    expect(post?.body).toEqual({ message: "The large fries.", idempotency_key: expect.any(String) });
    expect(screen.queryByLabelText("Your reply")).not.toBeInTheDocument();
  });

  describe("a reply that got no clear answer", () => {
    const KEY = "11111111-2222-4333-8444-555555555555";
    type Reply = { status?: number; body?: unknown };

    async function send(post: Reply, sent: Reply) {
      vi.spyOn(crypto, "randomUUID").mockReturnValue(KEY);
      const answers = { post, sent };
      seedSession();
      const { calls } = mockFetch({
        "GET /me": { body: makeMe("customer") },
        "GET /me/preferences": { body: { language: "en" } },
        "GET /cases/c-1": { body: { ...base, stage: "awaiting_info", action: null, amount_paise: null } },
        "GET /cases/c-1/timeline": { body: [] },
        "GET /orders/t-1": { body: order },
        "POST /cases/c-1/messages": () => answers.post,
        [`GET /customer/sent/${KEY}`]: () => answers.sent,
      });
      renderApp("/cases/c-1");
      const user = userEvent.setup();
      await user.type(await screen.findByLabelText("Your reply"), "The large fries.");
      await user.click(screen.getByRole("button", { name: "Send reply" }));
      const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.body as Record<string, unknown>);
      return { user, answers, posts };
    }

    it("clears the box when the reply did arrive, without sending twice", async () => {
      const { posts } = await send({ status: 503 }, { body: { case_id: "c-1" } });
      await waitFor(() => expect(screen.getByLabelText("Your reply")).toHaveValue(""));
      expect(posts()).toHaveLength(1);
    });

    it("keeps the words and the key when it did not arrive", async () => {
      const { user, answers, posts } = await send({ status: 503 }, { status: 404 });
      expect(await screen.findByText(/it will count only once/)).toBeInTheDocument();
      expect(screen.getByLabelText("Your reply")).toHaveValue("The large fries.");
      answers.post = { status: 201, body: base };
      await user.click(screen.getByRole("button", { name: "Send reply" }));
      await waitFor(() => expect(screen.getByLabelText("Your reply")).toHaveValue(""));
      expect(posts().map((p) => p.idempotency_key)).toEqual([KEY, KEY]);
    });

    it("only checks while the outcome is unknown", async () => {
      const { user, answers, posts } = await send({ status: 503 }, { status: 503 });
      const check = await screen.findByRole("button", { name: "Check again" });
      expect(screen.getByLabelText("Your reply")).toHaveAttribute("readonly");
      answers.sent = { body: { case_id: "c-1" } };
      await user.click(check);
      await waitFor(() => expect(screen.getByLabelText("Your reply")).toHaveValue(""));
      expect(posts()).toHaveLength(1);
    });

    it("keeps the words when the server refuses them", async () => {
      await send({ status: 409, body: { detail: "This case is not waiting for a reply." } }, { status: 404 });
      expect(await screen.findByText("This case is not waiting for a reply.")).toBeInTheDocument();
      expect(screen.getByLabelText("Your reply")).toHaveValue("The large fries.");
    });
  });

  it("still says a reply was refused, and keeps the words, after the case moves on", async () => {
    let stage = "awaiting_info";
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /me/preferences": { body: { language: "en" } },
      "GET /cases/c-1": () => ({ body: { ...base, stage, action: null, amount_paise: null } }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /orders/t-1": { body: order },
      "POST /cases/c-1/messages": () => {
        stage = "closed";
        return { status: 409, body: { detail: "this case is not waiting for more information" } };
      },
    });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your reply"), "The large fries.");
    await user.click(screen.getByRole("button", { name: "Send reply" }));
    expect(await screen.findByText(/not waiting for more information.*still here to copy/)).toBeInTheDocument();
    expect(screen.getByLabelText("Your reply")).toHaveValue("The large fries.");
    expect(screen.queryByRole("button", { name: "Send reply" })).toBeNull();
  });

  it("has no reply box in other stages", async () => {
    setup("customer", base);
    renderApp("/cases/c-1");
    await screen.findByText(base.message);
    expect(screen.queryByLabelText("Your reply")).not.toBeInTheDocument();
  });

  it("gives staff a collapsible audit trail", async () => {
    setup("hq_owner", base);
    renderApp("/cases/c-1");
    const summary = await screen.findByText(/Audit trail/);
    await userEvent.setup().click(summary);
    expect(await screen.findByText("case.opened")).toBeInTheDocument();
  });

  it("polls every 3 s while investigating and stops when the stage settles", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let stage = "investigating";
    const { calls } = setup("customer", () => ({ ...base, stage, action: null, amount_paise: null }));
    renderApp("/cases/c-1");
    await screen.findByText(/Updating automatically/);
    const caseCalls = () => calls.filter((c) => c.path === "/cases/c-1").length;
    const before = caseCalls();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(caseCalls()).toBe(before + 1);
    stage = "awaiting_approval";
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    const settled = caseCalls();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000);
    });
    expect(caseCalls()).toBe(settled);
    expect(screen.queryByText(/Updating automatically/)).not.toBeInTheDocument();
  });

  it("shows staff the order card and the customer's words, apart from the status text", async () => {
    setup("hq_owner", said);
    renderApp("/cases/c-1");
    expect(await screen.findByText("Customer said")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Customer" })).toBeInTheDocument();
    expect(screen.getByText("Asha Test")).toBeInTheDocument();
    expect(screen.getByText("+91 90000 00000")).toBeInTheDocument();
    const quotes = screen.getAllByRole("blockquote").map((q) => q.textContent);
    expect(quotes).toEqual(["One biryani was missing.", "It was the chicken one."]);
    expect(await screen.findByRole("heading", { name: "Order" })).toBeInTheDocument();
    expect(screen.getByText("Zesty Bowls")).toBeInTheDocument();
    expect(screen.getByText("Indiranagar")).toBeInTheDocument();
    expect(screen.getByText("Chicken biryani")).toBeInTheDocument();
    expect(screen.getByText("₹450.00")).toBeInTheDocument();
    expect(screen.getByText(said.message)).toBeInTheDocument();
    expect(screen.getByText("Promised by")).toBeInTheDocument();
    expect(screen.getByText("Delivered")).toBeInTheDocument();
  });

  it("shows a Hindi customer the order card in Hindi", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /me/preferences": { body: { language: "hi" } },
      "GET /cases/c-1": { body: said },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /orders/t-1": { body: order },
    });
    renderApp("/cases/c-1");
    expect(await screen.findByRole("heading", { name: "ऑर्डर" })).toBeInTheDocument();
  });

  it("labels the customer's own messages 'You wrote' and shows the order but no customer card", async () => {
    const { calls } = setup("customer", said);
    renderApp("/cases/c-1");
    expect(await screen.findByText("You wrote")).toBeInTheDocument();
    expect(screen.queryByText("Customer said")).not.toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Order" })).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/orders/t-1")).toBe(true);
    expect(screen.queryByRole("heading", { name: "Customer" })).not.toBeInTheDocument();
  });

  it("offers staff 'Run the AI again' on an AI-failure escalation, once, with a status line", async () => {
    const stuck = { ...base, stage: "escalated", action: null, amount_paise: null, can_rerun_ai: true };
    const { calls } = setup("hq_owner", stuck);
    renderApp("/cases/c-1");
    const button = await screen.findByRole("button", { name: "Run the AI again" });
    const user = userEvent.setup();
    await user.click(button);
    expect(screen.getByRole("alertdialog")).toHaveTextContent(/small voucher can be approved automatically/);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Run the AI again" }));
    await user.click(screen.getByRole("button", { name: "Yes, run the AI" }));
    expect(await screen.findByText(/The AI is running again/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Run the AI again" })).not.toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST" && c.path === "/cases/c-1/rerun-ai")).toHaveLength(1);
  });

  it("shows no re-run button for other escalations, or to customers", async () => {
    setup("hq_owner", { ...base, stage: "escalated", can_rerun_ai: false });
    const first = renderApp("/cases/c-1");
    await screen.findByText(base.message);
    expect(screen.queryByRole("button", { name: "Run the AI again" })).not.toBeInTheDocument();
    first.unmount();
    setup("customer", { ...base, stage: "escalated", can_rerun_ai: true });
    renderApp("/cases/c-1");
    await screen.findByText(base.message);
    expect(screen.queryByRole("button", { name: "Run the AI again" })).not.toBeInTheDocument();
  });
});

it("connects the customer choice to the current proposal for staff", async () => {
  setup("franchisee_owner", { ...base, staff_review: { customer_chose: true, proposed_by_me: true, owner_name: "Shift lead" } });
  renderApp("/cases/c-1");
  expect(await screen.findByText(/Customer chose.*Refund.*120/)).toBeVisible();
  expect(screen.getByText("Assigned to Shift lead")).toBeVisible();
  expect(screen.getByRole("link", { name: /View pending proposal/ })).toHaveAttribute("href", "/approvals/p-1");
});

it("does not show staff review controls to customers", async () => {
  setup("customer", { ...base, staff_review: { customer_chose: true, proposed_by_me: false, owner_name: "Shift lead" } });
  renderApp("/cases/c-1");
  await screen.findByText(base.message);
  expect(screen.queryByText("Assigned to Shift lead")).toBeNull();
  expect(screen.queryByRole("link", { name: /Review decision/ })).toBeNull();
});

it("opens the staff conversation separately and links to the pending decision", async () => {
  setup("location_manager", { ...base, stage: "awaiting_approval", proposal_id: "p-1" });
  renderApp("/cases/c-1?view=conversation");
  expect(await screen.findByRole("heading", { name: "Conversation" })).toBeVisible();
  expect(screen.getByRole("link", { name: /Return to proposal/ })).toHaveAttribute("href", "/approvals/p-1");
  expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
});

describe("staff: run the AI again after a lost answer", () => {
  const stuck = { ...base, stage: "escalated", action: null, amount_paise: null, can_rerun_ai: true };
  async function run(after: Partial<Case>) {
    let now: Case = stuck;
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /cases/c-1": () => ({ body: now }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /orders/t-1": { body: order },
      "POST /cases/c-1/rerun-ai": () => { throw new TypeError("connection reset"); },
    });
    renderApp("/cases/c-1");
    const button = await screen.findByRole("button", { name: "Run the AI again" });
    const user = userEvent.setup();
    await user.click(button);
    now = { ...stuck, ...after };
    await user.click(screen.getByRole("button", { name: "Yes, run the AI" }));
    return () => calls.filter((c) => c.method === "POST");
  }

  it("shows the case investigating, and sends once", async () => {
    const posts = await run({ stage: "investigating", can_rerun_ai: false });
    expect(await screen.findByText(/Updating automatically/)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("does not claim the run never happened", async () => {
    const posts = await run({});
    expect(await screen.findByText(/The AI is not running on this case now/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run the AI again" })).toBeEnabled();
    expect(posts()).toHaveLength(1);
  });
});

it("gives staff a placeholder in the shape of the case while it loads", async () => {
  let answer!: (r: Response) => void;
  setup("hq_owner", base);
  const inner = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    String(input).endsWith("/cases/c-1") ? new Promise<Response>((r) => { answer = r; }) : inner(input, init));
  renderApp("/cases/c-1");
  expect(await screen.findByText("Loading case…")).toBeInTheDocument();
  expect(screen.getByTestId("skeleton")).toBeInTheDocument();
  await act(async () => answer(new Response(JSON.stringify(base), { status: 200 })));
  expect(await screen.findByText(base.message)).toBeInTheDocument();
  expect(screen.queryByTestId("skeleton")).not.toBeInTheDocument();
});

describe("a failed re-read of the case", () => {
  function failing(role: Role, kase: Case) {
    const state = { down: false };
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe(role) },
      "GET /me/preferences": { body: { language: "en" } },
      "GET /cases/c-1": () => (state.down ? { status: 503 } : { body: kase }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /orders/t-1": { body: order },
    });
    return state;
  }

  it("keeps the case, says it is not updated, hides the passage, and recovers", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const state = failing("customer", { ...base, stage: "processing", policy_evidence: evidence });
    renderApp("/cases/c-1");
    await screen.findByText(/Keep the receipt/);
    state.down = true;
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.getByText(base.message)).toBeInTheDocument();
    expect(screen.queryByText(/Keep the receipt/)).not.toBeInTheDocument();
    state.down = false;
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Keep the receipt/)).toBeInTheDocument();
    expect(screen.queryByText(/Couldn't update/)).not.toBeInTheDocument();
  });

  it("says so in the staff conversation too", async () => {
    const state = failing("hq_owner", said);
    renderApp("/cases/c-1?view=conversation");
    await screen.findByText("One biryani was missing.");
    state.down = true;
    await act(async () => { window.dispatchEvent(new Event("focus")); });
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  });
});
