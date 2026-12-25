// HQ home (S23) display helpers: where each item links and how it reads. No business rules:
// ranking, counts, comparisons and money all come from GET /home.
import type { NeedsItem, SampleMetric } from "../api/types";
import { humanize } from "./format";
import { formatPaise } from "./money";

/** The exact record an item opens. Campaigns open under their signal on the growth page. */
export function needsLink(item: NeedsItem): string {
  switch (item.kind) {
    case "approval":
      return `/approvals/${encodeURIComponent(item.id)}`;
    case "campaign_approval":
      return `/growth#signal-${encodeURIComponent(item.signal_id ?? item.id)}`;
    case "signal":
      return `/growth#signal-${encodeURIComponent(item.id)}`;
    case "privacy_request":
      return `/privacy-requests#request-${encodeURIComponent(item.id)}`;
  }
}

/** Basis points → "4.5" points, integer maths (same rounding as the growth page). */
export function points(bp: number): string {
  const tenths = Math.floor((Math.abs(bp) + 5) / 10);
  return `${Math.floor(tenths / 10)}.${tenths % 10}`;
}

export function needsTitle(item: NeedsItem): string {
  const where = item.location_name ? ` at ${item.location_name}` : "";
  switch (item.kind) {
    case "approval": {
      const amount = item.amount_paise != null ? ` of ${formatPaise(item.amount_paise)}` : "";
      return `Decide a ${humanize(item.action).toLowerCase()}${amount}${where}`;
    }
    case "campaign_approval":
      return `Win-back campaign waiting for your approval${where}`;
    case "signal":
      return item.drop_bp != null ? `Repeat customers down ${points(item.drop_bp)} points${where}` : `Repeat customers down${where}`;
    case "privacy_request":
      return `Privacy request from ${item.customer_ref ?? "a customer"}`;
  }
}

/** "3 days left" / "Due today" / "2 days past our target": the business's own target date. */
export function privacyDueText(item: NeedsItem): string {
  const d = item.days_left ?? 0;
  if (item.overdue) {
    const late = Math.max(1, Math.abs(d));
    return `${late} ${late === 1 ? "day" : "days"} past our target`;
  }
  if (d <= 0) return "Due today";
  return `${d} ${d === 1 ? "day" : "days"} left`;
}

/** Late orders as a share of yesterday's orders; under the sample floor, words instead. */
export function lateShareText(m: SampleMetric): string {
  if ((m.state === "measured" || m.state === "zero") && m.percent_tenths !== null) {
    return `${Math.floor(m.percent_tenths / 10)}.${m.percent_tenths % 10}% of orders`;
  }
  if (m.state === "low_sample") return "Share: too few to judge";
  return "No orders";
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** "2026-12-24" → "Thursday 24 Dec", read from the string so no timezone shifts the day. */
export function dayLabel(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, (m ?? 1) - 1, d ?? 1)).getUTCDay()];
  return `${weekday} ${d} ${MONTHS[(m ?? 1) - 1]}`;
}
