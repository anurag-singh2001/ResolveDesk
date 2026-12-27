import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/endpoints";
import type { CohortGroup, SegmentCell, SegmentGroup } from "../api/types";
import { Section, Skeleton, SkeletonCard, SkeletonGroup, SkeletonRows } from "../components/states";
import { Card, ChartLegend, EmptyState, PageHeader, ScrollRegion, numClass, tableClass, tdClass, thClass } from "../components/ui";
import { NO_DATA, formatBp } from "../lib/dashboard";
import { formatPaise, formatPaiseShort } from "../lib/money";
import { useApi } from "../lib/useApi";
import { useFilters } from "../lib/useFilters";

const LABEL: Record<string, string> = {
  new: "New",
  active: "Active",
  loyal: "Loyal",
  at_risk: "At risk",
  lapsed: "Lapsed",
  lapsed_regular: "Lapsed regulars",
  one_and_done: "One-and-done",
};

const HELP: Record<string, string> = {
  new: "First order within the new-customer window.",
  active: "Ordered within the lapsed window.",
  loyal: "Active, and in the top group on both orders and spend.",
  at_risk: "Active, but quiet for more than twice their usual gap between orders.",
  lapsed: "No order since the lapsed cut-off.",
  lapsed_regular: "Lapsed, but were loyal by their history.",
  one_and_done: "Exactly one order, and not a new customer.",
};

const CONTACTABLE_NOTE =
  "Consent granted, a phone number, one customer per phone. It can be higher than a real campaign audience, because the 30-day frequency cap is not applied here.";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthLabel(iso: string): string {
  const [y, m] = iso.split("-");
  return `${MONTHS[Number(m) - 1] ?? m} ${y}`;
}

const num = (v: number | null) => (v === null ? "Hidden" : String(v));

function SegmentTable({ group, minimum }: { group: SegmentGroup; minimum: number }) {
  return (
    <ScrollRegion label={`Segment figures for ${group.name}`}>
      <table className={tableClass} data-testid="segments-table">
        <caption className="sr-only">Segments for {group.name}</caption>
        <thead>
          <tr>
            <th scope="col" className={thClass}>Segment</th>
            <th scope="col" className={`${thClass} text-right`}>Customers</th>
            <th scope="col" className={`${thClass} text-right`}>Share of base</th>
            <th scope="col" className={`${thClass} text-right`}>Average order</th>
            <th scope="col" className={`${thClass} text-right`}>Total spend</th>
            <th scope="col" className={`${thClass} text-right`} title={CONTACTABLE_NOTE}>Can be messaged on WhatsApp*</th>
            <th scope="col" className={`${thClass} text-right`}>Own channel</th>
            <th scope="col" className={`${thClass} text-right`}>Delivery app only</th>
            <th scope="col" className={`${thClass} text-right`}>Delivery app only, not contactable</th>
          </tr>
        </thead>
        <tbody>
          {group.segments.map((c: SegmentCell) => (
            <tr key={c.segment}>
              <th scope="row" className={`${tdClass} text-left font-medium`} title={HELP[c.segment]}>
                {LABEL[c.segment] ?? c.segment}
              </th>
              {c.suppressed ? (
                <td colSpan={8} className={`${tdClass} text-muted-foreground`}>
                  Hidden: fewer than {minimum} customers
                </td>
              ) : (
                <>
                  <td className={`${tdClass} ${numClass} text-right`}>{num(c.in_segment)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatBp(c.share_bp)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{c.aov_paise === null ? NO_DATA : formatPaise(c.aov_paise)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(c.total_spend_paise)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{num(c.contactable_whatsapp)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{num(c.own_channel)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{num(c.aggregator_only)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{num(c.aggregator_only_not_contactable)}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollRegion>
  );
}

const SERIES = [
  { dataKey: "in_segment", name: "Customers", fill: "var(--viz-1)" },
  { dataKey: "contactable", name: "Can be messaged on WhatsApp", fill: "var(--viz-2)" },
];

function SegmentChart({ group }: { group: SegmentGroup }) {
  const axis = { fill: "var(--muted-foreground)", fontSize: 11 };
  // A hidden segment is left out of the chart, not drawn as zero.
  const rows = group.segments
    .filter((c) => !c.suppressed)
    .map((c) => ({ label: LABEL[c.segment] ?? c.segment, in_segment: c.in_segment, contactable: c.contactable_whatsapp }));
  return (
    <Card className="p-4">
      <h2 className="text-sm font-semibold text-foreground">Customers by segment</h2>
      <p className="mt-0.5 text-xs text-muted-foreground">
        Segments overlap, so the bars do not add up to the customer total. The second bar is who you may message on WhatsApp.
      </p>
      <div className="relative mt-3 h-80 w-full" data-testid="chart-segments">
        {/* Out of the page's flow, so the drawn width can never hold the card open when the window shrinks. */}
        <div className="absolute inset-0">
          <ResponsiveContainer width="100%" height="100%">
            {/* Bars lie flat: seven names side by side run into each other on a phone. */}
            <BarChart layout="vertical" data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--border)" horizontal={false} />
              <XAxis type="number" tick={axis} tickLine={false} axisLine={{ stroke: "var(--border)" }} allowDecimals={false} />
              <YAxis type="category" dataKey="label" tick={axis} tickLine={false} axisLine={false} width={96} interval={0} />
              <Tooltip
                cursor={{ fill: "var(--muted)" }}
                contentStyle={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--foreground)", fontSize: 12 }}
                itemStyle={{ color: "var(--foreground)" }}
              />
              {SERIES.map((s) => (
                <Bar key={s.dataKey} {...s} radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <ChartLegend items={SERIES.map((s) => ({ label: s.name, color: s.fill }))} />
      <p className="mt-2 text-xs text-muted-foreground">Total spend per segment: {group.segments.filter((c) => !c.suppressed).map((c) => `${LABEL[c.segment]} ${formatPaiseShort(c.total_spend_paise)}`).join(" · ")}</p>
    </Card>
  );
}

function CohortTable({ group, minimum }: { group: CohortGroup; minimum: number }) {
  return (
    <ScrollRegion label={`Cohort figures for ${group.name}`}>
      <table className={tableClass} data-testid="cohort-table">
        <caption className="sr-only">First-order cohorts for {group.name}</caption>
        <thead>
          <tr>
            <th scope="col" className={thClass}>First order</th>
            <th scope="col" className={`${thClass} text-right`}>Customers</th>
            <th scope="col" className={`${thClass} text-right`}>Ordered again, month 1</th>
            <th scope="col" className={`${thClass} text-right`}>Month 2</th>
            <th scope="col" className={`${thClass} text-right`}>Month 3</th>
          </tr>
        </thead>
        <tbody>
          {group.cohorts.map((r) => (
            <tr key={r.cohort_month}>
              <th scope="row" className={`${tdClass} text-left font-medium`}>{monthLabel(r.cohort_month)}</th>
              {r.suppressed ? (
                <td colSpan={4} className={`${tdClass} text-muted-foreground`}>
                  Hidden: fewer than {minimum} customers
                </td>
              ) : (
                <>
                  <td className={`${tdClass} ${numClass} text-right`}>{r.size}</td>
                  {r.cells.map((c) => (
                    <td key={c.month} className={`${tdClass} ${numClass} text-right`}>
                      {!c.measurable ? "Not yet" : c.return_bp === null ? NO_DATA : `${formatBp(c.return_bp)} (${c.returned})`}
                    </td>
                  ))}
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollRegion>
  );
}

/** In the shape and size of the notes, the chart and the table. */
function SegmentsSkeleton() {
  return (
    <SkeletonGroup label="Loading segments…">
      <div className="space-y-6">
        <SkeletonLines />
        <SkeletonCard lines={3} className="h-[32rem]" />
        <Skeleton className="h-5 w-32" />
        <SkeletonRows rows={8} rowClassName="h-12" />
      </div>
    </SkeletonGroup>
  );
}

function SkeletonLines() {
  return (
    <div className="space-y-1">
      <Skeleton className="h-3" />
      <Skeleton className="h-3" />
      <Skeleton className="h-3 w-3/5" />
    </div>
  );
}

const idOf = (g: { id: string | null }) => g.id ?? "all";

export function SegmentsPage() {
  const segs = useApi(() => api.segments(), []);
  const cohorts = useApi(() => api.cohorts(), []);
  const res = segs.data;
  // In the address, like every filter. Checked once the brands are known.
  const { values, set } = useFilters({ brand: "all" }, { brand: res ? ["all", ...res.groups.map(idOf)] : undefined });

  const group = res?.groups.find((g) => idOf(g) === values.brand) ?? res?.groups[0];
  const cohortGroup = cohorts.data?.groups.find((g) => idOf(g) === (group ? idOf(group) : values.brand));
  const none = res !== undefined && (!group || group.customers === 0);

  return (
    <div className="viz-root">
      <PageHeader
        title="Segments"
        subtitle="Who your customers are, by how they order. Counts only; no names or numbers. Read-only."
        actions={
          // Its room is kept while the brands load.
          <div className="min-h-11 max-w-full sm:min-h-9">
            {res && res.groups.length > 1 && (
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <span>Brand</span>
                <select
                  aria-label="Brand"
                  value={group ? idOf(group) : "all"}
                  onChange={(e) => set({ brand: e.target.value })}
                  className="h-11 min-w-0 max-w-full rounded-md border border-input bg-background px-2 text-sm text-foreground sm:h-9"
                >
                  {res.groups.map((g) => (
                    <option key={idOf(g)} value={idOf(g)}>{g.name}</option>
                  ))}
                </select>
              </label>
            )}
          </div>
        }
      />
      <div className="space-y-6">
        <Section
          state={segs}
          sign={false}
          what="the segments"
          skeleton={<SegmentsSkeleton />}
          isEmpty={() => none}
          empty={<EmptyState level={2} title="No customers with orders yet">Segments appear once customers have placed orders in your scope.</EmptyState>}
        >
          {(d) =>
            group && (
              <div className="space-y-6">
                <p className="text-xs text-muted-foreground" data-testid="segments-meta">
                  {group.customers === null ? `Fewer than ${d.small_cell_min}` : group.customers} customers with orders · lapsed means no order for {d.lapsed_days} days · new means first order in the last {d.new_days} days.
                  Counts include customers who have not agreed to marketing; only the WhatsApp column reflects consent. *{CONTACTABLE_NOTE}
                  {d.cells_hidden_below_min && ` Groups under ${d.small_cell_min} customers are hidden, and some larger figures too, so a hidden one cannot be worked out from the rest.`}
                </p>
                <SegmentChart group={group} />
                <section aria-label="Segment table">
                  <h2 className="mb-2 text-sm font-semibold text-foreground">Segment detail</h2>
                  <SegmentTable group={group} minimum={d.small_cell_min} />
                </section>
              </div>
            )
          }
        </Section>
        {!segs.loading && !none && (
          <section aria-label="Cohorts">
            <h2 className="mb-1 text-sm font-semibold text-foreground">First-order cohorts</h2>
            <p className="mb-2 text-xs text-muted-foreground">Share of each month's new customers who ordered again 1, 2 and 3 months later. "Not yet" means that month is not over.</p>
            <Section
              state={cohorts}
              sign={false}
              what="the cohorts"
              skeleton={<SkeletonRows rows={6} rowClassName="h-12" label="Loading cohorts…" />}
              isEmpty={() => !cohortGroup?.cohorts.length}
              empty={<p className="text-sm text-muted-foreground">No cohorts to show yet.</p>}
            >
              {(d) => cohortGroup && <CohortTable group={cohortGroup} minimum={d.small_cell_min} />}
            </Section>
          </section>
        )}
      </div>
    </div>
  );
}
