import { api } from "../api/endpoints";
import { Button, EmptyState, PageHeader, ScrollRegion, numClass, tableClass, tdClass, thClass, useRetry } from "../components/ui";
import { DEFAULT_MIN_SAMPLE, tooFewText } from "../lib/dashboard";
import { formatPaise } from "../lib/money";
import { Section, SkeletonRows } from "../components/states";
import { useApi } from "../lib/useApi";

/** Basis points → "12.5%" with integer maths. */
function percentFromBp(bp: number | null): string {
  if (bp === null) return "n/a";
  return `${Math.floor(bp / 100)}.${String(bp % 100).padStart(2, "0").slice(0, 1)}%`;
}

function minutes(m: number | null): string {
  return m === null ? "n/a" : `${m} min`;
}

export function InsightsPage() {
  const insights = useApi(() => api.outletInsights(), []);
  const [refreshing, refresh] = useRetry(insights.reload);

  return (
    <>
      <PageHeader
        title="Insights"
        subtitle="How each outlet in your scope did over the last 30 days. Read-only."
        actions={
          <Button type="button" variant="quiet" className="min-h-11 sm:min-h-8" loading={refreshing} busyLabel="Refreshing…" onClick={refresh}>
            Refresh
          </Button>
        }
      />
      <Section
        state={insights}
        what="the outlet figures"
        skeleton={<div className="pt-6"><SkeletonRows rows={6} rowClassName="h-16" label="Loading insights…" /></div>}
        empty={<EmptyState level={2} title="No outlets in your scope">Outlets you are responsible for appear here.</EmptyState>}
      >
        {(data) => (
        <ScrollRegion label="Outlet metrics, last 30 days">
          <table className={tableClass}>
            <caption className="sr-only">Outlet metrics, last 30 days</caption>
            <thead>
              <tr>
                <th scope="col" className={thClass}>Outlet</th>
                <th scope="col" className={`${thClass} text-right`}>Cases opened</th>
                <th scope="col" className={`${thClass} text-right`}>Refunds confirmed</th>
                <th scope="col" className={`${thClass} text-right`}>Refund total</th>
                <th scope="col" className={`${thClass} text-right`}>Vouchers issued</th>
                <th scope="col" className={`${thClass} text-right`}>Voucher total</th>
                <th scope="col" className={`${thClass} text-right`}>Median time to decision</th>
                <th scope="col" className={`${thClass} text-right`}>Repeat customers</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.location_id} className="hover:bg-muted">
                  <th scope="row" className={`${tdClass} text-left font-medium`}>{r.name}</th>
                  <td className={`${tdClass} ${numClass} text-right`}>{r.cases_opened}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{r.refunds_confirmed_count}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(r.refunds_confirmed_paise)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{r.vouchers_issued_count}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(r.vouchers_issued_paise)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{minutes(r.median_decision_minutes)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>
                    {r.orders === 0 ? (
                      "No orders"
                    ) : r.orders < (r.min_sample ?? DEFAULT_MIN_SAMPLE) ? (
                      tooFewText(r.orders)
                    ) : (
                      <>
                        {percentFromBp(r.repeat_rate_bp)}
                        <span className="block text-xs text-muted-foreground">n = {r.orders} orders</span>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
        )}
      </Section>
    </>
  );
}
