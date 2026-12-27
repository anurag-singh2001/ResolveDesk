import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CustomerOffer as Offer } from "../api/types";
import { mockFetch, seedSession } from "../test/utils";
import { CustomerOffer } from "./CustomerOffer";

type Reply = { status?: number; body?: unknown };
const option = (code: string, title: string) => ({ code, kind: "voucher", title, summary: `${title} summary.`, amount_paise: 14900, approval: "team", timing: "After a team member approves it." });
const open = {
  state: "open", heading: "Please choose an option", intro: "Pick one.", expires_note: "Answer within 3 days.",
  status_text: "We are waiting for your choice.", options: [option("a", "Voucher"), option("b", "Ask for a refund")],
} as Offer;
const chosen: Offer = { ...open, state: "chosen", options: [], status_text: "We have your choice. Nothing is decided yet." };

async function choose(answers: { read: Reply; put: Reply }) {
  seedSession();
  const { calls } = mockFetch({ "GET /cases/c-1/offer": () => answers.read, "PUT /cases/c-1/offer-choice": () => answers.put });
  const onHold = vi.fn();
  render(<CustomerOffer caseId="c-1" onHold={onHold} />);
  const user = userEvent.setup();
  await user.click(await screen.findByLabelText(/Ask for a refund/));
  return { user, onHold, puts: () => calls.filter((c) => c.method === "PUT"), send: () => user.click(screen.getByRole("button", { name: "Send my choice" })) };
}

describe("the customer's choice between two options", () => {
  it("chooses nothing for the customer", async () => {
    const answers = { read: { body: open }, put: { body: chosen } };
    seedSession();
    mockFetch({ "GET /cases/c-1/offer": () => answers.read });
    render(<CustomerOffer caseId="c-1" />);
    expect(await screen.findByRole("button", { name: "Send my choice" })).toBeDisabled();
    expect(screen.getAllByRole("radio").some((r) => (r as HTMLInputElement).checked)).toBe(false);
  });

  it("finds a choice that arrived although its answer was lost, and moves focus to it", async () => {
    const answers: { read: Reply; put: Reply } = { read: { body: open }, put: { status: 503 } };
    const { send, puts, onHold } = await choose(answers);
    answers.read = { body: chosen };
    await send();
    const words = await screen.findByText(/We have your choice/);
    expect(document.activeElement).toContainElement(words);
    expect(puts()).toHaveLength(1);
    expect(onHold).toHaveBeenCalledWith(true); // the page must not take the panel away meanwhile
  });

  it("offers it again when it did not arrive, and only checks while that is unknown", async () => {
    const answers: { read: Reply; put: Reply } = { read: { body: open }, put: { status: 503 } };
    const { user, send, puts } = await choose(answers);
    answers.read = { status: 503 };
    await send();
    const check = await screen.findByRole("button", { name: "Check again" });
    answers.read = { body: open };
    await user.click(check);
    expect(await screen.findByText(/it will count only once/)).toBeInTheDocument();
    expect(puts()).toHaveLength(1);
    expect(screen.getByLabelText(/Ask for a refund/)).toBeChecked();
  });

  it("says why when the question closed first", async () => {
    const answers: { read: Reply; put: Reply } = { read: { body: open }, put: { status: 409, body: { detail: "This question is closed." } } };
    const { send } = await choose(answers);
    answers.read = { body: { ...chosen, state: "expired", status_text: "The time to choose has passed." } };
    await send();
    expect(await screen.findByText("The time to choose has passed.")).toBeInTheDocument();
    expect(screen.getByText("This question is closed.")).toBeInTheDocument();
  });

  it("says when the question could not be loaded", async () => {
    const answers: { read: Reply } = { read: { status: 503 } };
    seedSession();
    mockFetch({ "GET /cases/c-1/offer": () => answers.read });
    render(<CustomerOffer caseId="c-1" />);
    const retry = await screen.findByRole("button", { name: "Try again" });
    answers.read = { body: open };
    await userEvent.click(retry);
    expect(await screen.findByText("Pick one.")).toBeInTheDocument();
    expect(document.activeElement).toContainElement(screen.getByText("Pick one."));
  });
});
