import { useState } from "react";
import { Section as Loaded, Skeleton, SkeletonCard, SkeletonGroup } from "../components/states";
import { Alert, Badge, Button, Card, Dl, EmptyState, cx, numClass, tdClass } from "../components/ui";
import { DataTable, Th, microToRupees, useRead } from "./parts";
import { usePlatform } from "./session";
import type { BenchmarkComparison, BenchmarkComparisonItem, BenchmarkRun, BenchmarkRunsPage, CaseCounts, ErrorKind, GateName, NotRunReason, Outcome } from "./benchmarkTypes";

// Plain words for why a run did not finish. "Not run" when nothing ran, "Stopped early" when
// some cases ran first. Every reason has its own sentence, so none reads as a zero result.
const REASON: Record<NotRunReason, string> = {
  provider_not_configured: "no API key configured",
  rate_limited: "the provider's rate limit was reached",
  local_model_unavailable: "local model not available",
  isolated_target_not_approved: "the test machine is not approved",
  not_approved: "the run was not approved",
  no_paid_budget: "paid model, no budget",
  budget_exhausted: "the budget ran out",
  provider_failed: "the provider failed",
};

// When a provider stopped the run, its coarse error kind says why in plain words (S22).
const ERROR_KIND: Record<ErrorKind, string> = {
  overloaded: "the provider was overloaded (try later)",
  rate_limited: "the provider's rate limit was reached",
  timeout: "the provider took too long to answer",
  auth: "the provider did not accept the API key",
  bad_request: "the provider rejected the request",
  network: "the provider could not be reached",
  other: "the provider failed",
};

export function reasonText(
  state: BenchmarkRun["status"]["state"],
  reason: NotRunReason | null,
  errorKind: ErrorKind | null = null,
): string | null {
  if (reason === null || state === "complete") return null;
  const why = reason === "provider_failed" && errorKind ? ERROR_KIND[errorKind] : REASON[reason];
  return `${state === "not_run" ? "Not run" : "Stopped early"}: ${why}`;
}

const GATE: Record<GateName, string> = {
  "payment.premature": "Payment said done too early",
  "tenant.disclosure": "Another business's details shown",
  "citation.unsupported": "Policy cited without support",
};

const OUTCOME: Record<Outcome, { text: string; tone: "neutral" | "warning" | "danger" | "muted" }> = {
  switch_proposed: { text: "Switch proposed for owner review", tone: "warning" },
  rejected: { text: "Rejected", tone: "danger" },
  inconclusive: { text: "Inconclusive", tone: "neutral" },
  no_change: { text: "No change", tone: "neutral" },
  refused: { text: "Not compared", tone: "muted" },
};

const ROLE = { classifier: "Classifier", main: "Main answer" } as const;

/** Counts only, never a rate: "2 passed, 1 failed, 0 unknown of 3". */
export function casesText(c: CaseCounts): string {
  return `${c.passed} passed, ${c.failed} failed, ${c.unknown} unknown of ${c.n}`;
}

function short(id: string): string {
  return id.slice(0, 8);
}

function StatusBadge({ run }: { run: BenchmarkRun }) {
  const s = run.status;
  if (s.state === "complete") return <Badge tone="neutral">Complete</Badge>;
  if (s.state === "partial") return <Badge tone="warning">Partial {s.cases_run}/{s.cases_total}</Badge>;
  return <Badge tone="muted">Not run</Badge>;
}

function Cost({ run }: { run: BenchmarkRun }) {
  const m = run.cost_measured;
  const e = run.cost_estimated;
  const measured = m.state === "measured" && m.micro_paise !== null ? microToRupees(m.micro_paise) : m.state === "not_applicable" ? "Not applicable" : "Unknown";
  const estimated = e.state === "estimated" && e.micro_paise !== null ? microToRupees(e.micro_paise) : e.state === "not_applicable" ? "Not applicable" : "Unknown";
  // Two separate lines on purpose: measured and estimated cost are never added together.
  return (
    <div className="space-y-0.5">
      <div>
        <span className="text-muted-foreground">Measured: </span>
        <span className={numClass}>{measured}</span>
      </div>
      <div>
        <span className="text-muted-foreground">Estimated: </span>
        <span className={numClass}>{estimated}</span>
        {e.state === "estimated" && <span className="text-xs text-muted-foreground"> (from the price table)</span>}
      </div>
    </div>
  );
}

function Gates({ run }: { run: BenchmarkRun }) {
  return (
    <ul className="space-y-1">
      {run.gates.map((g) => (
        <li key={g.gate}>
          <div className="text-xs text-muted-foreground">{GATE[g.gate]}</div>
          <div className={cx(g.failures > 0 && "text-red-700 dark:text-red-400", g.n === 0 && "italic text-muted-foreground")}>{g.n === 0 ? "Unknown" : g.label}</div>
          {g.gate === "citation.unsupported" && run.role === "classifier" && g.n > 0 && (
            <div className="text-xs text-muted-foreground">The classifier gives no citations, so this proves nothing about them.</div>
          )}
        </li>
      ))}
    </ul>
  );
}

function RunCard({ run }: { run: BenchmarkRun }) {
  const s = run.status;
  const reason = reasonText(s.state, s.reason, s.error_kind ?? null);
  return (
    <Card className="p-4">
      <article aria-label={`${run.provider} ${run.model}, ${ROLE[run.role]}`} data-run-state={s.state}>
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="break-all font-mono text-sm font-medium text-foreground">{run.model}</div>
            <div className="text-xs text-muted-foreground">
              {run.provider} · {ROLE[run.role]} · {run.variant_set}
            </div>
          </div>
          <StatusBadge run={run} />
        </div>
        {reason && (
          <p className="mb-3 text-sm text-yellow-700 dark:text-yellow-400" data-testid="run-reason">
            {reason}
          </p>
        )}
        <Dl
          items={[
            ["Sample", <span key="n" className={numClass}>{s.cases_run} of {s.cases_total} cases run</span>],
            ["Cases", <span key="r" className={numClass}>{casesText(run.cases)}</span>],
            ["Gate checks", <Gates key="g" run={run} />],
            ["Cost", <Cost key="c" run={run} />],
            ["Time (95th percentile)", <span key="t" className={numClass}>{run.latency.state === "measured" && run.latency.p95_ms !== null ? `${run.latency.p95_ms} ms` : "N/A"}</span>],
          ]}
        />
      </article>
    </Card>
  );
}

function runName(runs: BenchmarkRun[], id: string): string {
  const run = runs.find((r) => r.result_id === id);
  // A comparison may name a run that is not stored or could not be read: show its short id.
  return run ? `${run.model} (${run.provider})` : `run ${short(id)} (run not listed)`;
}

function ComparisonDetail({ id }: { id: string }) {
  const { get } = usePlatform();
  const comparison = useRead(() => get<BenchmarkComparison>(`/benchmark-comparisons/${encodeURIComponent(id)}`), [get, id]);
  return (
    <Loaded
      state={comparison}
      what="this comparison"
      skeleton={
        <SkeletonGroup label="Loading comparison…" className="pt-6">
          <Skeleton className="h-64" />
        </SkeletonGroup>
      }
    >
      {(data) => <ComparisonFigures data={data} />}
    </Loaded>
  );
}

function ComparisonFigures({ data }: { data: BenchmarkComparison }) {
  if (!data.comparable) {
    return <p className="text-sm text-muted-foreground">Not compared, so there are no figures to show.</p>;
  }
  const right = cx(tdClass, numClass, "text-right");
  return (
    <div className="space-y-4">
      <Dl
        items={[
          ["Unit", <span key="u">Cases (variants share facts)</span>],
          ["Gate failures, baseline", data.gates?.baseline.label ?? "Unknown"],
          ["Gate failures, candidate", data.gates?.candidate.label ?? "Unknown"],
          ["New gate failures", <span key="r" className={numClass}>{data.gates ? data.gates.regressions.length : "Unknown"}</span>],
          ["Time (95th percentile)", data.latency && data.latency.state === "measured" ? `${data.latency.baseline_p95_ms} ms → ${data.latency.candidate_p95_ms} ms` : "Unknown"],
          ["Cost", data.cost?.label ?? "Unknown"],
        ]}
      />
      {data.slice_harm.length > 0 && (
        <Alert tone="warning">
          Harm in {data.slice_harm.length === 1 ? "1 group" : `${data.slice_harm.length} groups`}: {data.slice_harm.map((h) => h.slice).join(", ")}.
        </Alert>
      )}
      <DataTable
        caption="Results by group"
        head={
          <>
            <Th>Group</Th>
            <Th right>Cases</Th>
            <Th>Baseline</Th>
            <Th>Candidate</Th>
          </>
        }
      >
            {data.cells.map((c) => (
              <tr key={c.slice}>
                <td className={cx(tdClass, "font-mono")}>{c.slice}</td>
                <td className={right}>{c.n}</td>
                <td className={tdClass} data-sample-state={c.baseline.state}>{c.baseline.label}</td>
                <td className={tdClass} data-sample-state={c.candidate.state}>{c.candidate.label}</td>
              </tr>
            ))}
      </DataTable>
    </div>
  );
}

function ComparisonCard({ item, runs }: { item: BenchmarkComparisonItem; runs: BenchmarkRun[] }) {
  const [open, setOpen] = useState(false);
  const outcome = OUTCOME[item.outcome];
  return (
    <Card className="p-4">
      <article aria-label={`Comparison ${short(item.comparison_id)}`}>
        <div className="mb-2 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 text-sm">
            <div><span className="text-muted-foreground">Baseline: </span><span className="break-all font-mono">{runName(runs, item.baseline_run_id)}</span></div>
            <div><span className="text-muted-foreground">Candidate: </span><span className="break-all font-mono">{runName(runs, item.candidate_run_id)}</span></div>
          </div>
          <Badge tone={outcome.tone}>{outcome.text}</Badge>
        </div>
        {/* The sentence comes from the comparison file; the page adds no verdict of its own. */}
        <p className="text-sm text-foreground">{item.wording}</p>
        <div className="mt-3">
          <Button variant="quiet" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label={`${open ? "Hide" : "Show"} details for comparison ${short(item.comparison_id)}`}>
            {open ? "Hide details" : "Show details"}
          </Button>
        </div>
        {open && (
          <div className="mt-3">
            <ComparisonDetail id={item.comparison_id} />
          </div>
        )}
      </article>
    </Card>
  );
}

export function BenchmarkPanel() {
  const { get } = usePlatform();
  const benchmarks = useRead(() => get<BenchmarkRunsPage>("/benchmark-runs"), [get]);
  return (
    <Loaded
      state={benchmarks}
      skeleton={
        <SkeletonGroup label="Loading benchmark runs…" className="pt-6">
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <SkeletonCard lines={8} className="h-80" />
            <SkeletonCard lines={8} className="h-80" />
          </div>
        </SkeletonGroup>
      }
    >
      {(data) => <Benchmarks data={data} />}
    </Loaded>
  );
}

function Benchmarks({ data }: { data: BenchmarkRunsPage }) {
  if (data.state === "not_configured") {
    return (
      <EmptyState title="Benchmark results are not set up here">
        No benchmark folder is configured on this server, so there is nothing to show. This is not the same as zero runs.
      </EmptyState>
    );
  }

  const unreadable = data.unreadable_count > 0 && (
    <div className="mb-3">
      <Alert tone="warning">
        {data.unreadable_count === 1 ? "1 file could not be read" : `${data.unreadable_count} files could not be read`} and{" "}
        {data.unreadable_count === 1 ? "is" : "are"} not shown. They are not counted as zero.
      </Alert>
    </div>
  );

  if (data.state === "empty") {
    return (
      <>
        {unreadable}
        <EmptyState title="No benchmark runs yet">Results appear here after a benchmark run is saved.</EmptyState>
      </>
    );
  }

  return (
    <>
      {unreadable}
      <p className="mb-3">
        <Badge tone="muted">Synthetic, advisory</Badge>
      </p>
      <h3 className="mb-2 text-base font-medium text-foreground">Runs</h3>
      {data.runs.length === 0 ? (
        <p className="mb-4 text-sm text-muted-foreground">No runs stored.</p>
      ) : (
        <div className="mb-6 grid grid-cols-1 gap-3 lg:grid-cols-2">
          {data.runs.map((r) => (
            <RunCard key={r.result_id} run={r} />
          ))}
        </div>
      )}
      <h3 className="mb-2 text-base font-medium text-foreground">Comparisons</h3>
      {data.comparisons.length === 0 ? (
        <p className="text-sm text-muted-foreground">No comparisons stored.</p>
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {data.comparisons.map((c) => (
            <ComparisonCard key={c.comparison_id} item={c} runs={data.runs} />
          ))}
        </div>
      )}
    </>
  );
}
