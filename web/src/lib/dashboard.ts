import type { MetricPoint, MetricsResponse, SampleMetric } from "../api/types";

export const NO_DATA = "No data";

/** Basis points → "12.50%" with integer maths. Null means no data, never 0%. */
export function formatBp(bp: number | null | undefined): string {
  if (bp === null || bp === undefined) return NO_DATA;
  const b = Math.trunc(bp);
  const abs = Math.abs(b);
  return `${b < 0 ? "-" : ""}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}%`;
}

export function formatBpShort(bp: number): string {
  return `${Math.floor(bp / 100)}%`;
}

export function formatMinutes(m: number | null | undefined): string {
  return m === null || m === undefined ? NO_DATA : `${m} min`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-03-09" → "9 Mar", read from the string so no timezone shifts the day. */
export function bucketLabel(iso: string, granularity: "day" | "week"): string {
  const [, m, d] = iso.split("-").map(Number);
  const text = `${d} ${MONTHS[(m ?? 1) - 1]}`;
  return granularity === "week" ? `Week of ${text}` : text;
}

const TZ_ABBR: Record<string, string> = { "Asia/Kolkata": "IST" };

/** Timezone as the response names it, with a short form where known: "Asia/Kolkata (IST)". */
export function timezoneLabel(tz: string): string {
  const abbr = TZ_ABBR[tz];
  return abbr ? `${tz} (${abbr})` : tz;
}

/** True when any bucket holds any activity at all. */
export function hasActivity(res: MetricsResponse | undefined): boolean {
  return !!res?.groups.some((g) =>
    g.points.some((p) => p.cases_opened > 0 || p.orders > 0 || p.decisions > 0 || p.remedy_spend_paise > 0),
  );
}

export interface GroupTotals {
  cases: number;
  remedyPaise: number;
  orders: number;
  revenuePaise: number;
}

/** Sums of integer counters over the period; rates are not summed, they come per bucket. */
export function totalsOf(points: MetricPoint[]): GroupTotals {
  return points.reduce<GroupTotals>(
    (t, p) => ({
      cases: t.cases + p.cases_opened,
      remedyPaise: t.remedyPaise + p.remedy_spend_paise,
      orders: t.orders + p.orders,
      revenuePaise: t.revenuePaise + p.revenue_paise,
    }),
    { cases: 0, remedyPaise: 0, orders: 0, revenuePaise: 0 },
  );
}

// --- Sample sizes (S22) --------------------------------------------------------------------
// The same states as the platform quality view (S20): a rate under the sample floor is
// "too few to judge" with its count, never a percentage; no cases at all is not 0%.

/** The server's floor; this copy is only a fallback for responses that predate it. */
export const DEFAULT_MIN_SAMPLE = 30;
export const NO_ORDERS = "No orders in this period";

export function tooFewText(n: number): string {
  return `Too few cases to judge (n = ${n})`;
}

/** Tenths of a percent → "73.4%", integer maths only. */
export function formatTenths(tenths: number): string {
  return `${Math.floor(tenths / 10)}.${tenths % 10}%`;
}

/** A window rate with its sample size: "90.0% (n = 40)", or the too-few / no-data words. */
export function sampleMetricText(m: SampleMetric): string {
  const n = m.denominator ?? 0;
  if ((m.state === "measured" || m.state === "zero") && m.percent_tenths !== null) return `${formatTenths(m.percent_tenths)} (n = ${n})`;
  if (m.state === "low_sample") return tooFewText(n);
  if (m.state === "not_applicable") return "N/A";
  return NO_DATA;
}

/** One bucket's rate (basis points) with the count it was measured on. */
export function bucketRateText(bp: number | null | undefined, n: number, floor: number): string {
  if (!n || bp === null || bp === undefined) return NO_DATA;
  if (n < floor) return tooFewText(n);
  return `${formatBp(bp)} (n = ${n})`;
}

/** The plotted value: a bucket under the floor is a gap in the line, not a percentage. */
export function plottedRate(bp: number | null | undefined, n: number, floor: number): number | null {
  return bp === null || bp === undefined || n < floor ? null : bp;
}
