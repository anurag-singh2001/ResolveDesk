import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import type { HomeDayCount, HomeMoneyWindow, HomeResponse, HomeYesterdayGroup, NeedsItem } from "../api/types";
import { Badge, Button, Card, ErrorState, Loading, PageHeader, cx, inputClass, numClass } from "../components/ui";
import { age, channelLabel, formatDateTime } from "../lib/format";
import { dayLabel, lateShareText, needsLink, needsTitle, points, privacyDueText } from "../lib/home";
import { formatPaise } from "../lib/money";
import { Updating } from "../components/states";
import { useApi } from "../lib/useApi";

function Section({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-labelledby={`${id}-title`} data-testid={`home-${id}`}>
      <Card className="p-4">
        <h2 id={`${id}-title`} className="text-sm font-semibold text-foreground">
          {title}
        </h2>
        {note && <p className="mt-0.5 text-xs text-muted-foreground">{note}</p>}
        <div className="mt-3">{children}</div>
      </Card>
    </section>
  );
}

function Quiet({ children, testId }: { children: ReactNode; testId: string }) {
  return (
    <p className="rounded-md border border-dashed border-border px-4 py-5 text-center text-sm text-muted-foreground" data-testid={testId}>
      {children}
    </p>
  );
}

function itemMeta(item: NeedsItem): ReactNode {
  switch (item.kind) {
    case "approval":
      return (
        <>
          {item.order_ref ? `Order ${item.order_ref} · ` : ""}waiting {age(item.since)}
          {item.overdue && (
            <Badge tone="warning" className="ml-2">
              Past decision target
            </Badge>
          )}
        </>
      );
    case "campaign_approval":
      return (
        <>
          {item.budget_paise != null ? `Budget ${formatPaise(item.budget_paise)} · ` : ""}proposal expires {formatDateTime(item.due_at)}
        </>
      );
    case "signal":
      return <>Nobody has picked this up yet</>;
    case "privacy_request":
      return (
        <>
          Target date {formatDateTime(item.due_at)}
          <Badge tone={item.overdue ? "danger" : "muted"} className="ml-2">
            {privacyDueText(item)}
          </Badge>
        </>
      );
  }
}

function NeedsYou({ data }: { data: HomeResponse["needs_you"] }) {
  if (data.items.length === 0) return <Quiet testId="needs-quiet">Nothing needs you right now.</Quiet>;
  return (
    <>
      <ul className="divide-y divide-border" aria-label="Most urgent first">
        {data.items.map((item) => (
          <li key={`${item.kind}-${item.id}`} className="py-2.5 first:pt-0 last:pb-0" data-testid="needs-item" data-kind={item.kind}>
            <Link to={needsLink(item)} className="block min-w-0 rounded-md text-sm font-medium text-foreground underline-offset-2 hover:underline">
              <span className="break-words">{needsTitle(item)}</span>
            </Link>
            <div className="mt-0.5 flex flex-wrap items-center gap-y-1 text-xs text-muted-foreground">{itemMeta(item)}</div>
          </li>
        ))}
      </ul>
      {data.truncated && (
        <p className="mt-3 text-xs text-muted-foreground" data-testid="needs-more">
          Showing the {data.items.length} most urgent of {data.total}.
        </p>
      )}
    </>
  );
}

function CountTile({ label, count, extra }: { label: string; count: HomeDayCount; extra?: string }) {
  const low = count.usual.state === "low_sample";
  return (
    <div className="min-w-0 rounded-md border border-border p-2.5" data-testid={`count-${label}`} data-usual-state={count.usual.state}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cx("mt-0.5 text-lg font-semibold text-foreground", numClass)}>{count.actual}</div>
      <div className={cx("text-xs", low ? "text-muted-foreground" : "text-foreground")}>{count.usual.label}</div>
      {extra && <div className="text-xs text-muted-foreground">{extra}</div>}
    </div>
  );
}

function GroupRow({ group, testId }: { group: HomeYesterdayGroup; testId: string }) {
  return (
    <li data-testid={testId}>
      <h3 className="text-sm font-medium text-foreground">{group.name}</h3>
      <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <CountTile label="Orders" count={group.orders} />
        <CountTile label="Late orders" count={group.late} extra={lateShareText(group.late_share)} />
        <CountTile label="Complaints" count={group.complaints} />
        <CountTile label="Refunds" count={group.refunds} />
      </div>
    </li>
  );
}

function Yesterday({ data, channel, onChannel }: { data: HomeResponse["yesterday"]; channel: string; onChannel: (c: string) => void }) {
  const per = data.group_by === "brand" ? "brand" : "outlet";
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <p className="text-sm text-foreground">{dayLabel(data.date)}</p>
        {data.channels.length > 1 && (
          <label className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
            Channel
            <select className={cx(inputClass, "w-auto py-1")} value={channel} onChange={(e) => onChannel(e.target.value)} data-testid="channel-filter">
              <option value="">All channels</option>
              {data.channels.map((c) => (
                <option key={c} value={c}>
                  {channelLabel(c)}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <ul className="mt-3 space-y-4">
        {data.groups.length > 1 && <GroupRow group={data.total} testId="yesterday-total" />}
        {data.groups.map((g) => (
          <GroupRow key={g.id ?? g.name} group={g} testId="yesterday-group" />
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">
        One row per {per}. Usual is the middle value of the same weekday over the previous 4 weeks; with fewer than {data.min_sample} orders on those days
        the comparison says too few to judge. Late means {data.late_after_minutes} minutes or more past the promised time.
      </p>
    </>
  );
}

function MoneyColumn({ title, w, testId }: { title: string; w: HomeMoneyWindow; testId: string }) {
  return (
    <div className="min-w-0 rounded-md border border-border p-3" data-testid={testId}>
      <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
      <dl className="mt-2 space-y-1.5 text-sm">
        <div className="flex justify-between gap-3">
          <dt className="text-muted-foreground">Refunds ({w.refunds_count})</dt>
          <dd className={numClass}>{formatPaise(w.refunds_paise)}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-muted-foreground">Vouchers ({w.vouchers_count})</dt>
          <dd className={numClass}>{formatPaise(w.vouchers_paise)}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-muted-foreground">Delivery-app deductions</dt>
          <dd className="text-right text-muted-foreground" data-testid="deductions">{w.deductions.label}</dd>
        </div>
        <div className="flex justify-between gap-3 border-t border-border pt-1.5 font-semibold">
          <dt>Confirmed total</dt>
          <dd className={numClass}>{formatPaise(w.total_paise)}</dd>
        </div>
      </dl>
    </div>
  );
}

function FixThisWeek({ data }: { data: HomeResponse["fix_this_week"] }) {
  if (data.state !== "signal" || !data.signal) return <Quiet testId="fix-none">Nothing to fix this week.</Quiet>;
  const s = data.signal;
  return (
    <div data-testid="fix-signal">
      <p className="text-sm font-medium text-foreground">
        {s.location_name ?? "An outlet"}: repeat customers down {points(s.drop_bp)} points
      </p>
      <p className="mt-0.5 text-xs text-muted-foreground">
        {points(s.baseline_bp)}% before ({s.baseline_n} orders), {points(s.recent_bp)}% now ({s.recent_n} orders).
      </p>
      {s.findings.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-foreground" aria-label="What the data shows">
          {s.findings.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      {s.hypotheses.length > 0 && (
        <div className="mt-2 text-sm text-muted-foreground">
          <span className="font-medium">Possible causes (not confirmed):</span>
          <ul className="list-disc pl-5">
            {s.hypotheses.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </div>
      )}
      <Link to={`/growth#signal-${encodeURIComponent(s.id)}`} className="mt-3 inline-block text-sm font-medium text-foreground underline underline-offset-2">
        Open this signal
      </Link>
    </div>
  );
}

/** HQ home (S23.H4): the landing page for HQ and franchisee owners. Four sections from GET /home;
 * every figure is the server's, in the caller's scope. */
export function HomePage() {
  const [channel, setChannel] = useState("");
  const { data, error, loading, refreshing, refreshError, reload } = useApi(() => api.home(channel || null), [channel]);

  return (
    <>
      <PageHeader
        title="Home"
        subtitle="What needs you today, and how yesterday went."
        actions={
          <>
            {data?.demo_data && (
              <Badge tone="warning" className="self-center">
                Demo data
              </Badge>
            )}
            <Button type="button" variant="quiet" onClick={() => void reload()}>
              Refresh
            </Button>
          </>
        }
      />
      {data && <Updating active={refreshing} error={refreshError} onRetry={reload} />}
      {loading && !data ? (
        <Loading label="Loading your home page…" />
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : !data ? null : (
        <div className="space-y-4">
          <Section id="needs" title="Needs you now" note="Most urgent first.">
            <NeedsYou data={data.needs_you} />
          </Section>
          <Section id="yesterday" title="Yesterday">
            <Yesterday data={data.yesterday} channel={channel} onChannel={setChannel} />
          </Section>
          <Section id="money" title="Money lost" note={data.money_lost.channel ? `${channelLabel(data.money_lost.channel)} orders only.` : "Confirmed refunds and issued vouchers."}>
            <div className="grid gap-3 sm:grid-cols-2">
              <MoneyColumn title="Yesterday" w={data.money_lost.yesterday} testId="money-yesterday" />
              <MoneyColumn title="Last 7 days" w={data.money_lost.last_7_days} testId="money-week" />
            </div>
          </Section>
          {data.fix_this_week.state !== "module_off" && (
            <Section id="fix" title="Fix this week" note="The biggest open signal, with the evidence behind it.">
              <FixThisWeek data={data.fix_this_week} />
            </Section>
          )}
        </div>
      )}
    </>
  );
}
