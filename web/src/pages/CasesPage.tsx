import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/session";
import { StageBadge } from "../components/badges";
import { FilterBar } from "../components/FilterBar";
import { NoMatch, Section, SkeletonRows } from "../components/states";
import { Card, EmptyState, PageHeader, inputClass } from "../components/ui";
import { categoryLabel, formatDateTime, shortId } from "../lib/format";
import { formatPaise } from "../lib/money";
import { isStaff } from "../lib/roles";
import { STAGE_ORDER, stageMeta } from "../lib/stages";
import { useApi } from "../lib/useApi";
import { useFilters } from "../lib/useFilters";

/** The most the server returns, newest first. */
const CASES_LIMIT = 200;

export function CasesPage() {
  const { me } = useAuth();
  const staff = isStaff(me?.role);
  const cases = useApi(() => api.cases(CASES_LIMIT), []);
  // In the address, so Back from a case, a refresh and a shared link show the same list.
  const { values, set, clear, active } = useFilters({ stage: "" }, { stage: ["", ...STAGE_ORDER] });
  const stage = staff ? values.stage : "";

  const all = cases.data ?? [];
  const rows = all.filter((c) => !stage || c.stage === stage);
  const capped = all.length >= CASES_LIMIT;

  return (
    <>
      <PageHeader
        title={staff ? "Cases" : "My cases"}
        subtitle={staff ? "Every case you can see, newest first." : "Problems you've reported and where they are now."}
      />
      {staff && (
        <FilterBar label="Filter cases" active={active} onClear={clear}>
          <label htmlFor="stage-filter" className="text-sm text-muted-foreground">
            Stage
          </label>
          <select id="stage-filter" className={`${inputClass} min-h-11 !w-48 sm:min-h-9 sm:py-1.5`} value={stage} onChange={(e) => set({ stage: e.target.value })}>
            <option value="">All stages</option>
            {STAGE_ORDER.map((s) => (
              <option key={s} value={s}>
                {stageMeta(s).label}
              </option>
            ))}
          </select>
        </FilterBar>
      )}
      <Section
        state={cases}
        what="the cases"
        skeleton={<div className="pt-6"><SkeletonRows rows={8} rowClassName="h-24 sm:h-[4.4rem]" label="Loading cases…" /></div>}
        isEmpty={() => rows.length === 0}
        empty={
          stage ? (
            <NoMatch level={2} title="No cases at this stage" onClear={clear}>
              {capped ? `This looks through the newest ${CASES_LIMIT} cases, not all of them.` : "Choose another stage, or clear the filters."}
            </NoMatch>
          ) : (
            <EmptyState level={2} title="No cases yet">
              {staff ? "Cases appear here when a customer reports a problem." : "If something goes wrong with an order, report it from the order page."}
            </EmptyState>
          )
        }
      >
        {() => (
          <>
            {staff && <p className="sr-only" aria-live="polite">{rows.length} {rows.length === 1 ? "case" : "cases"} shown</p>}
            {capped && <p className="mb-2 text-caption text-muted-foreground">Showing the newest {CASES_LIMIT} cases. There may be older ones.</p>}
            <Card className="overflow-hidden">
              <ul className="divide-y divide-border">
                {rows.map((c) => (
                  <li key={c.id}>
                    <Link
                      to={`/cases/${c.id}`}
                      className="flex flex-col gap-2 px-4 py-3.5 transition-colors duration-200 hover:bg-muted focus-visible:bg-muted focus-visible:-outline-offset-2 sm:flex-row sm:items-center sm:gap-4"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium text-foreground">{categoryLabel(c.category)}</span>
                          <span className="font-mono text-xs text-muted-foreground">{c.order_ref ?? shortId(c.transaction_id)}</span>
                        </div>
                        <p className="mt-0.5 truncate text-sm text-muted-foreground">{c.message}</p>
                      </div>
                      <div className="flex flex-wrap items-center gap-3 sm:justify-end">
                        {c.amount_paise != null && <span className="font-mono text-sm tabular-nums text-foreground">{formatPaise(c.amount_paise)}</span>}
                        {c.created_at && <span className="hidden font-mono text-xs tabular-nums text-muted-foreground md:inline">{formatDateTime(c.created_at)}</span>}
                        <StageBadge stage={c.stage} />
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          </>
        )}
      </Section>
    </>
  );
}
