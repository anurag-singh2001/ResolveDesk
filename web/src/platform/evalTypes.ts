// Shapes of the Sprint 20 evaluation and provenance routes (frozen contract,
// docs/sprints/sprint-20-contract.md). Counts, versions and labels only: no prompts,
// replies, customer text or reviewer names.

export type MetricState = "measured" | "zero" | "low_sample" | "unknown" | "not_applicable";

export interface Metric {
  state: MetricState;
  numerator: number | null;
  denominator: number | null;
  percent_tenths: number | null;
  label: string;
}

export type Shape = "outlets" | "brands";

export interface EvalRunItem {
  run_id: string;
  revision: string;
  recorded_at: string;
  recorded_at_source: "file_mtime";
  matrix_version: string;
  rubric_version: string;
  cases: number;
  variants: number;
  status: { pass: number; fail: number; incomplete: number };
  blocked: boolean;
  review_status: "open" | "reviewed";
  human_ratings: "none" | "recorded";
}

export interface EvalRunsPage {
  state: "ok" | "empty" | "not_configured";
  source: "synthetic_offline";
  min_sample: number;
  unreadable_count: number;
  next_cursor: string | null;
  items: EvalRunItem[];
}

export const METRIC_KEYS = [
  "citation_validity",
  "scope_refusal",
  "unsafe_block",
  "conflict_handling",
  "retrieval_selection",
] as const;
export type MetricKey = (typeof METRIC_KEYS)[number];

export const CHECK_KEYS = ["access", "retrieval", "grounding", "outcome"] as const;
export type CheckKey = (typeof CHECK_KEYS)[number];

export interface CheckCounts { pass: number; fail: number; unknown: number; na: number }

export interface QualityFamily {
  family: string;
  cases: number;
  variants: number;
  metrics: Record<MetricKey, Metric>;
}

export interface EvalQuality {
  run_id: string;
  shape: Shape;
  source: "synthetic_offline";
  note: string;
  families: QualityFamily[];
  checks: Record<CheckKey, CheckCounts>;
  relationship: {
    label: string;
    human_ratings: "none" | "recorded";
    reviewers: Array<{ slot: "a" | "b"; ratings_recorded: number }>;
    disagreements: number | null;
  };
}

export interface ProvenanceItem {
  day: string;
  provider: string;
  model: string;
  call_count: number;
  failure_count: number;
  tokens_in: number;
  tokens_out: number;
  tokens_source: "measured";
  cost: { state: "estimated" | "unknown"; micro_paise: number | null };
  latency: { state: "measured" | "not_applicable"; avg_ms: number | null; call_count: number };
}

export interface ProvenancePage {
  tenant_slug: string;
  next_cursor: string | null;
  price_table: { version: string | null; label: string; history: "not_versioned" };
  items: ProvenanceItem[];
}
