import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CHANGED_EVENT } from "../api/client";
import { api } from "../api/endpoints";
import type { CaseAnswer, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const citation = { state: "available", title: "Delivery", page: 2, excerpt: "Keep your receipt." } as const;
const answer: CaseAnswer = {
  disposition: "answered", status: "pending_review", message: "Waiting for approval.",
  policy_evidence: citation, review_requested: false, staff_context: ["Restricted staff detail"],
};
const stamp = "2026-12-20T08:00:00+00:00";

function setup(role: Role, response = { body: answer, status: 200 }, ack = 200) {
  seedSession();
  let evidence: typeof citation | null = citation;
  const { calls } = mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /me/preferences": { body: { language: "en" } },
    "GET /cases/c-1": () => ({ body: {
      id: "c-1", transaction_id: "o-1", stage: "confirmed", category: "late_delivery",
      message: "A case update.", policy_evidence: evidence,
    } }),
    "GET /cases/c-1/timeline": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /case-question-reviews": { body: [{ case_id: "c-1", requested_at: stamp }] },
    "POST /cases/c-1/question-review/ack": { status: ack, body: { ok: true } },
    "POST /cases/c-1/questions": response,
  });
  return { calls, withdraw: () => { evidence = null; } };
}

async function ask() {
  fireEvent.click(await screen.findByText("Which policy applies?"));
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

describe("case questions", () => {
  it("withholds a stale answer when its citation differs from the fresh case read", async () => {
    const { calls } = setup("customer", {
      body: { ...answer, policy_evidence: { ...citation, excerpt: "Withdrawn wording" } }, status: 200,
    });
    renderApp("/cases/c-1");
    await ask();
    expect(await screen.findByText(/Couldn’t check this case/)).toBeVisible();
    expect(screen.queryByText(answer.message)).toBeNull();
    expect(screen.queryByRole("link", { name: /Policy guidance below/ })).toBeNull();
    expect(calls.filter(c => c.path === "/cases/c-1")).toHaveLength(2);
  });

  it("keeps the case answer separate from messages, hides staff data and drops withdrawn evidence", async () => {
    const { calls, withdraw } = setup("customer");
    renderApp("/cases/c-1");
    await ask();
    expect(await screen.findByText(answer.message)).toBeVisible();
    expect(screen.queryByText("Restricted staff detail")).toBeNull();
    expect(screen.getByRole("link", { name: /Policy guidance below/ })).toHaveAttribute("href", "#policy-guidance-title");
    withdraw();
    await act(async () => { window.dispatchEvent(new Event(CHANGED_EVENT)); });
    expect(screen.queryByText(answer.message)).toBeNull();
    expect(screen.queryByText(citation.excerpt)).toBeNull();
    expect(calls.filter(c => c.method === "POST").map(c => c.path)).toEqual(["/cases/c-1/questions"]);
  });

  it.each([
    ["hi", "मेरे केस की स्थिति क्या है?", "पूछें", "मुख्यालय से समीक्षा का अनुरोध किया गया है।"],
    ["hi-Latn", "Mere case ka status kya hai?", "Poochhein", "HQ ko review request bhej di gayi hai."],
  ])("uses the selected language and confirms a recorded referral (%s)", async (language, question, button, confirmation) => {
    const { calls } = setup("customer", { body: {
      ...answer, disposition: "needs_human", review_requested: true, policy_evidence: null,
    }, status: 200 });
    renderApp("/cases/c-1");
    fireEvent.change(await screen.findByLabelText("Answer language"), { target: { value: language } });
    fireEvent.click(screen.getByText(question));
    fireEvent.click(screen.getByRole("button", { name: button }));
    expect(await screen.findByText(confirmation)).toBeVisible();
    expect(calls.find(c => c.method === "POST")?.body).toEqual({ language, question });
  });

  it("withholds hidden error details on a denied target", async () => {
    setup("customer", { body: answer, status: 404 });
    renderApp("/cases/c-1");
    await ask();
    expect(await screen.findByText("This question is unavailable.")).toBeVisible();
    expect(screen.queryByText(answer.message)).toBeNull();
  });

  it("discards delayed answers after returning to the tab without resending", async () => {
    setup("customer");
    let resolve!: (a: CaseAnswer) => void;
    const pending = vi.spyOn(api, "askCase").mockImplementationOnce(() => new Promise(r => { resolve = r; }));
    try {
      renderApp("/cases/c-1");
      await ask();
      await act(async () => { window.dispatchEvent(new Event("focus")); resolve(answer); });
      expect(screen.queryByText(answer.message)).toBeNull();
      expect(pending).toHaveBeenCalledTimes(1);
    } finally { pending.mockRestore(); }
  });

  it("removes answers when the session ends", async () => {
    setup("customer");
    renderApp("/cases/c-1");
    await ask();
    expect(await screen.findByText(answer.message)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeVisible();
    expect(screen.queryByText(answer.message)).toBeNull();
    expect(screen.queryByText(citation.excerpt)).toBeNull();
  });

  it("keeps the question and submit controls stacked at phone widths", async () => {
    setup("customer");
    renderApp("/cases/c-1");
    const input = await screen.findByRole("textbox", { name: "Ask about this case" });
    expect(input.closest("form")).toHaveClass("flex-col", "sm:flex-row");
    expect(input).toHaveClass("min-w-0");
  });

  it("shows staff limits without claiming an unconfirmed handoff or loading the HQ inbox", async () => {
    const { calls } = setup("franchisee_owner", { body: { ...answer, disposition: "needs_human" }, status: 200 });
    renderApp("/cases/c-1?question-review=" + encodeURIComponent(stamp));
    await ask();
    expect(await screen.findByText("Restricted staff detail")).toBeVisible();
    expect(screen.queryByText("HQ review requested.")).toBeNull();
    expect(screen.queryByText("Acknowledge review")).toBeNull();
    expect(calls.some(c => c.path === "/case-question-reviews")).toBe(false);
  });

  it.each([200, 409])("opens a review from the HQ queue and acknowledges the selected request only (%s)", async ack => {
    const { calls } = setup("hq_owner", undefined, ack);
    renderApp("/queue");
    fireEvent.click(await screen.findByRole("button", { name: "Show case questions" }));
    fireEvent.click(screen.getByRole("link", { name: /Review case/ }));
    fireEvent.click(await screen.findByText("Acknowledge review"));
    await waitFor(() => expect(screen.getByText(ack === 200 ? "Review acknowledged." : /request has changed/)).toBeVisible());
    expect(calls.filter(c => c.method === "POST").map(c => c.body)).toEqual([{ requested_at: stamp }]);
  });
});

it("marks the HQ inbox as not updated when a refresh fails", async () => {
  let down = false;
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /cases/queue": { body: [] },
    "GET /case-question-reviews": () => (down ? { status: 503 } : { body: [{ case_id: "c-1", requested_at: stamp }] }),
  });
  renderApp("/queue");
  fireEvent.click(await screen.findByRole("button", { name: "Show case questions" }));
  expect(screen.getByText(/Review case/)).toBeInTheDocument();
  down = true;
  fireEvent.click(screen.getByRole("button", { name: "Refresh questions" }));
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByText(/Review case/)).toBeInTheDocument();
});

it("opens the HQ inbox only on request, and holds back what arrives while it is read", async () => {
  let rows = [{ case_id: "c-1", requested_at: stamp }];
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /cases/queue": { body: [] },
    "GET /case-question-reviews": () => ({ body: rows }),
  });
  renderApp("/queue");
  expect(await screen.findByText("1 question needs a review.")).toBeVisible();
  expect(screen.queryByRole("link", { name: /Review case/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show case questions" }));
  expect(screen.getAllByRole("link", { name: /Review case/ })).toHaveLength(1);
  rows = [...rows, { case_id: "c-2", requested_at: stamp }];
  fireEvent.click(screen.getByRole("button", { name: "Refresh questions" }));
  const more = await screen.findByRole("button", { name: "1 new, show it" });
  expect(screen.getAllByRole("link", { name: /Review case/ })).toHaveLength(1);
  fireEvent.click(more);
  expect(screen.getAllByRole("link", { name: /Review case/ })).toHaveLength(2);
});
