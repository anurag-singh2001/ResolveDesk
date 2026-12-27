import { Section as Loaded, SkeletonRows } from "../components/states";
import { EmptyState, cx, numClass, tdClass } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { DataTable, PortalHeader, Section, Th, Tile, TileGrid, TileValue, sum, useRead } from "./parts";
import { usePlatform } from "./session";
import type { AlertRow, ErrorLogRow } from "./types";

export function LogsPage() {
  const { get } = usePlatform();
  const alerts = useRead(() => get<AlertRow[]>("/alerts"), [get]);
  const logs = useRead(() => get<ErrorLogRow[]>("/logs"), [get]);

  return (
    <>
      <PortalHeader title="Logs and alerts" subtitle="Alerts raised by the rule checks, and error counts from the last 14 days. Scrubbed counts only: no messages and no customer data. Nothing here is sent anywhere." />
      <TileGrid>
        <Tile label="Open alerts" value={<TileValue of={[alerts]}>{() => alerts.data!.filter((a) => a.status === "open").length}</TileValue>} />
        <Tile label="Resolved, last 7 days" value={<TileValue of={[alerts]}>{() => alerts.data!.filter((a) => a.status !== "open").length}</TileValue>} />
        <Tile label="Errors, last 14 days" value={<TileValue of={[logs]}>{() => sum(logs.data!, (l) => l.occurrences)}</TileValue>} />
      </TileGrid>
      <Section title="Alerts">
        <Loaded
          state={alerts}
          what="the alerts"
          skeleton={<div className="pt-6"><SkeletonRows rows={3} rowClassName="h-12" label="Loading alerts…" /></div>}
          empty={<EmptyState title="No alerts">No alert is open, and none was resolved in the last 7 days.</EmptyState>}
        >
          {(rows) => (
            <DataTable
              caption="Alerts"
              head={
                <>
                  <Th>Rule</Th>
                  <Th>Where</Th>
                  <Th>Status</Th>
                  <Th right>Value</Th>
                  <Th right>Limit</Th>
                  <Th>Opened</Th>
                  <Th>Last seen</Th>
                </>
              }
            >
              {rows.map((a) => (
                <tr key={`${a.rule}|${a.scope}|${a.opened_at}`}>
                  <td className={tdClass}>{humanize(a.rule)}</td>
                  <td className={cx(tdClass, "font-mono")}>{a.scope}</td>
                  <td className={tdClass}>{humanize(a.status)}</td>
                  <td className={cx(tdClass, numClass, "text-right")}>{a.value}</td>
                  <td className={cx(tdClass, numClass, "text-right")}>{a.threshold}</td>
                  <td className={tdClass}>{formatDateTime(a.opened_at)}</td>
                  <td className={tdClass}>{formatDateTime(a.last_seen_at)}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </Loaded>
      </Section>
      <Section title="Errors">
        <Loaded
          state={logs}
          what="the error counts"
          skeleton={<div className="pt-6"><SkeletonRows rows={5} rowClassName="h-12" label="Loading error counts…" /></div>}
          empty={<EmptyState title="No errors recorded">Nothing has been logged in the last 14 days.</EmptyState>}
        >
          {(rows) => (
            <DataTable
              caption="Error counts, last 14 days"
              head={
                <>
                  <Th>Day</Th>
                  <Th>Service</Th>
                  <Th>Level</Th>
                  <Th>Event</Th>
                  <Th>Error type</Th>
                  <Th right>Count</Th>
                  <Th>Last</Th>
                </>
              }
            >
              {rows.map((l) => (
                <tr key={`${l.day}|${l.service}|${l.level}|${l.event_code}|${l.error_class}`}>
                  <td className={tdClass}>{l.day}</td>
                  <td className={tdClass}>{l.service}</td>
                  <td className={tdClass}>{humanize(l.level)}</td>
                  <td className={cx(tdClass, "font-mono")}>{l.event_code}</td>
                  <td className={cx(tdClass, "font-mono")}>{l.error_class}</td>
                  <td className={cx(tdClass, numClass, "text-right")}>{l.occurrences}</td>
                  <td className={tdClass}>{formatDateTime(l.last_at)}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </Loaded>
      </Section>
    </>
  );
}
