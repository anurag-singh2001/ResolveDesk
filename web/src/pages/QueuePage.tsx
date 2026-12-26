import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import { useAuth } from "../auth/session";
import { QuestionReviewInbox } from "../components/QuestionReviews";
import type { QueueItem } from "../api/types";
import { RiskBadge } from "../components/badges";
import { FilterBar } from "../components/FilterBar";
import { NoMatch, Section, SkeletonRows } from "../components/states";
import { Badge, Button, EmptyState, PageHeader, inputClass, numClass, tableClass, tableWrapClass, tdClass, thClass, useRetry } from "../components/ui";
import { categoryLabel, humanize, languageLabel } from "../lib/format";
import { formatPaise } from "../lib/money";
import { useApi } from "../lib/useApi";
import { useFilters } from "../lib/useFilters";

/** The server returns at most this many cases, those that waited longest. */
const QUEUE_LIMIT = 100;
const REASONS: [string, string][] = [
  ["escalated", "Escalated"],
  ["awaiting_approval", "Waiting for a decision"],
];

const SORTERS: Record<string, (a: QueueItem, b: QueueItem) => number> = {
  oldest: (a, b) => b.waiting_seconds - a.waiting_seconds,
  newest: (a, b) => a.waiting_seconds - b.waiting_seconds,
  amount_desc: (a, b) => (b.amount_paise ?? -1) - (a.amount_paise ?? -1),
};

function waited(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min`;
  const hours = Math.floor(mins / 60);
  return hours < 24 ? `${hours} h` : `${Math.floor(hours / 24)} d`;
}

const DEFAULTS = { reason: "", outlet: "", category: "", action: "", sort: "oldest", mine: false };

/** Two to a row on a phone and a fixed width above it, so options that load late do not re-wrap
 * the row and push the list. */
function FilterSelect({ label, value, onChange, children }: { label: string; value: string; onChange: (value: string) => void; children: ReactNode }) {
  return (
    <label className="flex min-w-0 grow basis-36 flex-col gap-1 text-sm text-muted-foreground sm:grow-0">
      {label}
      <select className={`${inputClass} min-h-11 py-1.5 sm:min-h-9`} value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
    </label>
  );
}

/** Its own current value too: a case list without it must not blank a filter that is on. */
function choices(values: Array<string | null | undefined>, current: string): string[] {
  return [...new Set([...values, current].filter((v): v is string => Boolean(v)))].sort();
}

/** Cases that need a person, in the caller's scope, oldest wait first (S7.3). */
export function QueuePage() {
  const { me } = useAuth();
  const cats = useApi(() => api.categories(), []);
  // In the address, so /approvals, a shared link, Back and a refresh all show the same list.
  const { values, set } = useFilters(DEFAULTS, {
    reason: ["", ...REASONS.map(([v]) => v)],
    sort: Object.keys(SORTERS),
    category: cats.data ? ["", ...cats.data.categories] : undefined,
  });
  const { reason, outlet, category, action, sort, mine } = values;
  const asked = JSON.stringify([reason, category, mine]);
  const queue = useApi(async () => ({ asked, items: await api.caseQueue({ reason, category, owned_by_me: mine }) }), [asked], { keepPrevious: true });
  const [refreshing, refresh] = useRetry(() => Promise.all([queue.reload(), cats.reload()]));

  const all = queue.data?.items ?? [];
  // Sorting is not a filter: it hides nothing, so clearing keeps it.
  const filtered = Boolean(reason || category || mine || outlet || action);
  const clear = () => set({ reason: "", category: "", mine: false, outlet: "", action: "" });
  // The list is already limited to the caller's scope, so its own outlets are the choices.
  const outlets = choices(all.map((c) => c.location_name), outlet);
  const actions = choices(all.map((c) => c.action), action);
  const rows = all.filter((c) => (!outlet || c.location_name === outlet) && (!action || c.action === action)).sort(SORTERS[sort]);
  // Rows kept from the last filter may stay while the next loads, but an empty list is a claim.
  const unanswered = queue.data !== undefined && queue.data.asked !== asked && rows.length === 0;
  const capped = all.length >= QUEUE_LIMIT;

  return (
    <>
      <PageHeader
        title="Cases to handle"
        subtitle="Remedies to approve and cases passed to staff, oldest first. Only a decision can authorize a payment."
        actions={
          <Button variant="quiet" className="min-h-11 sm:min-h-8" loading={refreshing} busyLabel="Refreshing…" onClick={refresh}>
            Refresh
          </Button>
        }
      />
      {me?.role === "hq_owner" && <QuestionReviewInbox key={me.user_id} />}
      <FilterBar label="Filter cases to handle" active={filtered} onClear={clear}>
        <FilterSelect label="Reason" value={reason} onChange={(v) => set({ reason: v })}>
          <option value="">All reasons</option>
          {REASONS.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect label="Outlet" value={outlet} onChange={(v) => set({ outlet: v })}>
          <option value="">All outlets</option>
          {outlets.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect label="Category" value={category} onChange={(v) => set({ category: v })}>
          <option value="">All categories</option>
          {choices(cats.data?.categories ?? [], category).map((c) => (
            <option key={c} value={c}>
              {humanize(c)}
            </option>
          ))}
          {cats.error != null && <option disabled>Couldn't load. Use Refresh.</option>}
        </FilterSelect>
        <FilterSelect label="Action" value={action} onChange={(v) => set({ action: v })}>
          <option value="">All actions</option>
          {actions.map((a) => (
            <option key={a} value={a}>
              {humanize(a)}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect label="Sort" value={sort} onChange={(v) => set({ sort: v })}>
          <option value="oldest">Oldest first</option>
          <option value="newest">Newest first</option>
          <option value="amount_desc">Highest amount</option>
        </FilterSelect>
        <label className="flex min-h-11 items-center gap-2 self-end text-sm text-muted-foreground sm:min-h-9">
          <input type="checkbox" className="h-6 w-6 accent-current" checked={mine} onChange={(e) => set({ mine: e.target.checked })} />
          Owned by me
        </label>
      </FilterBar>
      <Section
        state={unanswered ? { ...queue, data: undefined, loading: true } : queue}
        what="the cases"
        skeleton={<div className="pt-6"><SkeletonRows rows={6} rowClassName="h-20" label="Loading cases…" /></div>}
        isEmpty={() => rows.length === 0}
        empty={
          filtered ? (
            <NoMatch level={2} title="No cases match these filters" onClear={clear}>
              {capped ? `This looks through the ${QUEUE_LIMIT} cases that have waited longest, not all of them.` : "Try a different reason, outlet or category, or clear the filters."}
            </NoMatch>
          ) : (
            <EmptyState level={2} title="No cases awaiting a decision">Escalated cases and cases waiting for a decision appear here.</EmptyState>
          )
        }
      >
        {() => (
          <>
        <p className="sr-only" aria-live="polite">{rows.length} {rows.length === 1 ? "case" : "cases"} shown</p>
        {capped && <p className="mb-2 text-caption text-muted-foreground">Showing the {QUEUE_LIMIT} cases that have waited longest. More may be waiting.</p>}
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead>
              <tr>
                <th scope="col" className={thClass}>Case</th>
                <th scope="col" className={thClass}>Reason</th>
                <th scope="col" className={thClass}>Waiting</th>
                <th scope="col" className={thClass}>Owner</th>
                <th scope="col" className={thClass}>Language</th>
                <th scope="col" className={`${thClass} text-right`}>Amount</th>
                <th scope="col" className={thClass}><span className="sr-only">Open</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.case_id}>
                  <td className={tdClass}>
                    <div className="font-medium text-foreground">{categoryLabel(c.category)}</div>
                    <div className="font-mono text-xs text-muted-foreground">
                      {c.order_ref ?? "-"}
                      {c.location_name ? ` · ${c.location_name}` : ""}
                    </div>
                  </td>
                  <td className={tdClass}>
                    <Badge tone={c.reason_kind === "escalated" ? "warning" : "purple"}>
                      {c.reason_kind === "escalated" ? "Escalated" : "Waiting for a decision"}
                    </Badge>
                    {c.risk && <span className="ml-2"><RiskBadge risk={c.risk} /></span>}
                    <div className="mt-1 max-w-xs text-xs text-muted-foreground" title={c.reason}>
                      {c.reason_code === "customer_chose" && c.action
                        ? `Customer chose ${humanize(c.action).toLowerCase()} · ${formatPaise(c.amount_paise)}`
                        : c.reason}
                    </div>
                  </td>
                  <td className={`${tdClass} text-muted-foreground`}>{waited(c.waiting_seconds)}</td>
                  <td className={tdClass}>
                    {c.owner_name ? (c.owned_by_me ? `${c.owner_name} (you)` : c.owner_name) : "Unassigned"}
                  </td>
                  <td className={tdClass}>{languageLabel(c.language)}</td>
                  <td className={`${tdClass} text-right font-semibold ${numClass}`}>{c.amount_paise == null ? "-" : formatPaise(c.amount_paise)}</td>
                  <td className={`${tdClass} text-right`}>
                    <Link
                      to={c.proposal_id && c.reason_kind === "awaiting_approval" ? `/approvals/${c.proposal_id}` : `/cases/${c.case_id}`}
                      className="inline-flex min-h-11 min-w-11 items-center justify-end font-medium text-foreground underline underline-offset-2 transition-colors duration-200 hover:text-brand sm:min-h-6 sm:min-w-6"
                    >
                      {c.reason_code === "customer_chose" ? "Review choice" : "Open"}<span className="sr-only"> {categoryLabel(c.category)} on {c.order_ref}</span>
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
          </>
        )}
      </Section>
    </>
  );
}
