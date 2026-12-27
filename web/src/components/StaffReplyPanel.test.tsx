import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Case, Role, StaffMessage } from "../api/types";
import { NOT_DONE_GUARDED, STILL_UNKNOWN } from "../lib/useAction";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { CLOSED_FIRST, OTHER_VERSION } from "./StaffReplyPanel";

const kase: Case = {
  id: "c-1",
  transaction_id: null,
  order_ref: "O1",
  category: "missing_items",
  stage: "escalated",
  message: "A member of our team will look into this.",
  action: null,
  amount_paise: null,
  proposal_id: null,
  created_at: "2026-10-25T10:00:00Z",
  staff_messages: [],
  closed: false,
  close_reason: null,
};

const templates = {
  language: "hi-Latn",
  templates: [
    { id: "looking_into", label: "We're looking into it", preview: "Hum ise dekh rahe hain aur aapko update denge." },
    { id: "share_photo", label: "Please share a photo", preview: "Kripya photo bhejiye." },
  ],
  close_reasons: [
    { id: "resolved", label: "Resolved" },
    { id: "duplicate", label: "Duplicate of another case" },
  ],
  note_max_length: 280,
  closed: false,
};

function setup(role: Role, c: Case = kase, extra: Record<string, { status?: number; body?: unknown }> = {}) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /cases/c-1": { body: c },
    "GET /cases/c-1/timeline": { body: [] },
    "GET /cases/c-1/reply-templates": { body: templates },
    "POST /cases/c-1/staff-reply": { body: { sent: true } },
    "POST /cases/c-1/close": { body: { case_id: "c-1", status: "closed", close_reason: "resolved" } },
    ...extra,
  });
}

describe("staff reply panel", () => {
  it("is not shown to customers and fetches no templates", async () => {
    const { calls } = setup("customer");
    renderApp("/cases/c-1");
    await screen.findByText(kase.message);
    expect(screen.queryByText("Reply to the customer")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("reply-templates"))).toBe(false);
  });

  it("previews the template in the case language, labels the note and sends once with a key", async () => {
    const { calls } = setup("location_manager");
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Message"), "looking_into");
    expect(screen.getByLabelText("Preview")).toHaveTextContent("Hum ise dekh rahe hain");
    await user.type(screen.getByLabelText(/Note from our team/), "Rider is nearby");
    await user.click(screen.getByRole("button", { name: "Send to customer" }));
    await screen.findByText("Sent to the customer.");
    const post = calls.find((c) => c.method === "POST" && c.path === "/cases/c-1/staff-reply");
    expect(post?.body).toMatchObject({ template_id: "looking_into", note: "Rider is nearby" });
    expect(typeof (post?.body as { idempotency_key: string }).idempotency_key).toBe("string");
    expect(calls.filter((c) => c.path === "/cases/c-1/staff-reply")).toHaveLength(1);
  });

  it("shows an error, not an empty space, when the messages cannot load", async () => {
    setup("hq_owner", kase, { "GET /cases/c-1/reply-templates": { status: 500, body: { detail: "down" } } });
    renderApp("/cases/c-1");
    expect(await screen.findByRole("heading", { name: "Reply to the customer" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /try again|retry/i })).toBeInTheDocument();
  });

  it("disables send until a template is chosen", async () => {
    setup("hq_owner");
    renderApp("/cases/c-1");
    expect(await screen.findByRole("button", { name: "Send to customer" })).toBeDisabled();
  });

  it("asks to confirm closing, focuses Cancel, and closes only on Yes", async () => {
    const { calls } = setup("hq_owner");
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Reason"), "resolved");
    await user.click(screen.getByRole("button", { name: "Close case…" }));
    const cancel = screen.getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveFocus();
    expect(calls.some((c) => c.path === "/cases/c-1/close")).toBe(false);
    await user.click(cancel);
    expect(calls.some((c) => c.path === "/cases/c-1/close")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Close case…" }));
    await user.click(screen.getByRole("button", { name: "Yes, close the case" }));
    const post = calls.find((c) => c.path === "/cases/c-1/close");
    expect(post?.body).toEqual({ reason: "resolved" });
  });

  it("shows the server's refusal when closing is blocked", async () => {
    setup("hq_owner", kase, {
      "POST /cases/c-1/close": { status: 409, body: { detail: "a remedy on this case is waiting for a decision" } },
    });
    renderApp("/cases/c-1");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Reason"), "duplicate");
    await user.click(screen.getByRole("button", { name: "Close case…" }));
    await user.click(screen.getByRole("button", { name: "Yes, close the case" }));
    expect(await screen.findByText(/waiting for a decision/)).toBeInTheDocument();
  });

  it("shows a closed case without reply controls, with what was sent", async () => {
    setup("location_manager", {
      ...kase,
      closed: true,
      close_reason: "resolved",
      staff_messages: [{ at: "2026-10-25T11:00:00Z", kind: "note", template_id: null, text: "Thanks for waiting", sender_user_id: "u-1" }],
    });
    renderApp("/cases/c-1");
    expect(await screen.findByText(/No further replies can be sent/)).toBeInTheDocument();
    expect(screen.getByText("Thanks for waiting")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send to customer" })).not.toBeInTheDocument();
  });
});

describe("staff reply when an answer is lost", () => {
  type Reply = { status?: number; body?: unknown } | "lost";

  /** One server whose state a test can change. */
  function start(messages: StaffMessage[] = []) {
    const server = { kase: { ...kase, staff_messages: messages } as Case, caseDown: false, templatesDown: false, reply: "lost" as Reply, close: "lost" as Reply };
    const answer = (r: Reply) => {
      if (r === "lost") throw new TypeError("connection reset");
      return r;
    };
    seedSession();
    const { calls } = mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /cases/c-1": () => (server.caseDown ? { status: 503 } : { body: server.kase }),
      "GET /cases/c-1/timeline": { body: [] },
      "GET /cases/c-1/reply-templates": () => (server.templatesDown ? { status: 503 } : { body: templates }),
      "POST /cases/c-1/staff-reply": () => answer(server.reply),
      "POST /cases/c-1/close": () => answer(server.close),
    });
    renderApp("/cases/c-1");
    return { server, posts: () => calls.filter((c) => c.method === "POST"), keys: () => calls.filter((c) => c.path.endsWith("/staff-reply")).map((c) => (c.body as { idempotency_key: string }).idempotency_key) };
  }
  const stored = (over: Partial<StaffMessage> = {}, note = "Rider is nearby"): StaffMessage[] => {
    const m: StaffMessage = { at: "2026-10-25T11:00:00.000001Z", kind: "template", template_id: "looking_into", text: "Hum ise dekh rahe hain", sender_user_id: "u-1", ...over };
    return note ? [m, { ...m, at: m.at.replace("1Z", "2Z"), kind: "note", template_id: null, text: note }] : [m];
  };
  const user = userEvent.setup();
  async function fill() {
    await user.selectOptions(await screen.findByLabelText("Message"), "looking_into");
    await user.type(screen.getByLabelText(/Note from our team/), "Rider is nearby");
  }
  const send = () => user.click(screen.getByRole("button", { name: "Send to customer" }));

  it("says sent only after finding the message on the case, and sends once", async () => {
    const { server, posts } = start();
    await fill();
    server.kase = { ...server.kase, staff_messages: stored() };
    await send();
    expect(await screen.findByText("Sent to the customer.")).toBeInTheDocument();
    expect(screen.getByLabelText(/Note from our team/)).toHaveValue("");
    expect(posts()).toHaveLength(1);
  });

  it("keeps the text and reuses the key when the message is not on the case", async () => {
    const { server, posts, keys } = start();
    await fill();
    await send();
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    expect(screen.queryByText("Sent to the customer.")).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Note from our team/)).toHaveValue("Rider is nearby");
    expect(posts()).toHaveLength(1);
    server.reply = { body: { sent: false } };
    await send();
    expect(await screen.findByText("Sent to the customer.")).toBeInTheDocument();
    expect(keys()[1]).toBe(keys()[0]);
  });

  it.each([
    ["the same message sent earlier", stored(), stored()],
    ["the same message from someone else", [], stored({ sender_user_id: "u-2" })],
    ["another note", [], stored({}, "Something else")],
    ["the same message with no note", [], stored({}, "")],
  ])("does not take %s for this one", async (_what, before, after) => {
    const { server } = start(before);
    await fill();
    server.kase = { ...server.kase, staff_messages: after };
    await send();
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    expect(screen.queryByText("Sent to the customer.")).not.toBeInTheDocument();
  });

  it("stays unknown while the case cannot be read; checking again sends nothing", async () => {
    const { server, posts } = start();
    await fill();
    server.caseDown = true;
    await send();
    expect(await screen.findByText(STILL_UNKNOWN)).toBeInTheDocument();
    expect(screen.getByLabelText(/Note from our team/)).toHaveAttribute("readonly");
    server.caseDown = false;
    server.kase = { ...server.kase, staff_messages: stored() };
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText("Sent to the customer.")).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("explains an edited message whose first version got through, then uses a new key", async () => {
    const { server, keys } = start();
    await fill();
    await send();
    await screen.findByText(NOT_DONE_GUARDED);
    await user.type(screen.getByLabelText(/Note from our team/), " now");
    server.reply = { status: 409, body: { detail: "this key was already used for a different message" } };
    await send();
    expect(await screen.findByText(OTHER_VERSION)).toBeInTheDocument();
    expect(screen.getByLabelText(/Note from our team/)).toHaveValue("Rider is nearby now");
    server.reply = { body: { sent: true } };
    await send();
    expect(await screen.findByText("Sent to the customer.")).toBeInTheDocument();
    expect(keys()[1]).toBe(keys()[0]);
    expect(keys()[2]).not.toBe(keys()[0]);
  });

  it("says the customer did not get it when the case was closed first", async () => {
    const { server } = start();
    await fill();
    server.kase = { ...server.kase, closed: true, close_reason: "duplicate" };
    await send();
    expect(await screen.findByText(CLOSED_FIRST)).toBeInTheDocument();
    expect(await screen.findByText(/No further replies can be sent/)).toBeInTheDocument();
  });

  it("shows a refused note next to its field and moves focus there", async () => {
    const { server } = start();
    server.reply = { status: 422, body: { detail: "a note cannot contain links or addresses" } };
    await fill();
    await send();
    const field = screen.getByLabelText(/Note from our team/);
    expect(await screen.findByText("a note cannot contain links or addresses")).toBeInTheDocument();
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveFocus();
    expect(field).toHaveValue("Rider is nearby");
  });

  it("keeps the typed reply when the page and the message list fail to update", async () => {
    const { server } = start();
    await fill();
    server.templatesDown = true;
    server.kase = { ...server.kase, stage: "received" };
    await act(async () => void window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
    server.caseDown = true;
    await act(async () => void window.dispatchEvent(new Event("focus")));
    expect(screen.getByLabelText("Message")).toHaveValue("looking_into");
    expect(screen.getByLabelText(/Note from our team/)).toHaveValue("Rider is nearby");
  });

  async function closeIt() {
    await user.selectOptions(await screen.findByLabelText("Reason"), "resolved");
    await user.click(screen.getByRole("button", { name: "Close case…" }));
    await user.click(screen.getByRole("button", { name: "Yes, close the case" }));
  }

  it("shows a closed case after a lost answer only if the case says so", async () => {
    const { server, posts } = start();
    await closeIt();
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    server.kase = { ...server.kase, closed: true, close_reason: "resolved" };
    await user.click(screen.getByRole("button", { name: "Close case…" }));
    await user.click(screen.getByRole("button", { name: "Yes, close the case" }));
    expect(await screen.findByText(/^Resolved. No further replies can be sent/)).toBeInTheDocument();
    expect(posts()).toHaveLength(2);
  });

  it("does not call it our close when the reason is another one", async () => {
    const { server } = start();
    await screen.findByLabelText("Reason");
    server.kase = { ...server.kase, closed: true, close_reason: "duplicate" };
    server.caseDown = true;
    await closeIt();
    expect(await screen.findByText(STILL_UNKNOWN)).toBeInTheDocument();
    server.caseDown = false;
    await user.click(screen.getAllByRole("button", { name: "Check again" })[0]);
    expect(await screen.findByText(/^Duplicate of another case. No further replies/)).toBeInTheDocument();
    expect(screen.queryByText(/^Resolved\. /)).not.toBeInTheDocument();
  });
});
