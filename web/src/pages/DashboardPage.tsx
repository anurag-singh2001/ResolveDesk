import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { MetricGroup, MetricPoint, MetricsResponse } from "../api/types";
import { Section, Skeleton, SkeletonCard, SkeletonGroup, SkeletonRows, Updating, useDelayed } from "../components/states";
import { Card, ChartLegend, EmptyState, ErrorState, PageHeader, ScrollRegion, cx, numClass, tableClass, tdClass, thClass } from "../components/ui";
import { DEFAULT_MIN_SAMPLE, NO_DATA, NO_ORDERS, bucketLabel, bucketRateText, formatBp, formatBpShort, formatMinutes, hasActivity, plottedRate, timezoneLabel, totalsOf } from "../lib/dashboard";
import { formatPaise, formatPaiseShort } from "../lib/money";
import { useApi } from "../lib/useApi";
import { useHeadingAfterRetry } from "../lib/usePageArrival";
import type { AsyncState } from "../lib/useApi";
import { OpsPanel } from "./OpsPanel";

const PERIODS = [7, 14, 30, 90, 180, 366];

type Row = Record<string, number | string | null>;

interface SeriesDef {
  key: string;
  label: string;
  color: string; // CSS variable, stepped for dark mode in index.css
  nKey?: keyof MetricPoint; // for a rate: the count it was measured on (its sample size)
}

interface ChartDef {
  id: string;
  title: string;
  hint?: string;
  kind: "bar" | "stack" | "line";
  series: SeriesDef[];
  format: (v: number | null) => string;
  tick: (v: number) => string;
  domain?: [number, number];
  reference?: { y: number; label: string };
}

const S1 = "var(--viz-1)";
const S2 = "var(--viz-2)";

function chartsFor(res: MetricsResponse): ChartDef[] {
  const plain = (n: number | null) => (n === null ? NO_DATA : String(n));
  const sla = res.decision_sla_minutes;
  const floor = res.min_sample ?? DEFAULT_MIN_SAMPLE;
  const unit = res.granularity === "week" ? "Weeks" : "Days";
  const gap = `${unit} with fewer than ${floor} cases are not plotted.`;
  return [
    { id: "cases", title: "Cases opened", kind: "bar", series: [{ key: "cases_opened", label: "Cases opened", color: S1 }], format: plain, tick: String },
    {
      id: "remedy",
      title: "Remedy spend",
      hint: "Refunds and vouchers, by when they succeeded.",
      kind: "stack",
      series: [
        { key: "refunds_paise", label: "Refunds", color: S1 },
        { key: "vouchers_paise", label: "Vouchers", color: S2 },
      ],
      format: formatPaise,
      tick: formatPaiseShort,
    },
    {
      id: "decision",
      title: "Median decision time",
      hint: "Minutes from proposal to a person's decision.",
      kind: "line",
      series: [{ key: "median_decision_minutes", label: "Median decision time", color: S1 }],
      format: formatMinutes,
      tick: String,
      reference: { y: sla, label: `SLA ${sla} min` },
    },
    {
      id: "sla",
      title: "Decisions within SLA",
      hint: `Share decided within ${sla} minutes. ${gap}`,
      kind: "line",
      series: [{ key: "sla_met_bp", label: "Within SLA", color: S1, nKey: "decisions" }],
      format: formatBp,
      tick: formatBpShort,
      domain: [0, 10000],
    },
    {
      id: "repeat",
      title: "Repeat rate",
      hint: `Share of orders that were repeats. ${gap.replace("cases", "orders")}`,
      kind: "line",
      series: [{ key: "repeat_rate_bp", label: "Repeat rate", color: S1, nKey: "orders" }],
      format: formatBp,
      tick: formatBpShort,
      domain: [0, 10000],
    },
    {
      id: "ai",
      title: "AI accuracy",
      hint: `Share of AI proposals staff did not override. ${gap}`,
      kind: "line",
      series: [{ key: "ai_accuracy_bp", label: "AI accuracy", color: S1, nKey: "ai_decided" }],
      format: formatBp,
      tick: formatBpShort,
      domain: [0, 10000],
    },
    { id: "orders", title: "Orders", kind: "bar", series: [{ key: "orders", label: "Orders", color: S1 }], format: plain, tick: String },
    { id: "aov", title: "Average order value", kind: "line", series: [{ key: "aov_paise", label: "Average order value", color: S1 }], format: formatPaise, tick: formatPaiseShort },
  ];
}

const RATE_N: Record<string, keyof MetricPoint> = { sla_met_bp: "decisions", repeat_rate_bp: "orders", ai_accuracy_bp: "ai_decided" };

/** Chart rows. A rate under the sample floor is plotted as a gap; its raw value stays for the
 * table and tooltip, which show "too few to judge" with the count instead of a percentage. */
function rowsOf(points: MetricPoint[], granularity: "day" | "week", floor: number): Row[] {
  return points.map((p) => {
    const row: Row = { ...(p as unknown as Row), label: bucketLabel(p.bucket_start, granularity) };
    for (const [key, nKey] of Object.entries(RATE_N)) {
      const bp = p[key as keyof MetricPoint] as number | null;
      row[`${key}__raw`] = bp;
      row[key] = plottedRate(bp, p[nKey] as number, floor);
    }
    return row;
  });
}

/** One cell's text: a rate carries its sample size; other series use the chart's format. */
function cellText(def: ChartDef, s: SeriesDef, r: Row, floor: number): string {
  if (s.nKey) {
    const raw = r[`${s.key}__raw`];
    return bucketRateText(typeof raw === "number" ? raw : null, Number(r[s.nKey] ?? 0), floor);
  }
  const v = r[s.key];
  return def.format(typeof v === "number" ? v : null);
}

function ChartCard({ def, rows, floor }: { def: ChartDef; rows: Row[]; floor: number }) {
  const axis = { fill: "var(--muted-foreground)", fontSize: 11 };
  const common = { data: rows, margin: { top: 8, right: 8, bottom: 0, left: 0 } };
  const parts = [
    <CartesianGrid key="g" stroke="var(--border)" vertical={false} />,
    <XAxis key="x" dataKey="label" tick={axis} tickLine={false} axisLine={{ stroke: "var(--border)" }} minTickGap={24} />,
    <YAxis key="y" tick={axis} tickLine={false} axisLine={false} width={64} tickFormatter={def.tick} domain={def.domain ?? [0, "auto"]} />,
    <Tooltip
      key="t"
      cursor={{ stroke: "var(--border)" }}
      contentStyle={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--foreground)", fontSize: 12 }}
      itemStyle={{ color: "var(--foreground)" }}
      formatter={(v: unknown, name: string, item: { dataKey?: unknown; payload?: Row }) => {
        const s = def.series.find((x) => x.key === item?.dataKey);
        if (s?.nKey && item.payload) return [cellText(def, s, item.payload, floor), name];
        return [def.format(typeof v === "number" ? v : null), name];
      }}
    />,
  ];
  return (
    <Card className="p-4">
      <h2 className="text-sm font-semibold text-foreground">{def.title}</h2>
      {def.hint && <p className="mt-0.5 text-xs text-muted-foreground">{def.hint}</p>}
      <div className="relative mt-3 h-56 w-full" data-testid={`chart-${def.id}`}>
        {/* Out of the page's flow, so the drawn width can never hold the card open when the window shrinks. */}
        <div className="absolute inset-0">
          <ResponsiveContainer width="100%" height="100%">
            {def.kind === "line" ? (
              <LineChart {...common}>
                {parts}
                {def.reference && (
                  <ReferenceLine
                    y={def.reference.y}
                    stroke="var(--muted-foreground)"
                    strokeDasharray="4 4"
                    label={{ value: def.reference.label, fill: "var(--muted-foreground)", fontSize: 11, position: "insideTopRight" }}
                  />
                )}
                {def.series.map((s) => (
                  // connectNulls stays false: a null bucket is a gap, not a zero.
                  <Line
                    key={s.key}
                    dataKey={s.key}
                    name={s.label}
                    stroke={s.color}
                    strokeWidth={2}
                    dot={{ r: 4, stroke: "var(--card)", strokeWidth: 2, fill: s.color }}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            ) : (
              <BarChart {...common}>
                {parts}
                {def.series.map((s) => (
                  <Bar
                    key={s.key}
                    dataKey={s.key}
                    name={s.label}
                    fill={s.color}
                    stackId={def.kind === "stack" ? "a" : undefined}
                    stroke="var(--card)"
                    strokeWidth={def.kind === "stack" ? 2 : 0}
                    radius={def.kind === "stack" ? 0 : [4, 4, 0, 0]}
                    maxBarSize={28}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
      </div>
      {def.series.length > 1 && <ChartLegend items={def.series} />}
      <details className="mt-2 text-xs" data-testid={`table-${def.id}`}>
        <summary className="cursor-pointer py-1 text-muted-foreground hover:text-foreground">Table view</summary>
        <ScrollRegion label={`${def.title} table`} className="mt-2 max-h-64 overflow-y-auto">
          <table className={tableClass}>
            <caption className="sr-only">{def.title} by period</caption>
            <thead>
              <tr>
                <th scope="col" className={thClass}>Period</th>
                {def.series.map((s) => (
                  <th key={s.key} scope="col" className={`${thClass} text-right`}>{s.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={String(r.bucket_start)}>
                  <th scope="row" className={`${tdClass} text-left font-normal`}>{String(r.label)}</th>
                  {def.series.map((s) => (
                    <td key={s.key} className={`${tdClass} ${numClass} text-right`}>{cellText(def, s, r, floor)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
      </details>
    </Card>
  );
}

function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; text: string }[]; onChange: (v: T) => void }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-md border border-border p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={cx("h-10 rounded px-3 text-sm font-medium transition-colors sm:h-8", o.value === value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}
        >
          {o.text}
        </button>
      ))}
    </div>
  );
}

/** Drill-down table: one row per brand or location with period totals; the name drills in. */
function BreakdownTable({ title, groups, onPick }: { title: string; groups: MetricGroup[]; onPick: (g: MetricGroup) => void }) {
  return (
    <section aria-label={title}>
      <h2 className="mb-2 text-sm font-semibold text-foreground">{title}</h2>
      <ScrollRegion label={`${title} table`}>
        <table className={tableClass}>
          <caption className="sr-only">{title}, totals for the period</caption>
          <thead>
            <tr>
              <th scope="col" className={thClass}>Name</th>
              <th scope="col" className={`${thClass} text-right`}>Cases</th>
              <th scope="col" className={`${thClass} text-right`}>Remedy spend</th>
              <th scope="col" className={`${thClass} text-right`}>Orders</th>
              <th scope="col" className={`${thClass} text-right`}>Revenue</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => {
              const t = totalsOf(g.points);
              return (
                <tr key={g.id ?? g.name} className="hover:bg-muted">
                  <th scope="row" className={`${tdClass} text-left font-medium`}>
                    {g.id && groups.length > 1 ? (
                      <button type="button" className="min-h-6 min-w-6 text-left underline underline-offset-2 hover:text-brand" onClick={() => onPick(g)}>
                        {g.name}
                      </button>
                    ) : (
                      g.name
                    )}
                  </th>
                  <td className={`${tdClass} ${numClass} text-right`}>{t.cases}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(t.remedyPaise)}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{t.orders}</td>
                  <td className={`${tdClass} ${numClass} text-right`}>{formatPaise(t.revenuePaise)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollRegion>
    </section>
  );
}

/** In the shape and size of the figures, so nothing moves when they arrive. */
function DashboardSkeleton() {
  return (
    <SkeletonGroup label="Loading dashboard…">
      <div className="space-y-6">
        <Skeleton className="h-4 w-80" />
        <SkeletonCard lines={8} className="h-[44rem] sm:h-[32rem] lg:h-96" />
        <SkeletonCard lines={4} className="h-48" />
        <SkeletonCard lines={6} className="h-72" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {Array.from({ length: 8 }, (_, i) => (
            <SkeletonCard key={i} lines={2} className="h-80" />
          ))}
        </div>
      </div>
    </SkeletonGroup>
  );
}

interface Scope {
  granularity: "day" | "week";
  days: number;
  brandId?: string;
  locationId?: string;
}

/** The figures for one scope. Keyed by brand and location: figures may stay on screen while another
 * period loads, but never under another outlet's name. */
function Figures({ granularity, days, brandId, locationId, locationName, onPickBrand, onPickLocation }: Scope & {
  locationName: string;
  onPickBrand: (g: MetricGroup) => void;
  onPickLocation: (g: MetricGroup) => void;
}) {
  const deps = [granularity, days];
  const keep = { keepPrevious: true };
  const q = { granularity, days, location_id: locationId, brand_id: brandId } as const;
  const main = useApi(async () => ({ days, res: await api.metrics({ ...q, group_by: "none" }) }), deps, keep);
  const byLocation = useApi(() => (locationId ? Promise.resolve(undefined) : api.metrics({ ...q, group_by: "location" })), deps, keep);
  const byBrand = useApi(() => (locationId || brandId ? Promise.resolve(undefined) : api.metrics({ ...q, group_by: "brand" })), deps, keep);

  // The three answers change on screen together: one period throughout, and one move at most. One
  // that takes much longer than the others stops holding them back.
  const live = { main, byLocation, byBrand };
  const settling = [main, byLocation, byBrand].some((s) => s.loading || s.refreshing);
  const late = useDelayed(settling, 3000);
  const shown = useRef(live);
  if (!settling || late) shown.current = live;
  const view = shown.current;

  useHeadingAfterRetry({ loading: view.main.loading, error: view.main.error });
  const res = view.main.data?.res;
  const all = () => Promise.all([main.reload(), byLocation.reload(), byBrand.reload()]);
  // Nothing loaded at all: one message for the page, not the same one three times.
  if (view.main.error != null && !view.byLocation.data && !view.byBrand.data && !view.byLocation.loading && !view.byBrand.loading) {
    const denied = view.main.error instanceof ApiError && [403, 404].includes(view.main.error.status);
    return <ErrorState title="We couldn't load the dashboard." error={view.main.error} onRetry={denied ? undefined : all} />;
  }

  const empty = res !== undefined && !hasActivity(res);
  const floor = res?.min_sample ?? DEFAULT_MIN_SAMPLE;
  const total = res?.groups[0];
  return (
    <>
      {!view.main.loading && <Updating active={settling} />}
      {res && (
        <p className="mb-4 text-xs text-muted-foreground" data-testid="dashboard-meta">
          {res.start} to {res.end} · Times in {timezoneLabel(res.timezone)} · Decision SLA {res.decision_sla_minutes} min
        </p>
      )}
      <div className="space-y-6">
        <Section
          state={view.main}
          sign={false}
          what="the main figures"
          skeleton={<DashboardSkeleton />}
          isEmpty={() => empty}
          empty={<EmptyState level={2} title={NO_ORDERS}>Try a longer range, or another location.</EmptyState>}
        >
          {(m) =>
            total && (
              <OpsPanel
                total={total.summary}
                rows={locationId ? [{ ...total, name: locationName }] : (view.byLocation.data?.groups ?? [])}
                days={m.days}
                slaMinutes={m.res.decision_sla_minutes}
                rowsNote={
                  view.byLocation.error != null
                    ? "Couldn't load the per-location breakdown."
                    : view.byLocation.loading
                      ? "Loading locations…"
                      : null
                }
                onRetryRows={view.byLocation.error != null ? byLocation.reload : undefined}
              />
            )
          }
        </Section>
        {!view.main.loading && !empty && (
          <>
            <Breakdown title="By brand" what="the figures by brand" state={view.byBrand} onPick={onPickBrand} />
            <Breakdown title="By location" what="the figures by location" state={view.byLocation} onPick={onPickLocation} />
          </>
        )}
        {res && !empty && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {chartsFor(res).map((def) => (
              <ChartCard key={def.id} def={def} rows={rowsOf(total?.points ?? [], res.granularity, floor)} floor={floor} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}

function Breakdown({ title, what, state, onPick }: { title: string; what: string; state: AsyncState<MetricsResponse | undefined>; onPick: (g: MetricGroup) => void }) {
  // Not asked for at this level, or nothing to break down.
  if (!state.loading && state.error == null && !state.data?.groups.length) return null;
  return (
    <Section state={state} sign={false} what={what} skeleton={<SkeletonRows rows={3} rowClassName="h-12" label={`Loading ${what}…`} />}>
      {(d) => <BreakdownTable title={title} groups={d?.groups ?? []} onPick={onPick} />}
    </Section>
  );
}

const crumbClass = "min-h-6 min-w-6 break-words text-left underline underline-offset-2 hover:text-foreground";

export function DashboardPage() {
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("days"));
  const days = PERIODS.includes(requested) ? requested : 30;
  // Daily bars over many months are too thin to read, so long periods start weekly.
  const defaultGranularity: "day" | "week" = days > 90 ? "week" : "day";
  const g = params.get("g");
  const granularity = g === "day" || g === "week" ? g : defaultGranularity;
  // Ids go to the server, which can only narrow its own scope by them. Names are display only.
  const brandId = params.get("brand") ?? undefined;
  const locationId = params.get("location") ?? undefined;
  const brandName = params.get("bname") ?? "Brand";
  const locationName = params.get("lname") ?? "Location";

  // Back undoes a drill-down, but does not step through every period tried.
  const set = (changes: Record<string, string | null>, replace = false) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace });
  };

  const scope = JSON.stringify([brandId, locationId]);
  const crumbs = useRef<HTMLElement>(null);
  const lastScope = useRef(scope);
  // The button that changed the scope is gone with it, so its focus moves to where you are now.
  useEffect(() => {
    if (lastScope.current === scope) return;
    lastScope.current = scope;
    if (!document.activeElement || document.activeElement === document.body) crumbs.current?.focus();
  }, [scope]);

  return (
    <div className="viz-root">
      <PageHeader
        title="Dashboard"
        subtitle="Cases, remedies, decisions and orders for the locations in your scope. Read-only."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Segmented label="Granularity" value={granularity} options={[{ value: "day", text: "Day" }, { value: "week", text: "Week" }]} onChange={(v) => set({ g: v === defaultGranularity ? null : v }, true)} />
            <label className="flex items-center gap-2 text-sm text-muted-foreground">
              <span>Period</span>
              <select
                aria-label="Period"
                value={days}
                onChange={(e) => set({ days: e.target.value === "30" ? null : e.target.value }, true)}
                className="h-11 rounded-md border border-input bg-background px-2 text-sm text-foreground sm:h-9"
              >
                {PERIODS.map((d) => (
                  <option key={d} value={d}>Last {d} days</option>
                ))}
              </select>
            </label>
          </div>
        }
      />
      <nav ref={crumbs} tabIndex={-1} aria-label="Drill-down" className="mb-1 flex min-h-6 flex-wrap items-center gap-1.5 text-sm text-muted-foreground [overflow-wrap:anywhere]">
        {brandId || locationId ? (
          <button type="button" className={crumbClass} onClick={() => set({ brand: null, bname: null, location: null, lname: null })}>
            All in scope
          </button>
        ) : (
          <span className="text-foreground">All in scope</span>
        )}
        {brandId && (
          <>
            <span aria-hidden="true">/</span>
            {locationId ? (
              <button type="button" className={crumbClass} onClick={() => set({ location: null, lname: null })}>{brandName}</button>
            ) : (
              <span className="text-foreground">{brandName}</span>
            )}
          </>
        )}
        {locationId && (
          <>
            <span aria-hidden="true">/</span>
            <span className="text-foreground">{locationName}</span>
          </>
        )}
      </nav>
      <Figures
        key={scope}
        granularity={granularity}
        days={days}
        brandId={brandId}
        locationId={locationId}
        locationName={locationName}
        onPickBrand={(b) => b.id && set({ brand: b.id, bname: b.name, location: null, lname: null })}
        onPickLocation={(l) => l.id && set({ location: l.id, lname: l.name })}
      />
    </div>
  );
}
