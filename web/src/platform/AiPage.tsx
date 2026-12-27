import { Section as Loaded, Skeleton, SkeletonGroup, SkeletonRows } from "../components/states";
import { EmptyState, cx, numClass, tdClass } from "../components/ui";
import { useFilters } from "../lib/useFilters";
import { DataTable, PortalHeader, Section, Th, Tile, TileGrid, microToRupees, pct, sum, useRead } from "./parts";
import { usePlatform } from "./session";
import type { LlmUsageRow } from "./types";
import { BenchmarkPanel } from "./BenchmarkPanel";
import { EvalRuns } from "./EvalRuns";
import { ProvenanceTable } from "./ProvenanceTable";
import { QualityPanel, SHAPE_LABEL } from "./QualityPanel";
import type { Shape } from "./evalTypes";

function group(rows: LlmUsageRow[], key: (r: LlmUsageRow) => string): Array<[string, LlmUsageRow[]]> {
  const m = new Map<string, LlmUsageRow[]>();
  for (const r of rows) m.set(key(r), [...(m.get(key(r)) ?? []), r]);
  return [...m.entries()];
}

function Stats({ rows }: { rows: LlmUsageRow[] }) {
  const calls = sum(rows, (r) => r.call_count);
  const runs = sum(rows, (r) => r.run_count);
  const right = cx(tdClass, numClass, "text-right");
  return (
    <>
      <td className={right}>{calls}</td>
      <td className={right}>{sum(rows, (r) => r.tokens_in + r.tokens_out)}</td>
      <td className={right}>{microToRupees(sum(rows, (r) => r.cost_micro_paise))}</td>
      <td className={right}>{calls > 0 ? `${Math.floor(sum(rows, (r) => r.latency_ms_total) / calls)} ms` : "n/a"}</td>
      <td className={right}>{pct(sum(rows, (r) => r.failure_count), calls)}</td>
      <td className={right}>{pct(sum(rows.filter((r) => r.outcome === "fallback_used"), (r) => r.run_count), runs)}</td>
    </>
  );
}

function Head({ first }: { first: string[] }) {
  return (
    <>
      {first.map((h) => (
        <Th key={h}>{h}</Th>
      ))}
      {["Calls", "Tokens", "Est. cost", "Average time", "Failure rate", "Fallback rate"].map((h) => (
        <Th key={h} right>{h}</Th>
      ))}
    </>
  );
}

function Usage({ rows: all }: { rows: LlmUsageRow[] }) {
  const calls = sum(all, (r) => r.call_count);
  return (
    <>
      <TileGrid>
        <Tile label="Calls" value={calls} />
        <Tile label="Tokens" value={sum(all, (r) => r.tokens_in + r.tokens_out)} />
        <Tile label="Estimated cost" value={microToRupees(sum(all, (r) => r.cost_micro_paise))} />
        <Tile label="Failure rate" value={pct(sum(all, (r) => r.failure_count), calls)} />
      </TileGrid>
      <Section title="By business and provider">
        <DataTable caption="Model calls by business and provider" head={<Head first={["Business", "Provider"]} />}>
          {group(all, (r) => `${r.tenant_slug}|${r.provider}`).map(([key, rows]) => (
            <tr key={key}>
              <td className={cx(tdClass, "font-mono")}>{rows[0].tenant_slug}</td>
              <td className={tdClass}>{rows[0].provider}</td>
              <Stats rows={rows} />
            </tr>
          ))}
        </DataTable>
      </Section>
      <Section title="By day">
        <DataTable caption="Model calls by day" head={<Head first={["Day"]} />}>
          {group(all, (r) => r.day).sort((a, b) => b[0].localeCompare(a[0])).map(([day, rows]) => (
            <tr key={day}>
              <td className={cx(tdClass, "font-mono")}>{day}</td>
              <Stats rows={rows} />
            </tr>
          ))}
        </DataTable>
      </Section>
    </>
  );
}

function UsageSkeleton() {
  return (
    <SkeletonGroup label="Loading model calls…" className="mb-8 pt-6">
      <TileGrid>
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </TileGrid>
      <Skeleton className="mb-3 h-7 w-56" />
      <SkeletonRows rows={5} rowClassName="h-12" />
    </SkeletonGroup>
  );
}

export function AiPage() {
  const { get } = usePlatform();
  const usage = useRead(() => get<LlmUsageRow[]>("/ai-usage"), [get]);

  return (
    <>
      <PortalHeader title="AI performance" subtitle="Model calls summed by business, provider and day. Cost is an estimate from the configured price table; no prompt or reply text is stored." />
      <Loaded
        state={usage}
        what="the model calls"
        skeleton={<UsageSkeleton />}
        empty={<div className="mb-8"><EmptyState level={2} title="No model calls recorded">Nothing has been recorded yet.</EmptyState></div>}
      >
        {(rows) => <Usage rows={rows} />}
      </Loaded>
      <EvalSections />
      <Section title="Model benchmarks" note="Controlled runs of each model on made-up questions. Synthetic, advisory: not customer results, and nothing switches automatically.">
        <BenchmarkPanel />
      </Section>
    </>
  );
}

const SHAPES = Object.keys(SHAPE_LABEL);
const isRunId = (v: string) => /^[a-f0-9]{64}$/.test(v);

// Sprint 20: offline evaluation results and cost/time provenance. Independent of the usage
// summary above, so one failing route never hides the others. The run and the business type are in
// the address, so a link or a refresh shows the same answers.
function EvalSections() {
  const { values, set } = useFilters({ run: "", shape: "outlets" }, { run: isRunId, shape: SHAPES });
  const { run } = values;
  return (
    <>
      <Section title="Evaluation runs" note="Offline test runs on made-up questions. Synthetic, advisory: not customer results.">
        <EvalRuns selected={run || null} onSelect={(id) => set({ run: id })} />
      </Section>
      {run && (
        <Section title="Answer quality" note="Shown for one business type at a time. A percentage appears only with at least 30 samples.">
          <QualityPanel runId={run} shape={values.shape as Shape} onShapeChange={(shape) => set({ shape })} />
        </Section>
      )}
      <Section title="Cost and timing by business" note="Where each figure comes from: cost is an estimate, tokens and times are measured.">
        <ProvenanceTable />
      </Section>
    </>
  );
}
