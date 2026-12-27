import { Link } from "react-router-dom";
import { Section as Loaded, SkeletonRows } from "../components/states";
import { Alert, EmptyState, cx, numClass, tdClass } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { DataTable, PortalHeader, ReadProblem, Section, Th, Tile, TileGrid, TileValue, sum, useRead } from "./parts";
import { usePlatform } from "./session";
import type { ActivityRow, ApprovalCountRow, CaseCountRow, TenantRow } from "./types";

export function HealthPage() {
  const { get } = usePlatform();
  const tenants = useRead(() => get<TenantRow[]>("/tenants"), [get]);
  const cases = useRead(() => get<CaseCountRow[]>("/cases"), [get]);
  const approvals = useRead(() => get<ApprovalCountRow[]>("/approvals"), [get]);
  const activity = useRead(() => get<ActivityRow[]>("/activity"), [get]);

  /** One business's figure from a read that may still be loading or have failed. */
  const cell = <T extends { tenant_slug: string }>(read: { loading: boolean; data: T[] | undefined }, slug: string, show: (rows: T[]) => string | number) =>
    read.data ? show(read.data.filter((r) => r.tenant_slug === slug)) : <span className="font-sans text-muted-foreground">{read.loading ? "Loading…" : "Not loaded"}</span>;

  return (
    <>
      <PortalHeader title="Health" subtitle="Counts per business. No customer names, contact details or message text appear in the portal." />
      <TileGrid>
        <Tile label="Businesses" value={<TileValue of={[tenants]}>{() => tenants.data!.length}</TileValue>} />
        <Tile label="Cases, all time" value={<TileValue of={[cases]}>{() => sum(cases.data!, (r) => r.case_count)}</TileValue>} />
        <Tile label="Approval decisions" value={<TileValue of={[approvals]}>{() => sum(approvals.data!, (r) => r.approval_count)}</TileValue>} />
        <Tile
          label="Businesses with system activity"
          value={<TileValue of={[activity]}>{() => activity.data!.filter((a) => a.last_system_event_at).length}</TileValue>}
        />
      </TileGrid>

      <Section title="Businesses">
        <ReadProblem what="the case counts" state={cases} />
        <ReadProblem what="the approval counts" state={approvals} />
        <ReadProblem what="the last activity" state={activity} />
        <Loaded
          state={tenants}
          what="the businesses"
          skeleton={<div className="pt-6"><SkeletonRows rows={3} rowClassName="h-12" label="Loading businesses…" /></div>}
          empty={<EmptyState title="No businesses yet">Nothing is set up on this platform.</EmptyState>}
        >
          {(rows) => (
            <DataTable
              caption="Businesses"
              head={
                <>
                  <Th>Business</Th>
                  <Th>Pack</Th>
                  <Th right>Cases</Th>
                  <Th right>Approvals</Th>
                  <Th>Last system activity</Th>
                </>
              }
            >
              {rows.map((t) => (
                <tr key={t.tenant_slug}>
                  <td className={cx(tdClass, "font-mono")}>{t.tenant_slug}</td>
                  <td className={tdClass}>{humanize(t.vertical_pack)}</td>
                  <td className={cx(tdClass, numClass, "text-right")}>{cell(cases, t.tenant_slug, (own) => sum(own, (c) => c.case_count))}</td>
                  <td className={cx(tdClass, numClass, "text-right")}>{cell(approvals, t.tenant_slug, (own) => sum(own, (a) => a.approval_count))}</td>
                  <td className={tdClass}>
                    {cell(activity, t.tenant_slug, (own) => (own[0]?.last_system_event_at ? formatDateTime(own[0].last_system_event_at) : "No activity yet"))}
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
        </Loaded>
      </Section>

      <Section title="Alerts">
        <Alert tone="info">Alerts are on the <Link to="/platform/logs" className="underline">Logs and alerts</Link> page.</Alert>
      </Section>
    </>
  );
}
