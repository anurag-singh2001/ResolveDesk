import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { DecidedBy, PendingApproval } from "../api/types";
import { CHECK_LABELS, durationLabel, isPassFailCheck } from "./approvalLabels";
import { humanize } from "./format";
import { formatPaise } from "./money";

export interface ApprovalFlag {
  tone: "warning" | "danger";
  label: string;
}

/** A voucher worth more than the order it is for (priced before the order total was checked). */
export function voucherAboveOrder(p: Pick<PendingApproval, "action" | "amount_paise" | "order_total_paise">): boolean {
  return (
    p.action === "free_item_voucher" &&
    typeof p.amount_paise === "number" &&
    typeof p.order_total_paise === "number" &&
    p.amount_paise > p.order_total_paise
  );
}

/** What the approvals list shows when a proposal cannot simply be approved. A repeat claimant is
 *  a "needs a person" signal (yellow), not a broken proposal (red). */
export function approvalFlag(p: PendingApproval): ApprovalFlag | null {
  if (p.eligible && !voucherAboveOrder(p)) return null;
  if (voucherAboveOrder(p)) return { tone: "danger", label: "Over the order total" };
  const failed = Object.entries(p.checks ?? {}).filter(([k, v]) => v === false && isPassFailCheck(k, v));
  if (failed.length > 0 && failed.every(([k]) => k === "fair_use_ok")) {
    return { tone: "warning", label: "Needs a person" };
  }
  return { tone: "danger", label: "Checks failed" };
}

/** The most the pending list returns, oldest first. A full list may leave some out. */
export const LIST_LIMIT = 500;

export type Standing =
  | { state: "pending"; proposal: PendingApproval }
  /** Another proposal for the same case is waiting instead. */
  | { state: "replaced"; by: PendingApproval }
  | { state: "decided"; by?: DecidedBy }
  /** Not waiting any more; the reads do not say why. */
  | { state: "closed" };

/** Where a proposal stands, read from the server. `by` is who decided, when that could be read.
 * Throws when that cannot be known: a read failed, or the list is full and ours is not in it. */
export async function readStanding(proposal: Pick<PendingApproval, "proposal_id" | "case_id">): Promise<Standing> {
  const list = await api.approvals(LIST_LIMIT);
  const mine = list.find((p) => p.proposal_id === proposal.proposal_id);
  if (mine) return { state: "pending", proposal: mine };
  if (list.length >= LIST_LIMIT) throw new Error("the pending list is full, so a missing proposal may still be waiting");
  const by = list.find((p) => p.case_id === proposal.case_id);
  if (by) return { state: "replaced", by };
  // "Not waiting" is already certain here, so a failure to read more only means saying less.
  const decided = await api.decision(proposal.proposal_id).catch(() => null);
  if (decided) return { state: "decided", by: decided };
  const c = await api.caseStatus(proposal.case_id).catch(() => null);
  return c?.proposal_id === proposal.proposal_id && c.stage !== "awaiting_approval" ? { state: "decided" } : { state: "closed" };
}

/** The three meanings of a 409 on a proposal; null when `err` is not a 409. "other" is a text this
 * page does not know, so it must not guess what happened. */
export function conflictKind(err: unknown): "waiting" | "settled" | "other" | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  if (err.detail === "waiting for the customer") return "waiting";
  // The server uses these for a decision and for a replacement alike.
  if (err.detail === "already decided" || err.detail === "no longer pending") return "settled";
  return "other";
}

const waiting = (p: PendingApproval) => p.offer?.state === "open";
const needsHq = (p: PendingApproval) => p.checks?.needs_hq === true;

/** True when the two reads would lead a careful approver to a different decision. */
export function differs(a: PendingApproval, b: PendingApproval): boolean {
  return waiting(a) !== waiting(b) || describeChanges(a, b).length > 0;
}

function checkValue(key: string, value: unknown): string {
  if (typeof value === "boolean") return isPassFailCheck(key, value) ? (value ? "now passes" : "now fails") : `is now ${value ? "yes" : "no"}`;
  if (typeof value === "number") return `is now ${key.endsWith("_paise") ? formatPaise(value) : value}`;
  return "changed";
}

/** Null when neither the checks nor their messages changed. Names the ones we have words for. */
function changedChecks(before: PendingApproval, after: PendingApproval): string | null {
  const [was, now] = [before.checks ?? {}, after.checks ?? {}];
  const keys = [...new Set([...Object.keys(was), ...Object.keys(now)])]
    // Has its own sentence below.
    .filter((k) => k !== "needs_hq" && JSON.stringify(was[k]) !== JSON.stringify(now[k]));
  const messages = [...(before.errors ?? [])].sort().join("\n") !== [...(after.errors ?? [])].sort().join("\n");
  if (keys.length === 0 && !messages) return null;
  const named = keys.filter((k) => k in CHECK_LABELS).map((k) => `"${CHECK_LABELS[k]}" ${checkValue(k, now[k])}`);
  return named.length > 0 ? `the checks changed (${named.join(", ")})` : "the checks changed";
}

/** What changed, in words. An open question to the customer is left out: the page explains it. */
export function describeChanges(before: PendingApproval, after: PendingApproval): string[] {
  const out: string[] = [];
  if (before.action !== after.action) out.push(`the action is now ${humanize(after.action).toLowerCase()}`);
  if (before.amount_paise !== after.amount_paise) out.push(`the amount is now ${formatPaise(after.amount_paise)}`);
  if (before.eligible !== after.eligible) out.push(after.eligible ? "the checks now pass" : "the checks no longer pass");
  const checks = changedChecks(before, after);
  if (checks) out.push(checks);
  if (needsHq(before) !== needsHq(after)) out.push(needsHq(after) ? "it now needs HQ approval" : "it no longer needs HQ approval");
  if (before.approval_valid_minutes !== after.approval_valid_minutes && typeof after.approval_valid_minutes === "number") {
    out.push(`an approval is now valid for ${durationLabel(after.approval_valid_minutes)}`);
  }
  return out;
}
