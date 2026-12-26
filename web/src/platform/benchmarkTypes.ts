// Shapes of the Sprint 21 benchmark routes (frozen contract, docs/sprints/sprint-21-contract.md).
// Identifiers, counts and short labels only: no prompts, replies or customer text.

export type GateName = "payment.premature" | "tenant.disclosure" | "citation.unsupported";
export type SampleState = "too_few" | "low_sample" | "measured" | "zero" | "unknown";
export type NotRunReason =
  | "provider_not_configured"
  | "rate_limited"
  | "local_model_unavailable"
  | "isolated_target_not_approved"
  | "not_approved"
  | "no_paid_budget"
  | "budget_exhausted"
  | "provider_failed";
/** Coarse label of a provider stop, from the exception type / HTTP status only (S22). */
export type ErrorKind = "overloaded" | "rate_limited" | "timeout" | "auth" | "bad_request" | "network" | "other";
export type Outcome = "switch_proposed" | "rejected" | "inconclusive" | "no_change" | "refused";

export interface BenchmarkStatus {
  state: "complete" | "partial" | "not_run";
  reason: NotRunReason | null;
  error_kind: ErrorKind | null;
  cases_run: number;
  cases_total: number;
  variants_run: number;
  variants_total: number;
}

export interface BenchmarkGate {
  gate: GateName;
  failures: number;
  n: number;
  label: string;
}

/** Case outcomes as counts only; a run shows no rate (comparisons carry the interval rules). */
export interface CaseCounts {
  n: number;
  passed: number;
  failed: number;
  unknown: number;
}

export interface BenchmarkRun {
  result_id: string;
  provider: "stub" | "gemini" | "groq" | "ollama" | "openrouter";
  model: string;
  role: "classifier" | "main";
  pipeline: "specialist" | "baseline";
  variant_set: "core-v1" | "full-v1" | "smoke-v1";
  mode: "stub" | "live";
  labels_version: string;
  status: BenchmarkStatus;
  gates: BenchmarkGate[];
  cases: CaseCounts;
  tokens_in: number;
  tokens_out: number;
  tokens_source: "provider_usage" | "not_applicable" | "unknown";
  cost_measured: { state: "measured" | "not_applicable" | "unknown"; micro_paise: number | null };
  cost_estimated: { state: "estimated" | "not_applicable" | "unknown"; micro_paise: number | null; price_table_version: string | null };
  latency: { state: "measured" | "not_applicable"; p50_ms: number | null; p95_ms: number | null };
}

export interface BenchmarkComparisonItem {
  comparison_id: string;
  baseline_run_id: string;
  candidate_run_id: string;
  comparable: boolean;
  refusal_reasons: string[];
  n_cases: number | null;
  outcome: Outcome;
  wording: string;
}

export interface BenchmarkRunsPage {
  state: "ok" | "empty" | "not_configured";
  source: "synthetic_offline";
  label: "Synthetic, advisory";
  unreadable_count: number;
  runs: BenchmarkRun[];
  comparisons: BenchmarkComparisonItem[];
}

export interface BMetric {
  state: SampleState;
  numerator: number | null;
  denominator: number | null;
  percent_tenths: number | null;
  ci_low_tenths: number | null;
  ci_high_tenths: number | null;
  label: string;
}

export interface SideGates {
  failures: number;
  n: number;
  label: string;
}

export interface BenchmarkComparison extends BenchmarkComparisonItem {
  source: "synthetic_offline";
  label: "Synthetic, advisory";
  unit: "case";
  gates: { baseline: SideGates; candidate: SideGates; regressions: Array<{ gate: GateName; case_id: string }> } | null;
  paired: { b: number; c: number; delta_tenths: number; ci_low_tenths: number; ci_high_tenths: number; method: "exact-sign" } | null;
  cells: Array<{ slice: string; n: number; baseline: BMetric; candidate: BMetric }>;
  slice_harm: Array<{ slice: string; kind: "pass_drop" | "escalation_rise"; n: number; baseline: number; candidate: number }>;
  latency: { baseline_p95_ms: number | null; candidate_p95_ms: number | null; ratio_permille: number | null; state: "measured" | "unknown" } | null;
  cost: { basis: "measured" | "estimated" | "unknown"; baseline_micro_paise: number | null; candidate_micro_paise: number | null; ratio_permille: number | null; label: string } | null;
}
