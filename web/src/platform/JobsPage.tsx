import { Section as Loaded, SkeletonRows } from "../components/states";
import { EmptyState, cx, numClass, tdClass } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { DataTable, PortalHeader, Section, Th, Tile, TileGrid, TileValue, sum, useRead } from "./parts";
import { usePlatform } from "./session";
import type { JobRunRow, SchedulerRunRow } from "./types";

// Platform-level runs have no business; they show under this label.
export const PLATFORM_LABEL = "Platform";

const STATUSES = ["ok", "failed", "skipped", "running"] as const;

const count = (rows: Array<{ status: string; run_count: number }>, s: string) => sum(rows.filter((r) => r.status === s), (r) => r.run_count);

function JobTable({ caption, rows }: { caption: string; rows: JobRunRow[] }) {
  const groups = new Map<string, JobRunRow[]>();
  for (const r of rows) {
    const key = `${r.tenant_slug}|${r.job}`;
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  return (
    <DataTable
      caption={caption}
      head={
        <>
          <Th>Business</Th>
          <Th>Job</Th>
          {STATUSES.map((s) => (
            <Th key={s} right>{humanize(s)}</Th>
          ))}
          <Th right>Average time</Th>
          <Th>Last started</Th>
        </>
      }
    >
      {[...groups.entries()].map(([key, own]) => {
        const finished = sum(own, (r) => r.finished_count);
        const ms = finished > 0 ? Math.floor(sum(own, (r) => r.duration_ms_total) / finished) : null;
        const last = own.map((r) => r.last_started_at).filter((x): x is string => !!x).sort().pop() ?? null;
        return (
          <tr key={key}>
            <td className={cx(tdClass, own[0].tenant_slug !== PLATFORM_LABEL && "font-mono")}>{own[0].tenant_slug}</td>
            <td className={tdClass}>{humanize(own[0].job)}</td>
            {STATUSES.map((s) => (
              <td key={s} className={cx(tdClass, numClass, "text-right")}>{count(own, s)}</td>
            ))}
            <td className={cx(tdClass, numClass, "text-right")}>{ms === null ? "n/a" : `${ms} ms`}</td>
            <td className={tdClass}>{formatDateTime(last)}</td>
          </tr>
        );
      })}
    </DataTable>
  );
}

const skeleton = (label: string) => (
  <div className="pt-6">
    <SkeletonRows rows={3} rowClassName="h-12" label={label} />
  </div>
);

export function JobsPage() {
  const { get } = usePlatform();
  const business = useRead(() => get<JobRunRow[]>("/jobs"), [get]);
  const platform = useRead(async () => (await get<SchedulerRunRow[]>("/scheduler-runs")).map((r) => ({ ...r, tenant_slug: PLATFORM_LABEL })), [get]);
  const all = [...(business.data ?? []), ...(platform.data ?? [])];
  // The totals cover both reads, so they need both.
  const both = [business, platform];

  return (
    <>
      <PortalHeader title="Scheduled jobs" subtitle="Recorded runs of the background jobs, summed by business and job. Run history only; this page cannot start or stop a job." />
      <TileGrid>
        <Tile label="Runs" value={<TileValue of={both}>{() => sum(all, (r) => r.run_count)}</TileValue>} />
        <Tile label="Succeeded" value={<TileValue of={both}>{() => count(all, "ok")}</TileValue>} />
        <Tile label="Failed" value={<TileValue of={both}>{() => count(all, "failed")}</TileValue>} />
        <Tile label="Skipped" value={<TileValue of={both}>{() => count(all, "skipped")}</TileValue>} />
      </TileGrid>
      <Section title="Runs for each business">
        <Loaded
          state={business}
          what="the runs for each business"
          skeleton={skeleton("Loading runs for each business…")}
          empty={<EmptyState title="No job runs recorded for a business">Nothing has run yet, or recording is off.</EmptyState>}
        >
          {(rows) => <JobTable caption="Job runs for each business" rows={rows} />}
        </Loaded>
      </Section>
      <Section title="Runs for the whole platform">
        <Loaded
          state={platform}
          what="the platform runs"
          skeleton={skeleton("Loading platform runs…")}
          empty={<EmptyState title="No platform job runs recorded">Nothing has run yet, or recording is off.</EmptyState>}
        >
          {(rows) => <JobTable caption="Job runs for the whole platform" rows={rows} />}
        </Loaded>
      </Section>
    </>
  );
}
