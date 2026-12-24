import { cx } from "../components/ui";
import type { Metric } from "./evalTypes";

/** Percentage from integer tenths ("734" -> "73.4%"); integer maths only. */
export function tenthsToPercent(tenths: number): string {
  return `${Math.floor(tenths / 10)}.${tenths % 10}%`;
}

// Each non-percentage state has its own words and its own look, so "too few", "Unknown",
// "N/A" and a real zero can never be read as one another or as 0%.
export function metricText(m: Metric): string {
  if (m.state === "measured" && m.percent_tenths !== null) return tenthsToPercent(m.percent_tenths);
  if (m.state === "low_sample") return `n=${m.denominator ?? 0}, too few`;
  if (m.state === "zero") return `0 of ${m.denominator ?? 0}`;
  if (m.state === "not_applicable") return "N/A";
  return "Unknown";
}

const STYLE: Record<string, string> = {
  measured: "font-mono tabular-nums text-foreground",
  zero: "font-mono tabular-nums text-red-700 dark:text-red-400",
  low_sample: "text-yellow-700 dark:text-yellow-400",
  not_applicable: "text-muted-foreground",
  unknown: "italic text-muted-foreground",
};

export function MetricCell({ label, metric }: { label: string; metric: Metric }) {
  const showsPercent = metric.state === "measured" && metric.percent_tenths !== null;
  const state = showsPercent ? "measured" : metric.state === "measured" ? "unknown" : metric.state;
  return (
    <div className="min-w-0" data-metric-state={state}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cx("mt-0.5 text-sm font-medium", STYLE[state])}>{metricText(metric)}</div>
      {showsPercent && metric.numerator !== null && metric.denominator !== null && (
        <div className="font-mono text-xs tabular-nums text-muted-foreground">
          {metric.numerator} of {metric.denominator}
        </div>
      )}
    </div>
  );
}
