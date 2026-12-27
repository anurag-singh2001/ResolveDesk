import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/endpoints";
import type { PendingApproval, Role } from "../api/types";
import { LIST_LIMIT } from "../lib/approvals";
import { NOT_DONE_GUARDED, STILL_UNKNOWN } from "../lib/useAction";
import { SETTLED, STILL_WAITING, UNEXPECTED_CONFLICT } from "../lib/useProposalAction";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { DIFFERENT_QUESTION } from "../components/AskCustomer";
import { OFFLINE, OWN_PROPOSAL, STALE } from "./ApprovalDetailPage";

const proposal: PendingApproval = {
  proposal_id: "p-1",
  case_id: "c-1",
  category: "missing_items",
  action: "refund",
  risk: "high",
  amount_paise: 18050,
  order_ref: "O0000042",
  order_total_paise: 64000,
  reason: "One item on record was not fulfilled.",
  checks: { within_cap: true },
  eligible: true,
  errors: [],
  created_at: new Date(Date.now() - 5 * 60000).toISOString(),
  customer_message: "My fries never came.",
  location_name: "Main Street",
  citations: [],
};
const openOffer: PendingApproval["offer"] = {
  state: "open",
  asked_at: new Date().toISOString(),
  expires_at: new Date(Date.now() + 86400000).toISOString(),
  options: [
    { code: "v", kind: "voucher", amount_paise: 9000 },
    { code: "r", kind: "refund", amount_paise: 7000 },
  ],
};
const approved = { proposal_id: "p-1", decision: "approved", expires_at: "2999-01-01T00:00:00Z", execution: "queued" };
const lost = () => {
  throw new TypeError("connection reset");
};

type Reply = { status?: number; body?: unknown };
type Route = Reply | (() => Reply);

/** One server whose state a test can change. */
function start(routes: Record<string, Route> = {}, first: PendingApproval[] = [proposal]) {
  const server = { pending: first, down: false, stage: "submitted", current: "p-1" };
  seedSession();
  const { calls } = mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /approvals": () => (server.down ? { status: 503 } : { body: server.pending }),
    "GET /cases/c-1": () => ({ body: { id: "c-1", stage: server.stage, proposal_id: server.current, message: "We are checking." } }),
    "GET /cases/c-1/timeline": { body: [] },
    ...routes,
  });
  renderApp("/approvals/p-1");
  return { server, posts: () => calls.filter((c) => c.method === "POST"), calls };
}

const user = userEvent.setup();
async function confirmApprove(note = "") {
  await screen.findByText("My fries never came.");
  if (note) await user.type(screen.getByLabelText("Note (optional)"), note);
  await user.click(screen.getByRole("button", { name: "Approve" }));
}
async function sendApprove(note = "") {
  await confirmApprove(note);
  await user.click(screen.getByRole("button", { name: "Yes, approve" }));
}
const refocus = () => act(async () => void window.dispatchEvent(new Event("focus")));

function goOffline(offline: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(!offline);
  return act(async () => void window.dispatchEvent(new Event(offline ? "offline" : "online")));
}

afterEach(() => vi.restoreAllMocks());

describe("loading the approval", () => {
  it("shows a skeleton and nothing to press while it loads", async () => {
    vi.spyOn(api, "approvals").mockReturnValue(new Promise(() => {}));
    start();
    expect(await screen.findByText("Loading proposal…")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("offers Try again after an error", async () => {
    const { server } = start({ "GET /approvals": () => (server?.down === false ? { body: [proposal] } : { status: 503 }) });
    server.down = true;
    expect(await screen.findByText("We couldn't load this proposal.")).toBeInTheDocument();
    server.down = false;
    await user.click(screen.getByRole("button", { name: /Try again/ }));
    expect(await screen.findByText("My fries never came.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });

  it("does not claim a proposal it never saw was decided", async () => {
    start({}, []);
    expect(await screen.findByRole("heading", { name: "This proposal isn't waiting for a decision" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Approval" })).toBeInTheDocument();
    expect(screen.getByText(/may already have been decided, or it's outside your outlets/)).toBeInTheDocument();
  });

  it("says it may still be waiting when the list is full", async () => {
    start({}, Array.from({ length: LIST_LIMIT }, (_, i) => ({ ...proposal, proposal_id: `x-${i}`, case_id: `cx-${i}` })));
    expect(await screen.findByText(/It may still be waiting/)).toBeInTheDocument();
  });

  it("keeps the approval usable when what the customer was told cannot load", async () => {
    start({ "GET /cases/c-1": { status: 503 } });
    expect(await screen.findByText("We couldn't load what the customer was told.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });
});

describe("stale details", () => {
  it("turns deciding off after a failed refresh, keeps the note, and recovers", async () => {
    const { server } = start();
    await confirmApprove("called the kitchen");
    server.down = true;
    await refocus();
    expect(await screen.findByText(STALE)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(screen.queryByText(/no longer waiting/)).toBeNull();
    server.down = false;
    const again = screen.getAllByRole("button", { name: "Try again" });
    await user.click(again[again.length - 1]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled());
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("called the kitchen");
  });

  it("turns deciding off while offline and says why", async () => {
    start();
    await screen.findByText("My fries never came.");
    await goOffline(true);
    expect(screen.getByText(OFFLINE)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    await goOffline(false);
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled());
  });

  it("closes the confirm step and says what changed", async () => {
    const { server, posts } = start();
    await confirmApprove("fine by me");
    server.pending = [{ ...proposal, eligible: false, amount_paise: 20000 }];
    await refocus();
    expect(await screen.findByText(/changed while it was open: the amount is now ₹200.00, the checks no longer pass/)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(document.body).not.toHaveFocus();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("fine by me");
    expect(posts()).toHaveLength(0);
  });

  it.each([
    [{ checks: { within_cap: false } }, /the checks changed \("Within the allowed limit" now fails\)/],
    [{ checks: { within_cap: true, refundable_paise: 9000 } }, /"Still refundable on this order" is now ₹90.00/],
    [{ checks: { within_cap: true, brand_new_check: false } }, /while it was open: the checks changed\./],
    [{ errors: ["a new reason"] }, /while it was open: the checks changed\./],
  ])("closes the confirm step for any changed check (%#)", async (change, words) => {
    const { server, posts } = start();
    await confirmApprove();
    server.pending = [{ ...proposal, ...change }];
    await refocus();
    expect(await screen.findByText(words)).toBeInTheDocument();
    expect(screen.queryByText(/brand_new_check/)).toBeNull();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(posts()).toHaveLength(0);
  });

  it("leaves the confirm step open when a refresh changes nothing", async () => {
    start();
    await confirmApprove();
    await refocus();
    expect(screen.getByRole("alertdialog")).toHaveTextContent("₹180.50");
  });
});

describe("deciding", () => {
  it("says approved and queued, never sent or paid", async () => {
    start({ "POST /approvals/p-1/decision": { body: approved } });
    await sendApprove();
    expect(await screen.findByText("Approved.")).toBeInTheDocument();
    expect(screen.getByText(/The refund is approved and queued. Nothing is confirmed yet/)).toBeInTheDocument();
    expect(screen.queryByText(/has been sent/)).toBeNull();
  });

  it("sends once on a double click, and shows Sending until the server answers", async () => {
    let answer!: (r: never) => void;
    const decide = vi.spyOn(api, "decide").mockReturnValue(new Promise((r) => (answer = r)));
    start();
    await confirmApprove();
    const yes = screen.getByRole("button", { name: "Yes, approve" });
    fireEvent.click(yes);
    fireEvent.click(yes);
    expect(await screen.findByRole("button", { name: "Sending…" })).toBeInTheDocument();
    expect(screen.queryByText("Approved.")).toBeNull();
    expect(screen.getByRole("button", { name: "Switch remedy" })).toBeDisabled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    await act(async () => answer(approved as never));
    expect(decide).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Approved.")).toBeInTheDocument();
  });

  it("Escape closes the confirm step and gives focus back", async () => {
    start();
    await confirmApprove();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Approve" })).toHaveFocus();
  });

  it("explains why Approve is off for the person who proposed it", async () => {
    start({}, [{ ...proposal, staff_review: { customer_chose: false, proposed_by_me: true, owner_name: null } }]);
    expect(await screen.findByText(OWN_PROPOSAL)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });

  it("does not call a proposal decided when it is waiting for the customer", async () => {
    const { server } = start({
      "POST /approvals/p-1/decision": () => {
        server.pending = [{ ...proposal, offer: openOffer }];
        return { status: 409, body: { detail: "waiting for the customer" } };
      },
    });
    await sendApprove("typed");
    expect(await screen.findByRole("heading", { name: "Waiting for the customer" })).toBeInTheDocument();
    expect(screen.getAllByText(STILL_WAITING)).toHaveLength(1);
    expect(screen.queryByText(SETTLED)).toBeNull();
    expect(screen.getByRole("button", { name: "Reject" })).toBeEnabled();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("typed");
  });

  it("stays neutral on a 409 it does not know, and does not lock", async () => {
    start({ "POST /approvals/p-1/decision": { status: 409, body: { detail: "something new" } } });
    await sendApprove();
    expect(await screen.findByText(UNEXPECTED_CONFLICT)).toBeInTheDocument();
    expect(screen.queryByText("something new")).toBeNull();
    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled());
  });

  it("keeps the note and the buttons after a 422", async () => {
    start({ "POST /approvals/p-1/decision": { status: 422, body: { detail: [{ msg: "note too long" }] } } });
    await sendApprove("a note");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("a note");
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
  });
});

describe("no answer to a decision", () => {
  const answered = (standing: (s: ReturnType<typeof start>["server"]) => void) => {
    const run = start({
      "POST /approvals/p-1/decision": () => {
        standing(run.server);
        return lost();
      },
    });
    return run;
  };

  it("still pending: it has not gone through, and may be sent again", async () => {
    const { posts } = answered(() => {});
    await sendApprove("keep me");
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("keep me");
  });

  it("decided: says so without claiming whose request it was", async () => {
    const { posts } = answered((s) => (s.pending = []));
    await sendApprove();
    expect(await screen.findByText("This proposal has been decided.")).toBeInTheDocument();
    expect(screen.getByText(/can't tell whether it was the one that was saved/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the case" })).toHaveAttribute("href", "/cases/c-1");
    expect(screen.queryByText("Approved.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(posts()).toHaveLength(1);
  });

  it("decided, and the server says by whom: names the saved decision", async () => {
    const run = start({
      "POST /approvals/p-1/decision": () => {
        run.server.pending = [];
        return lost();
      },
      "GET /approvals/p-1/decision": { body: { case_id: "c-1", decision: "rejected", mode: "human", decided_at: "2026-12-27T10:00:00Z", name: "Dev Shah", by_me: false } },
    });
    await sendApprove();
    expect(await screen.findByText(/^Rejected by Dev Shah on /)).toBeInTheDocument();
    expect(screen.getByText(/This is the decision that was saved/)).toBeInTheDocument();
    expect(run.posts()).toHaveLength(1);
  });

  it("replaced: links to the proposal that is waiting now", async () => {
    answered((s) => (s.pending = [{ ...proposal, proposal_id: "p-2" }]));
    await sendApprove();
    expect(await screen.findByRole("link", { name: /Review current proposal/ })).toHaveAttribute("href", "/approvals/p-2");
  });

  it("not waiting, for a reason the case does not show: claims no decision", async () => {
    answered((s) => {
      s.pending = [];
      s.current = "p-9";
    });
    await sendApprove();
    expect(await screen.findByText("This proposal is no longer waiting.")).toBeInTheDocument();
    expect(screen.queryByText("This proposal has been decided.")).toBeNull();
  });

  it("unreadable: stays unknown, offers only another read, and never sends again", async () => {
    const { server, posts } = answered((s) => (s.down = true));
    await sendApprove();
    expect(await screen.findByText(STILL_UNKNOWN)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reject" })).toBeNull();
    expect(screen.getByRole("button", { name: "Switch remedy" })).toBeDisabled();
    server.down = false;
    server.pending = [];
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText("This proposal has been decided.")).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });
});

describe("a proposal that is not waiting", () => {
  it("says who decided it and links to the case", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("location_manager") },
      "GET /approvals": { body: [] },
      "GET /approvals/p-1/decision": { body: { case_id: "c-7", decision: "approved", mode: "auto", decided_at: "2026-12-27T10:00:00Z", name: null, by_me: false } },
    });
    renderApp("/approvals/p-1");
    expect(await screen.findByText(/Approved automatically under your rules on/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the case" })).toHaveAttribute("href", "/cases/c-7");
  });

  it("claims nothing when nobody decided or it is out of scope", async () => {
    seedSession();
    mockFetch({ "GET /me": { body: makeMe("location_manager") }, "GET /approvals": { body: [] } });
    renderApp("/approvals/p-1");
    expect(await screen.findByText(/may already have been decided, or it's outside your outlets/)).toBeInTheDocument();
  });
});

describe("no answer to a switch or a question", () => {
  const alternatives = {
    proposal_id: "p-1",
    current_action: "refund",
    current_amount_paise: 18050,
    alternatives: [{ action: "refund", min_paise: 100, max_paise: 32000, step_paise: 1, needs_hq_above_paise: null, you_can_approve_up_to_paise: 32000 }],
  };
  async function sendSwitch() {
    await user.click(await screen.findByRole("button", { name: "Switch remedy" }));
    await user.type(await screen.findByLabelText("Amount (₹)"), "100");
    await user.type(screen.getByLabelText("Why are you switching?"), "fairer");
    await user.click(screen.getByRole("button", { name: "Review switch" }));
    await user.click(screen.getByRole("button", { name: "Yes, switch" }));
  }
  const switched = (by: Partial<PendingApproval> | null, role: Role = "hq_owner") => {
    const run = start({
      "GET /me": { body: makeMe(role) },
      "GET /approvals/p-1/alternatives": { body: alternatives },
      "POST /approvals/p-1/switch": () => {
        if (by) run.server.pending = [{ ...proposal, proposal_id: "p-2", amount_paise: 10000, ...by }];
        return lost();
      },
    });
    return run;
  };
  it("says a switch above the outlet's limit waits for HQ", async () => {
    switched({ staff_review: mine, checks: { needs_hq: true } }, "location_manager");
    await sendSwitch();
    expect(await screen.findByText(/waits for a senior approver/)).toBeInTheDocument();
  });

  it("reads the allowed amounts again after a refusal", async () => {
    let max = 32000;
    start({
      "GET /approvals/p-1/alternatives": () => ({ body: { ...alternatives, alternatives: [{ ...alternatives.alternatives[0], max_paise: max }] } }),
      "POST /approvals/p-1/switch": () => {
        max = 9000;
        return { status: 422, body: { detail: ["amount must be lower"] } };
      },
    });
    await sendSwitch();
    expect(await screen.findByText(/and ₹90.00/)).toBeInTheDocument();
    expect(screen.queryByText(/and ₹320.00/)).toBeNull();
    expect(screen.getByText("amount must be lower")).toBeInTheDocument();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("100");
  });

  it("does not keep old amounts on screen when reading them again fails", async () => {
    let down = false;
    start({
      "GET /approvals/p-1/alternatives": () => (down ? { status: 503 } : { body: alternatives }),
      "POST /approvals/p-1/switch": () => {
        down = true;
        return { status: 422, body: { detail: ["amount must be lower"] } };
      },
    });
    await sendSwitch();
    expect(await screen.findByText("We couldn't load the other remedies.")).toBeInTheDocument();
    expect(screen.queryByText(/and ₹320.00/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Review switch" })).toBeNull();
  });

  const mine = { customer_chose: false, proposed_by_me: true, owner_name: null };

  it("turns switching off too while the details are known to be old", async () => {
    const { server } = switched(null);
    await user.click(await screen.findByRole("button", { name: "Switch remedy" }));
    await user.type(await screen.findByLabelText("Amount (₹)"), "100");
    server.down = true;
    await refocus();
    expect(await screen.findAllByText(STALE)).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Review switch" })).toBeDisabled();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("100");
  });

  it("recognises this person's own switch", async () => {
    switched({ staff_review: mine });
    await sendSwitch();
    expect(await screen.findByText("Remedy switched.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the new proposal" })).toHaveAttribute("href", "/approvals/p-2");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("does not claim a replacement someone else made", async () => {
    switched({ staff_review: { ...mine, proposed_by_me: false } });
    await sendSwitch();
    expect(await screen.findByText(/Another one for the same case is/)).toBeInTheDocument();
    expect(screen.queryByText("Remedy switched.")).toBeNull();
  });

  it("says a switch has not gone through while the old proposal waits", async () => {
    switched(null);
    await sendSwitch();
    expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
    expect(screen.getByLabelText("Amount (₹)")).toHaveValue("100");
  });

  it("tells waiting from decided when a switch is refused", async () => {
    const { server } = start({
      "GET /approvals/p-1/alternatives": { body: alternatives },
      "POST /approvals/p-1/switch": () => {
        server.pending = [{ ...proposal, offer: openOffer }];
        return { status: 409, body: { detail: "waiting for the customer" } };
      },
    });
    await sendSwitch();
    expect(await screen.findByRole("heading", { name: "Waiting for the customer" })).toBeInTheDocument();
    expect(screen.queryByText(SETTLED)).toBeNull();
  });

  const ask = async () => {
    await user.click(await screen.findByRole("button", { name: "Ask the customer" }));
    await user.click(await screen.findByRole("button", { name: "Review question" }));
    await user.click(screen.getByRole("button", { name: "Yes, ask the customer" }));
  };
  const suggestion = {
    proposal_id: "p-1",
    can_ask: true,
    blocked_reason: null,
    answer_days: 3,
    options: [{ code: "r", action: "refund", amount_paise: 7000 }, { code: "v", action: "free_item_voucher", amount_paise: 9000 }],
  };

  it.each([true, false])("reads whether the question was asked (%s)", async (asked) => {
    const { server } = start({
      "GET /approvals/p-1/ask-customer": { body: suggestion },
      "POST /approvals/p-1/ask-customer": () => {
        if (asked) server.pending = [{ ...proposal, offer: openOffer }];
        return lost();
      },
    });
    await ask();
    expect(screen.queryByText(DIFFERENT_QUESTION)).toBeNull();
    if (asked) {
      expect(await screen.findByRole("heading", { name: "Waiting for the customer" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    } else expect(await screen.findByText(NOT_DONE_GUARDED)).toBeInTheDocument();
  });

  it("does not take someone else's question for this person's own", async () => {
    const { server } = start({
      "GET /approvals/p-1/ask-customer": { body: suggestion },
      "POST /approvals/p-1/ask-customer": () => {
        server.pending = [{ ...proposal, offer: { ...openOffer!, options: [openOffer!.options[0], { code: "r", kind: "refund", amount_paise: 6000 }] } }];
        return lost();
      },
    });
    await ask();
    expect(await screen.findByText(DIFFERENT_QUESTION)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Waiting for the customer" })).toBeInTheDocument();
    expect(screen.queryByText(/The customer can see the two options/)).toBeNull();
  });

  it("reads again whether asking is allowed after a refusal", async () => {
    let allowed = true;
    start({
      "GET /approvals/p-1/ask-customer": () => ({ body: allowed ? suggestion : { ...suggestion, can_ask: false, options: [], blocked_reason: "The policy has changed." } }),
      "POST /approvals/p-1/ask-customer": () => {
        allowed = false;
        return { status: 409, body: { detail: "The options are out of date." } };
      },
    });
    await ask();
    expect(await screen.findByText("The policy has changed.")).toBeInTheDocument();
    expect(screen.getByText("The options are out of date.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Review question" })).toBeNull();
  });

  it("shows a failed reload after asking and keeps deciding off", async () => {
    const { server } = start({
      "GET /approvals/p-1/ask-customer": { body: suggestion },
      "POST /approvals/p-1/ask-customer": () => {
        server.down = true;
        return { body: { proposal_id: "p-1", expires_at: "2999-01-01T00:00:00Z", options: suggestion.options } };
      },
    });
    await ask();
    expect(await screen.findByText(STALE)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
  });
});
