import { api } from "../api/endpoints";
import type { CalendarCampaign } from "../api/types";
import { Section, SkeletonRows } from "../components/states";
import { Alert, Badge, EmptyState, PageHeader, ScrollRegion, tableClass, tdClass, thClass } from "../components/ui";
import { humanize } from "../lib/format";
import { formatPaise } from "../lib/money";
import { useApi } from "../lib/useApi";

type Tone = "neutral" | "success" | "warning" | "danger" | "info" | "purple" | "muted";

// One colour per campaign status. The send words below are separate and are never merged.
const STATUS_TONE: Record<string, Tone> = {
  pending_approval: "warning",
  approved: "info",
  executing: "info",
  sent: "success",
  measured: "purple",
  rejected: "danger",
  expired: "muted",
};
const STATUS_BAR: Record<string, string> = {
  pending_approval: "bg-yellow-700 dark:bg-yellow-400",
  approved: "bg-sky-700 dark:bg-sky-400",
  executing: "bg-sky-700 dark:bg-sky-400",
  sent: "bg-green-700 dark:bg-green-400",
  measured: "bg-purple-700 dark:bg-purple-400",
  rejected: "bg-red-700 dark:bg-red-400",
  expired: "bg-muted-foreground",
};
const LEGEND = ["pending_approval", "approved", "sent", "measured", "rejected", "expired"];
// Every send state, in the order a send moves through them. "sent" is not one of them.
const SEND_ORDER = ["pending", "submitted", "processing", "succeeded", "failed", "unknown", "skipped"];

const dayFmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const day = (iso: string) => dayFmt.format(new Date(iso));

/** Whole-percent position of a time inside the visible range (display only). */
function pctOf(t: number, lo: number, hi: number): number {
  return hi <= lo ? 0 : Math.round(((t - lo) * 100) / (hi - lo));
}

export function sendWords(c: CalendarCampaign): string {
  const parts = SEND_ORDER.filter((k) => (c.send_counts[k] ?? 0) > 0).map((k) => `${c.send_counts[k]} ${k}`);
  return parts.length ? parts.join(" · ") : "none";
}

function Bar({ c, lo, hi }: { c: CalendarCampaign; lo: number; hi: number }) {
  const left = pctOf(new Date(c.start).getTime(), lo, hi);
  const right = pctOf(new Date(c.window_end).getTime(), lo, hi);
  return (
    <div className="relative h-3 w-full min-w-40 rounded bg-border/40" role="img" aria-label={`${humanize(c.status)}, ${day(c.start)} to ${day(c.window_end)}`}>
      <div className={`absolute top-0 h-3 rounded ${STATUS_BAR[c.status] ?? "bg-muted-foreground"}`} style={{ left: `${left}%`, width: `${Math.max(right - left, 2)}%` }} />
    </div>
  );
}

export function GrowthCalendarPage() {
  const calendar = useApi(() => api.growthCalendar(), []);

  return (
    <div>
      <PageHeader
        title="Campaign calendar"
        subtitle="Win-back campaigns in your scope across their measurement windows. Read-only: approve or reject on the Growth page."
      />
      <Section
        state={calendar}
        what="the campaign calendar"
        skeleton={<SkeletonRows rows={4} rowClassName="h-20" label="Loading calendar…" />}
        isEmpty={(d) => d.campaigns.length === 0}
        empty={<EmptyState level={2} title="No campaigns yet">Campaigns show here once a signal has been turned into a proposal.</EmptyState>}
      >
        {(d) => <CalendarBody campaigns={d.campaigns} />}
      </Section>
    </div>
  );
}

function CalendarBody({ campaigns }: { campaigns: CalendarCampaign[] }) {
  const lo = Math.min(...campaigns.map((c) => new Date(c.start).getTime()));
  const hi = Math.max(...campaigns.map((c) => new Date(c.window_end).getTime()));
  const overlap = campaigns.reduce((n, c) => n + c.overlap_customers, 0);
  const capped = campaigns.reduce((n, c) => n + c.frequency_cap_customers, 0);
  return (
    <div className="space-y-4">
      {(overlap > 0 || capped > 0) && (
        <Alert tone="warning">
          Heads up, nothing is blocked: {overlap} customer{overlap === 1 ? "" : "s"} in overlapping campaigns and {capped} inside the 30-day frequency cap. The cap itself is enforced when the audience is built and again at send time.
        </Alert>
      )}
      <ul className="flex flex-wrap gap-2 text-xs" aria-label="Status colours">
        {LEGEND.map((s) => (
          <li key={s}>
            <Badge tone={STATUS_TONE[s]}>{humanize(s)}</Badge>
          </li>
        ))}
      </ul>
        <ScrollRegion label="Campaigns table">
          <table className={tableClass}>
            <caption className="sr-only">Campaigns, their windows, sends and warnings</caption>
            <thead>
              <tr>
                <th scope="col" className={thClass}>Campaign</th>
                <th scope="col" className={thClass}>Status</th>
                <th scope="col" className={thClass}>Window</th>
                <th scope="col" className={thClass}>Audience</th>
                <th scope="col" className={thClass}>Budget</th>
                <th scope="col" className={thClass}>Sends</th>
                <th scope="col" className={thClass}>Warnings</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.map((c) => (
                <tr key={c.id} data-testid="calendar-row">
                  <th scope="row" className={`${tdClass} text-left font-normal`}>
                    <div className="font-medium">{c.location_name}</div>
                    <div className="text-xs text-muted-foreground">{c.brands.map((b) => b.name).join(", ") || "No brand"}</div>
                  </th>
                  <td className={tdClass}>
                    <Badge tone={STATUS_TONE[c.status] ?? "neutral"}>{humanize(c.status)}</Badge>
                  </td>
                  <td className={tdClass}>
                    <Bar c={c} lo={lo} hi={hi} />
                    <div className="mt-1 text-xs text-muted-foreground">
                      {day(c.start)} to {day(c.window_end)} ({c.window_days} days)
                    </div>
                  </td>
                  <td className={tdClass}>
                    {c.audience_n} <span className="text-xs text-muted-foreground">({c.treatment_n} treated, {c.holdout_n} held out)</span>
                  </td>
                  <td className={tdClass}>{formatPaise(c.budget_paise)}</td>
                  <td className={tdClass}>{sendWords(c)}</td>
                  <td className={tdClass}>
                    <div>{c.overlap_customers} in overlapping campaigns</div>
                    <div>{c.frequency_cap_customers} inside the frequency cap</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
    </div>
  );
}
