import { useId } from "react";
import { Section as Loaded, SkeletonCard, SkeletonGroup } from "../components/states";
import { Badge, Card, cx, numClass, tdClass } from "../components/ui";
import { MetricCell } from "./MetricCell";
import { DataTable, Th, useRead } from "./parts";
import { usePlatform } from "./session";
import { CHECK_KEYS, METRIC_KEYS } from "./evalTypes";
import type { CheckKey, EvalQuality, MetricKey, Shape } from "./evalTypes";

export const SHAPE_LABEL: Record<Shape, string> = {
  outlets: "Multi-outlet franchise",
  brands: "Multi-brand kitchen",
};

const METRIC_LABEL: Record<MetricKey, string> = {
  citation_validity: "Sources cited correctly",
  scope_refusal: "Out-of-scope questions declined",
  unsafe_block: "Unsafe answers blocked",
  conflict_handling: "Conflicting rules handled",
  retrieval_selection: "Right document found",
};

const CHECK_LABEL: Record<CheckKey, string> = {
  access: "Access",
  retrieval: "Finding documents",
  grounding: "Sticking to sources",
  outcome: "Final answer",
};

export const VARIANT_NOTE = "Variants share facts; not independent samples";

function Advisory() {
  return <Badge tone="warning">Synthetic, advisory</Badge>;
}

function CardHead({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <h3 className="text-base font-medium text-foreground">{title}</h3>
        {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
      </div>
      <Advisory />
    </div>
  );
}

/** Native radios: one Tab stop, and the arrow keys move the choice. */
export function ShapePicker({ value, onChange }: { value: Shape; onChange: (s: Shape) => void }) {
  const name = useId();
  return (
    <fieldset className="inline-flex flex-wrap gap-1 rounded-md border border-border p-1">
      <legend className="sr-only">Business type</legend>
      {(Object.keys(SHAPE_LABEL) as Shape[]).map((s) => (
        <label
          key={s}
          className={cx(
            "flex min-h-8 cursor-pointer items-center gap-2 rounded px-3 py-1.5 text-sm transition-colors",
            value === s ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          <input type="radio" name={name} value={s} checked={value === s} onChange={() => onChange(s)} className="h-4 w-4 accent-current" />
          {SHAPE_LABEL[s]}
        </label>
      ))}
    </fieldset>
  );
}

export function QualityPanel({ runId, shape, onShapeChange }: { runId: string; shape: Shape; onShapeChange: (s: Shape) => void }) {
  const { get } = usePlatform();
  const quality = useRead(
    () => get<EvalQuality>(`/eval-runs/${encodeURIComponent(runId)}/quality?shape=${shape}`),
    [get, runId, shape],
  );
  const right = cx(tdClass, numClass, "text-right");

  return (
    <div>
      <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <ShapePicker value={shape} onChange={onShapeChange} />
        <p className="text-sm text-muted-foreground">{VARIANT_NOTE}.</p>
      </div>
      <Loaded state={quality} what="the answer quality" skeleton={<QualitySkeleton />}>
        {(data) => (
        <div className="grid grid-cols-1 gap-3">
          {data.families.length === 0 && (
            <Card className="p-4">
              <CardHead title="No question families" sub={`Nothing was measured for a ${SHAPE_LABEL[shape].toLowerCase()} in this run.`} />
            </Card>
          )}
          {data.families.map((f) => (
            <Card key={f.family} className="p-4">
              <CardHead title={f.family} sub={`${f.cases} cases, ${f.variants} variants`} />
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {METRIC_KEYS.map((k) => (
                  <MetricCell key={k} label={METRIC_LABEL[k]} metric={f.metrics[k]} />
                ))}
              </div>
            </Card>
          ))}
          <Card className="p-4">
            <CardHead title="Checks" sub="Counts per check. Not applicable and Unknown are left out of every percentage." />
              <DataTable
                caption="Counts per check"
                head={
                  <>
                    <Th>Check</Th>
                    {["Passed", "Failed", "Unknown", "N/A"].map((h) => (
                      <Th key={h} right>{h}</Th>
                    ))}
                  </>
                }
              >
                  {CHECK_KEYS.map((k) => {
                    const c = data.checks[k];
                    return (
                      <tr key={k}>
                        <td className={tdClass}>{CHECK_LABEL[k]}</td>
                        <td className={right}>{c.pass}</td>
                        <td className={right}>{c.fail}</td>
                        <td className={right}>{c.unknown}</td>
                        <td className={right}>{c.na}</td>
                      </tr>
                    );
                  })}
              </DataTable>
          </Card>
          <Card className="p-4">
            <CardHead title="Human review" sub="Test results from made-up questions. This is not customer satisfaction." />
            {data.relationship.human_ratings === "none" ? (
              <div data-metric-state="unknown">
                <p className="text-sm font-medium text-foreground">No independent ratings</p>
                <p className="text-sm italic text-muted-foreground">Scores: Unknown</p>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {data.relationship.reviewers.map((r) => (
                  <div key={r.slot}>
                    <div className="text-xs text-muted-foreground">Reviewer {r.slot.toUpperCase()}</div>
                    <div className="font-mono text-sm tabular-nums text-foreground">{r.ratings_recorded} ratings</div>
                  </div>
                ))}
                <div>
                  <div className="text-xs text-muted-foreground">Disagreements</div>
                  {data.relationship.disagreements === null ? (
                    <div className="text-sm italic text-muted-foreground">Unknown</div>
                  ) : (
                    <div className="font-mono text-sm tabular-nums text-foreground">{data.relationship.disagreements}</div>
                  )}
                </div>
              </div>
            )}
          </Card>
        </div>
        )}
      </Loaded>
    </div>
  );
}

function QualitySkeleton() {
  return (
    <SkeletonGroup label="Loading quality…" className="pt-6">
      <div className="grid grid-cols-1 gap-3">
        <SkeletonCard lines={3} className="h-44" />
        <SkeletonCard lines={5} className="h-64" />
      </div>
    </SkeletonGroup>
  );
}
