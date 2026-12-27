import type { GroupSummary, MetricGroup, SampleMetric } from "../api/types";
import { Button, Card, ScrollRegion, cx, numClass, tableClass, tdClass, thClass, useRetry } from "../components/ui";
import { NO_ORDERS, sampleMetricText } from "../lib/dashboard";
import { categoryLabel } from "../lib/format";
import { formatPaise } from "../lib/money";

/** One headline rate with its sample size; under the floor it reads "too few", not a percent. */
function RateTile({ label, hint, metric }: { label: string; hint: string; metric: SampleMetric }) {
  return (
    <div className="min-w-0 rounded-md border border-border p-3" data-testid={`rate-${label}`} data-metric-state={metric.state}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cx("mt-1 text-sm font-semibold", metric.state === "measured" || metric.state === "zero" ? `${numClass} text-foreground` : "text-muted-foreground")}>
        {sampleMetricText(metric)}
      </div>
      <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>
    </div>
  );
}

function shareText(s: GroupSummary): string {
  return s.remedy_share_label ?? "No orders";
}

/**
 * Ops-head view (S22): complaint categories by location and remedy spend as a share of revenue,
 * plus the headline rates with their sample sizes. Every figure comes from the server's integer
 * window totals; the browser only lays them out.
 */
export function OpsPanel({ total, rows, days, slaMinutes, rowsNote, onRetryRows }: {
  total: GroupSummary;
  rows: MetricGroup[];
  days: number;
  slaMinutes: number;
  /** Shown in place of the table when there are no rows to show, and why. */
  rowsNote?: string | null;
  /** Reads the rows again, when they failed to load. */
  onRetryRows?: () => unknown;
}) {
  const [retrying, retry] = useRetry(onRetryRows);
  const categories = [...new Set(rows.flatMap((g) => Object.keys(g.summary.cases_by_category)))].sort();
  return (
    <section aria-label="Ops view" data-testid="ops-panel">
      <Card className="p-4">
        <h2 className="text-sm font-semibold text-foreground">Ops view</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Last {days} days, locations in your scope. What customers complain about, where, and what remedies cost.
        </p>
        {total.orders === 0 && total.cases_opened === 0 && total.remedy_spend_paise === 0 ? (
          <p className="mt-4 rounded-md border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground" data-testid="ops-empty">
            {NO_ORDERS}. Try a longer range.
          </p>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="min-w-0 rounded-md border border-border p-3" data-testid="remedy-share">
                <div className="text-xs text-muted-foreground">Remedy spend as share of revenue</div>
                <div className={cx("mt-1 text-sm font-semibold text-foreground", numClass)}>{shareText(total)}</div>
                <div className="mt-0.5 text-xs text-muted-foreground">
                  {formatPaise(total.remedy_spend_paise)} of {formatPaise(total.revenue_paise)} from {total.orders} orders
                </div>
              </div>
              <RateTile label="AI accuracy" hint="AI proposals staff did not override." metric={total.ai_accuracy} />
              <RateTile label="Decisions within SLA" hint={`Decided by a person within ${slaMinutes} minutes.`} metric={total.sla_met} />
              <RateTile label="Repeat rate" hint="Orders from returning customers." metric={total.repeat_rate} />
            </div>
            {rowsNote ? (
              <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
                <p data-testid="ops-rows-note">{rowsNote}</p>
                {onRetryRows && <Button variant="outline" loading={retrying} busyLabel="Trying again…" onClick={retry}>Try again</Button>}
              </div>
            ) : (
            <ScrollRegion label="Complaints and remedies by location table">
              <table className={tableClass}>
                <caption className="sr-only">Complaint categories and remedy share by location</caption>
                <thead>
                  <tr>
                    <th scope="col" className={thClass}>Location</th>
                    {categories.map((c) => (
                      <th key={c} scope="col" className={`${thClass} text-right`}>{categoryLabel(c)}</th>
                    ))}
                    <th scope="col" className={`${thClass} text-right`}>Cases</th>
                    <th scope="col" className={`${thClass} text-right`}>Remedy spend</th>
                    <th scope="col" className={`${thClass} text-right`}>Share of revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((g) => (
                    <tr key={g.id ?? g.name} className="hover:bg-muted">
                      <th scope="row" className={`${tdClass} text-left font-medium`}>{g.name}</th>
                      {categories.map((c) => (
                        <td key={c} className={`${tdClass} ${numClass} text-right`}>{g.summary.cases_by_category[c] ?? 0}</td>
                      ))}
                      <td className={`${tdClass} ${numClass} text-right`}>{g.summary.cases_opened}</td>
                      <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(g.summary.remedy_spend_paise)}</td>
                      <td className={`${tdClass} ${numClass} text-right`}>{shareText(g.summary)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollRegion>
            )}
          </div>
        )}
      </Card>
    </section>
  );
}
