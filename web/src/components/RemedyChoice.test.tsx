import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CHANGED_EVENT } from "../api/client";
import { api } from "../api/endpoints";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const order = {
  id: "o-1",
  external_ref: "O-1",
  brand_id: null,
  location_id: null,
  placed_at: "2026-10-25T10:00:00Z",
  total_paise: 40000,
  status: "delivered",
  items: [],
  promised_at: null,
  completed_at: null,
};
const two = {
  choice_required: true,
  options: [
    { code: "voucher", kind: "voucher", title: "Voucher", summary: "A voucher worth ₹150.00 for a future order.", amount_paise: 15000, approval: "instant", timing: "Usually instant." },
    { code: "refund_50pct", kind: "refund", title: "Ask for a refund", summary: "You can ask for a partial refund of up to ₹200.00; a team member decides.", amount_paise: 20000, approval: "team", timing: "After a team member approves it." },
  ],
};

function setup(optionsBody: unknown) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe("customer") },
    "GET /orders/o-1": { body: order },
    "GET /meta/categories": { body: { categories: ["wrong_item", "missing_items"], free_text: false } },
    "GET /orders/o-1/remedy-options": { body: optionsBody },
    "POST /cases": { body: { id: "c-9", stage: "received" } },
    "GET /cases/c-9": { status: 404 },
  });
}

describe("remedy choice on the report form", () => {
  it("shows the server's options with amount and timing and sends the pick", async () => {
    const { calls } = setup(two);
    renderApp("/orders/o-1/report");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("What went wrong?"), "wrong_item");
    expect(await screen.findByText("A voucher worth ₹150.00 for a future order.")).toBeInTheDocument();
    expect(screen.getByText("Usually instant.")).toBeInTheDocument();
    expect(screen.getByText("After a team member approves it.")).toBeInTheDocument();
    await user.click(screen.getByLabelText(/Ask for a refund/));
    await user.type(screen.getByLabelText(/Tell us what happened/), "Wrong dish");
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    const post = calls.find((c) => c.method === "POST" && c.path === "/cases");
    expect(post?.body).toMatchObject({ category: "wrong_item", remedy_choice: "refund_50pct" });
  });

  it("shows no choice for a single option and sends none", async () => {
    const { calls } = setup({ choice_required: false, options: [two.options[0]] });
    renderApp("/orders/o-1/report");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("What went wrong?"), "missing_items");
    await user.type(screen.getByLabelText(/Tell us what happened/), "Item missing");
    expect(screen.queryByText("How would you like this settled?")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    const post = calls.find((c) => c.method === "POST" && c.path === "/cases");
    expect((post?.body as { remedy_choice: unknown }).remedy_choice).toBeNull();
  });
});

describe("remedy choice on the case page", () => {
  const base = {
    id: "c-1", transaction_id: "o-1", order_ref: "O-1", category: "wrong_item", message: "We are looking into your order.",
    action: null, amount_paise: null, proposal_id: null, created_at: "2026-10-25T10:00:00Z",
  };
  function caseSetup(stage: string) {
    seedSession();
    return mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /cases/c-1": { body: { ...base, stage } },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/remedy-options": { body: two },
    });
  }

  it("is offered before a decision", async () => {
    caseSetup("investigating");
    renderApp("/cases/c-1");
    expect(await screen.findByText(/You can ask for a partial refund/)).toBeInTheDocument();
  });

  function choosing(chosen: string | null, put: { status?: number; body?: unknown } = { body: { ...base, stage: "investigating" } }, lands = true) {
    seedSession();
    let saved = chosen;
    return mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /cases/c-1": { body: { ...base, stage: "investigating" } },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/remedy-options": () => ({ body: { ...two, chosen: saved } }),
      "PUT /cases/c-1/remedy-choice": () => {
        if (lands) saved = "refund_50pct";
        return put;
      },
    });
  }

  it("shows the choice that is saved, not the first in the list", async () => {
    choosing("refund_50pct");
    renderApp("/cases/c-1");
    expect(await screen.findByText("Your saved choice: Ask for a refund.")).toBeInTheDocument();
    expect(screen.getByLabelText(/Ask for a refund/)).toBeChecked();
  });

  it("marks nothing before a choice is saved, then shows what was saved", async () => {
    choosing(null);
    renderApp("/cases/c-1");
    expect(await screen.findByText("You haven't saved a choice yet.")).toBeInTheDocument();
    expect(screen.getAllByRole("radio").some((r) => (r as HTMLInputElement).checked)).toBe(false);
    const save = screen.getByRole("button", { name: "Save my choice" });
    expect(save).toBeDisabled();
    const user = userEvent.setup();
    await user.click(screen.getByLabelText(/Ask for a refund/));
    await user.click(save);
    expect(await screen.findByText("Your saved choice: Ask for a refund.")).toBeInTheDocument();
  });

  it.each([[true, "Your saved choice: Ask for a refund."], [false, "You haven't saved a choice yet."]])(
    "after a lost answer says what is really saved (arrived: %s)", async (lands, words) => {
      const { calls } = choosing(null, { status: 503 }, lands);
      renderApp("/cases/c-1");
      const user = userEvent.setup();
      await user.click(await screen.findByLabelText(/Ask for a refund/));
      await user.click(screen.getByRole("button", { name: "Save my choice" }));
      if (!lands) expect(await screen.findByText(/has not gone through so far/)).toBeInTheDocument();
      expect(await screen.findByText(words)).toBeInTheDocument();
      expect(calls.filter((call) => call.method === "PUT")).toHaveLength(1);
    });

  it("does not say the choice failed when the case moved on before the check", async () => {
    let sent = false;
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /cases/c-1": { body: { ...base, stage: "investigating" } },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/remedy-options": () => ({ body: sent ? { options: [], choice_required: false, chosen: null } : { ...two, chosen: null } }),
      "PUT /cases/c-1/remedy-choice": () => {
        sent = true;
        return { status: 503 };
      },
    });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/Ask for a refund/));
    await user.click(screen.getByRole("button", { name: "Save my choice" }));
    expect(await screen.findByText(/this case has moved on since/)).toBeInTheDocument();
    expect(screen.queryByText(/has not gone through/)).toBeNull();
  });

  it("still tells the customer the outcome when the case moves on during the save", async () => {
    let stage = "investigating";
    let answer!: () => void;
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /cases/c-1": () => ({ body: { ...base, stage } }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/remedy-options": () => ({ body: stage === "investigating" ? { ...two, chosen: null } : { options: [], choice_required: false, chosen: null } }),
    });
    vi.spyOn(api, "setRemedyChoice").mockReturnValue(new Promise((r) => (answer = () => r({} as never))));
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/Ask for a refund/));
    await user.click(screen.getByRole("button", { name: "Save my choice" }));
    stage = "closed";
    act(() => void window.dispatchEvent(new Event(CHANGED_EVENT)));
    await waitFor(() => expect(screen.getAllByText("Closed").length).toBeGreaterThan(0));
    answer();
    expect(await screen.findByText(/Your choice was saved: Ask for a refund/)).toBeInTheDocument();
  });

  it("says when the choices could not be loaded", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /cases/c-1": { body: { ...base, stage: "investigating" } },
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/remedy-options": { status: 503 },
    });
    renderApp("/cases/c-1");
    expect(await screen.findByText("We couldn't load your choices for this case.")).toBeInTheDocument();
  });

  it("is not shown once the case is decided, so a request never reads as done", async () => {
    const { calls } = caseSetup("awaiting_approval");
    renderApp("/cases/c-1");
    await screen.findByText(base.message);
    expect(screen.queryByText(/You can ask for a partial refund/)).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("remedy-options"))).toBe(false);
  });
});
