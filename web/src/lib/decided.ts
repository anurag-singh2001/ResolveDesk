import type { DecidedBy } from "../api/types";
import { formatDateTime } from "./format";

/** "Approved by Asha Rao on 27 Dec 2026, 10:00", for staff. It says who decided, never that money moved. */
export function decidedText(d: DecidedBy): string {
  const when = formatDateTime(d.decided_at);
  if (d.mode === "auto") return `Approved automatically under your rules on ${when}.`;
  const who = d.by_me ? "you" : (d.name ?? "a team member whose account was removed");
  return `${d.decision === "approved" ? "Approved" : "Rejected"} by ${who} on ${when}.`;
}
