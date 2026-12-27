import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

type Reply = { status?: number; body?: unknown };
const order = { id: "o-1", external_ref: "O-1", brand_id: null, location_id: null, placed_at: "2026-10-25T10:00:00Z", total_paise: 40000, status: "delivered", items: [], promised_at: null, completed_at: null };
const kase = { id: "c-9", transaction_id: "o-1", order_ref: "O-1", category: "wrong_item", stage: "received", message: "We have your report.", action: null, amount_paise: null, proposal_id: null, created_at: "2026-10-25T10:00:00Z" };

let made: string[];
beforeEach(() => {
  made = [];
  vi.spyOn(crypto, "randomUUID").mockImplementation(() => {
    made.push(`key-${made.length + 1}`);
    return made.at(-1) as ReturnType<typeof crypto.randomUUID>;
  });
});

function setup(answers: { post: Reply; sent?: Reply; options?: Reply }) {
  seedSession();
  const sent = () => answers.sent ?? { status: 404 };
  const { calls } = mockFetch({
    "GET /me": { body: makeMe("customer") },
    "GET /orders/o-1": { body: order },
    "GET /meta/categories": { body: { categories: ["wrong_item"], free_text: false } },
    "GET /orders/o-1/remedy-options": () => answers.options ?? { body: { choice_required: false, options: [] } },
    "POST /cases": () => answers.post,
    ...Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`GET /customer/sent/key-${i + 1}`, sent])),
    "GET /cases/c-9": { body: kase },
    "GET /cases/c-9/timeline": { body: [] },
  });
  renderApp("/orders/o-1/report");
  const user = userEvent.setup();
  const posts = () => calls.filter((c) => c.method === "POST" && c.path === "/cases").map((c) => c.body as Record<string, unknown>);
  async function fill(words = "Wrong dish") {
    await user.selectOptions(await screen.findByLabelText("What went wrong?"), "wrong_item");
    await user.type(screen.getByLabelText("Tell us what happened"), words);
    await user.click(screen.getByRole("button", { name: "Submit report" }));
  }
  return { user, posts, fill };
}

describe("report a problem", () => {
  it("links each missing answer to its field and moves focus to the first", async () => {
    const { user, posts } = setup({ post: { body: kase } });
    await screen.findByLabelText("What went wrong?");
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    expect(screen.getByLabelText("What went wrong?")).toHaveAccessibleDescription(/Choose what went wrong/);
    expect(screen.getByLabelText("Tell us what happened")).toHaveAccessibleDescription(/Tell us what happened/);
    expect(screen.getByLabelText("What went wrong?")).toHaveFocus();
    expect(posts()).toHaveLength(0);
  });

  it("opens the case after a lost answer when the report did arrive", async () => {
    const { posts, fill } = setup({ post: { status: 503 }, sent: { body: { case_id: "c-9" } } });
    await fill();
    expect(await screen.findByText(kase.message)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("keeps the words and the key when the report did not arrive", async () => {
    const answers: { post: Reply; sent?: Reply } = { post: { status: 503 } };
    const { user, posts, fill } = setup(answers);
    await fill();
    expect(await screen.findByText(/it will count only once/)).toBeInTheDocument();
    expect(screen.getByLabelText("Tell us what happened")).toHaveValue("Wrong dish");
    answers.post = { status: 201, body: kase };
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    expect(await screen.findByText(kase.message)).toBeInTheDocument();
    const [first, second] = posts();
    expect(second.idempotency_key).toBe(first.idempotency_key);
  });

  it("only checks while it is not known whether the report arrived", async () => {
    const answers: { post: Reply; sent?: Reply } = { post: { status: 503 }, sent: { status: 503 } };
    const { user, posts, fill } = setup(answers);
    await fill();
    const check = await screen.findByRole("button", { name: "Check again" });
    expect(screen.getByLabelText("Tell us what happened")).toHaveAttribute("readonly");
    answers.sent = { body: { case_id: "c-9" } };
    await user.click(check);
    expect(await screen.findByText(kase.message)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("points to the earlier report when the words changed after it arrived", async () => {
    const answers: { post: Reply; sent?: Reply } = { post: { status: 409, body: { detail: "x" } }, sent: { body: { case_id: "c-9" } } };
    const { user, posts, fill } = setup(answers);
    await fill();
    expect(await screen.findByText(/already sent, with different details/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Open the earlier report" })).toHaveAttribute("href", "/cases/c-9");
    answers.post = { status: 201, body: kase };
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    await waitFor(() => expect(posts()).toHaveLength(2));
    const [first, second] = posts();
    expect(second.idempotency_key).not.toBe(first.idempotency_key);
  });

  it("never chooses a remedy for the customer", async () => {
    const option = (code: string, title: string) => ({ code, kind: "voucher", title, summary: `${title}.`, amount_paise: 100, approval: "team", timing: "Later." });
    const { user, posts, fill } = setup({
      post: { status: 201, body: kase },
      options: { body: { choice_required: true, options: [option("voucher", "Voucher"), option("refund", "Refund")] } },
    });
    await user.selectOptions(await screen.findByLabelText("What went wrong?"), "wrong_item");
    const radios = await screen.findAllByRole("radio");
    expect(radios.some((r) => (r as HTMLInputElement).checked)).toBe(false);
    await fill();
    expect(await screen.findByText("Choose how you would like this settled.")).toBeInTheDocument();
    expect(radios[0]).toHaveFocus();
    expect(posts()).toHaveLength(0);
    await user.click(screen.getByLabelText(/Refund/));
    await user.click(screen.getByRole("button", { name: "Submit report" }));
    expect(await screen.findByText(kase.message)).toBeInTheDocument();
    expect(posts()[0].remedy_choice).toBe("refund");
  });

  it("says when the choices could not be loaded, and still lets the report go", async () => {
    const { fill } = setup({ post: { status: 201, body: kase }, options: { status: 503 } });
    await screen.findByLabelText("What went wrong?");
    await userEvent.selectOptions(screen.getByLabelText("What went wrong?"), "wrong_item");
    expect(await screen.findByText(/couldn't load your choices/)).toBeInTheDocument();
    await fill();
    expect(await screen.findByText(kase.message)).toBeInTheDocument();
  });
});
