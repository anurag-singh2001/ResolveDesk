/** Plain-language names for the approval checks and facts the server sends in `checks`.
 *  One place for every label; an unknown key falls back to Title Case so nothing shows raw. */
export const CHECK_LABELS: Readonly<Record<string, string>> = {
  // pass/fail checks
  fair_use_ok: "Customer within the repeat-claim limit",
  within_cap: "Within the allowed limit",
  order_belongs_to_customer: "Order belongs to this customer",
  // flags
  needs_hq: "Needs HQ approval",
  voucher_uplifted: "Voucher worth more than the refund it replaces",
  // values
  amount_paise: "Amount",
  value_paise: "Voucher value",
  order_total_paise: "Order total",
  max_by_percent_paise: "Most allowed for this order",
  refundable_paise: "Still refundable on this order",
  voucher_max_paise: "Voucher limit",
  replaces_refund_paise: "Refund it replaces",
  voucher_replacement_cap_paise: "Most allowed in place of the refund",
  voucher_uplifts_90d: "Larger vouchers in the last 90 days",
  fair_use_grants_30d: "Remedies granted in the last 30 days",
  fair_use_max_grants_30d: "Repeat-claim limit (30 days)",
  points: "Loyalty points",
};

/** Booleans that describe the proposal rather than pass or fail it: shown as Yes/No facts, never
 *  as a tick or a cross (a "not uplifted" voucher is not a failed check). */
const FACT_FLAGS = new Set(["voucher_uplifted"]);

export function titleCase(key: string): string {
  return key
    .replace(/_paise$/, "")
    .split(/[_\-\s]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join(" ");
}

export function checkLabel(key: string): string {
  return CHECK_LABELS[key] ?? titleCase(key);
}

/** True for a real pass/fail check (gets a tick or a cross); false for facts and flags. */
export function isPassFailCheck(key: string, value: unknown): boolean {
  return typeof value === "boolean" && !key.startsWith("needs_") && !FACT_FLAGS.has(key);
}

const SOURCES: Record<string, string> = {
  delivery_app: "Delivery app",
  pickup_app: "Pickup app",
  pos: "In-store (POS)",
  swiggy: "Swiggy",
  zomato: "Zomato",
};

/** The order's channel as stored on the order (its source system), in words. */
export function orderSourceLabel(source: string | null | undefined): string | null {
  if (!source) return null;
  return SOURCES[source] ?? titleCase(source);
}

/** "4 hours", "1 hour 30 minutes", "45 minutes" for a whole number of minutes from the server. */
export function durationLabel(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  const part = (n: number, unit: string) => `${n} ${unit}${n === 1 ? "" : "s"}`;
  if (h === 0) return part(m, "minute");
  return m === 0 ? part(h, "hour") : `${part(h, "hour")} ${part(m, "minute")}`;
}

export const EXPIRED_TEXT = "Expired, needs a fresh decision";

/** True once a server-stamped expiry has passed. The time itself always comes from the server. */
export function isExpired(expiresAt: string | null | undefined, now: number = Date.now()): boolean {
  if (!expiresAt) return false;
  const t = new Date(expiresAt).getTime();
  return !Number.isNaN(t) && t <= now;
}
