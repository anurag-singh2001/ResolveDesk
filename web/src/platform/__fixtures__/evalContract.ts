// Fixtures that follow the frozen Sprint 20 contract (docs/sprints/sprint-20-contract.md).
// Synthetic only: no customer text, prompts or reviewer names.
import type { EvalQuality, EvalRunItem, EvalRunsPage, Metric, ProvenancePage } from "../evalTypes";

export const RUN_A = "a".repeat(64);
export const RUN_B = "b".repeat(64);
export const RUN_C = "c".repeat(64);

export function run(run_id: string, over: Partial<EvalRunItem> = {}): EvalRunItem {
  return {
    run_id,
    revision: "rev-1111",
    recorded_at: "2026-12-20T10:00:00Z",
    recorded_at_source: "file_mtime",
    matrix_version: "matrix-v3",
    rubric_version: "rubric-v2",
    cases: 40,
    variants: 120,
    status: { pass: 100, fail: 15, incomplete: 5 },
    blocked: false,
    review_status: "open",
    human_ratings: "none",
    ...over,
  };
}

export function runsPage(over: Partial<EvalRunsPage> = {}): EvalRunsPage {
  return {
    state: "ok",
    source: "synthetic_offline",
    min_sample: 30,
    unreadable_count: 0,
    next_cursor: null,
    items: [run(RUN_A)],
    ...over,
  };
}

export const runsPage1 = runsPage({
  next_cursor: "cur-2",
  items: [run(RUN_A, { revision: "rev-aaaa" }), run(RUN_B, { revision: "rev-bbbb", recorded_at: "2026-12-19T10:00:00Z", blocked: true })],
});
export const runsPage2 = runsPage({
  next_cursor: null,
  items: [run(RUN_C, { revision: "rev-cccc", recorded_at: "2026-12-18T10:00:00Z", review_status: "reviewed", human_ratings: "recorded" })],
});
export const runsEmpty = runsPage({ state: "empty", items: [], unreadable_count: 0 });
export const runsEmptyWithUnreadable = runsPage({ state: "empty", items: [], unreadable_count: 2 });
export const runsNotConfigured = runsPage({ state: "not_configured", items: [] });

export const measured: Metric = { state: "measured", numerator: 33, denominator: 45, percent_tenths: 733, label: "73.3%" };
export const lowSample: Metric = { state: "low_sample", numerator: 7, denominator: 12, percent_tenths: null, label: "n=12, too few" };
export const unknown: Metric = { state: "unknown", numerator: null, denominator: null, percent_tenths: null, label: "Unknown" };
export const notApplicable: Metric = { state: "not_applicable", numerator: null, denominator: null, percent_tenths: null, label: "N/A" };
export const zero: Metric = { state: "zero", numerator: 0, denominator: 31, percent_tenths: 0, label: "0 of 31" };

export function quality(shape: "outlets" | "brands", over: Partial<EvalQuality> = {}): EvalQuality {
  return {
    run_id: RUN_A,
    shape,
    source: "synthetic_offline",
    note: "Variants share facts; not independent samples",
    families: [
      {
        family: shape === "outlets" ? "DQA-01" : "DQA-02",
        cases: 12,
        variants: 45,
        metrics: {
          citation_validity: measured,
          scope_refusal: lowSample,
          unsafe_block: zero,
          conflict_handling: unknown,
          retrieval_selection: notApplicable,
        },
      },
    ],
    checks: {
      access: { pass: 40, fail: 0, unknown: 0, na: 5 },
      retrieval: { pass: 30, fail: 6, unknown: 4, na: 5 },
      grounding: { pass: 28, fail: 7, unknown: 5, na: 5 },
      outcome: { pass: 25, fail: 10, unknown: 5, na: 5 },
    },
    relationship: { label: "Synthetic, advisory", human_ratings: "none", reviewers: [], disagreements: null },
    ...over,
  };
}

export const qualityRated = (shape: "outlets" | "brands") =>
  quality(shape, {
    relationship: {
      label: "Synthetic, advisory",
      human_ratings: "recorded",
      reviewers: [
        { slot: "a", ratings_recorded: 18 },
        { slot: "b", ratings_recorded: 17 },
      ],
      disagreements: 3,
    },
  });

export function provenance(tenant_slug: string, over: Partial<ProvenancePage> = {}): ProvenancePage {
  return {
    tenant_slug,
    next_cursor: null,
    price_table: { version: "0123456789abcdef0123", label: "Estimated from the price table", history: "not_versioned" },
    items: [
      {
        day: "2026-12-20", provider: "gemini", model: "flash", call_count: 10, failure_count: 1,
        tokens_in: 1000, tokens_out: 500, tokens_source: "measured",
        cost: { state: "estimated", micro_paise: 25_000_000 },
        latency: { state: "measured", avg_ms: 420, call_count: 9 },
      },
      {
        day: "2026-12-20", provider: "groq", model: "new-model", call_count: 3, failure_count: 3,
        tokens_in: 0, tokens_out: 0, tokens_source: "measured",
        cost: { state: "unknown", micro_paise: null },
        latency: { state: "not_applicable", avg_ms: null, call_count: 3 },
      },
    ],
    ...over,
  };
}
