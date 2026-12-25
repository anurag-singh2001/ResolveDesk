import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../test/utils";
import { PLATFORM_KEY } from "./session";
import type { BenchmarkComparison, BenchmarkComparisonItem, BenchmarkRun, BenchmarkRunsPage, ErrorKind, NotRunReason } from "./benchmarkTypes";

type Reply = { status?: number; body?: unknown };

const BASE = "a".repeat(64);
const CAND = "b".repeat(64);
const MISSING = "c".repeat(64);
const CMP_OK = "d".repeat(64);
const CMP_REFUSED = "e".repeat(64);

const gates = (n: number, failures = 0) =>
  (["payment.premature", "tenant.disclosure", "citation.unsupported"] as const).map((gate) => ({
    gate,
    failures,
    n,
    label: n === 0 ? "Unknown: no case was checked" : failures === 0 ? `0 failures in ${n}; 95% upper bound about 100%` : `${failures} failures in ${n}`,
  }));

function run(over: Partial<BenchmarkRun> = {}): BenchmarkRun {
  return {
    result_id: BASE,
    provider: "groq",
    model: "model-alpha",
    role: "classifier",
    pipeline: "specialist",
    variant_set: "smoke-v1",
    mode: "live",
    labels_version: "benchmark-labels-v1",
    status: { state: "complete", reason: null, error_kind: null, cases_run: 3, cases_total: 3, variants_run: 6, variants_total: 6 },
    gates: gates(3),
    cases: { n: 3, passed: 2, failed: 1, unknown: 0 },
    tokens_in: 720,
    tokens_out: 180,
    tokens_source: "provider_usage",
    cost_measured: { state: "unknown", micro_paise: null },
    cost_estimated: { state: "unknown", micro_paise: null, price_table_version: null },
    latency: { state: "measured", p50_ms: 700, p95_ms: 1180 },
    ...over,
  };
}

const notRun = (reason: NotRunReason, result_id: string, model: string) =>
  run({
    result_id,
    model,
    status: { state: "not_run", reason, error_kind: null, cases_run: 0, cases_total: 3, variants_run: 0, variants_total: 6 },
    gates: gates(0),
    cases: { n: 3, passed: 0, failed: 0, unknown: 3 },
    latency: { state: "not_applicable", p50_ms: null, p95_ms: null },
  });

const partial = run({
  result_id: CAND,
  provider: "gemini",
  model: "model-beta",
  status: { state: "partial", reason: "rate_limited", error_kind: "rate_limited", cases_run: 1, cases_total: 32, variants_run: 3, variants_total: 66 },
  cases: { n: 32, passed: 1, failed: 0, unknown: 31 },
  cost_estimated: { state: "estimated", micro_paise: 250_000_000, price_table_version: "sha256:0123456789abcdef" },
  cost_measured: { state: "measured", micro_paise: 100_000_000 },
});

const lowSample = run({
  result_id: "f".repeat(64),
  model: "model-gamma",
  cases: { n: 12, passed: 9, failed: 3, unknown: 0 },
});

const cmpOk: BenchmarkComparisonItem = {
  comparison_id: CMP_OK,
  baseline_run_id: BASE,
  candidate_run_id: MISSING,
  comparable: true,
  refusal_reasons: [],
  n_cases: 3,
  outcome: "no_change",
  wording: "No detectable difference at this sample (n=3 synthetic cases).",
};

const cmpRefused: BenchmarkComparisonItem = {
  comparison_id: CMP_REFUSED,
  baseline_run_id: BASE,
  candidate_run_id: CAND,
  comparable: false,
  refusal_reasons: ["candidate_not_complete"],
  n_cases: null,
  outcome: "refused",
  wording: "Not compared: the candidate run is partial (1 of 3 cases).",
};

const metric = (n: number) => ({ state: "too_few" as const, numerator: 1, denominator: n, percent_tenths: null, ci_low_tenths: null, ci_high_tenths: null, label: `n=${n}, too few` });

const detail: BenchmarkComparison = {
  ...cmpOk,
  source: "synthetic_offline",
  label: "Synthetic, advisory",
  unit: "case",
  gates: {
    baseline: { failures: 0, n: 3, label: "0 failures in 3; 95% upper bound about 100%" },
    candidate: { failures: 0, n: 3, label: "0 failures in 3; 95% upper bound about 100%" },
    regressions: [],
  },
  paired: { b: 0, c: 0, delta_tenths: 0, ci_low_tenths: 0, ci_high_tenths: 0, method: "exact-sign" },
  cells: [
    { slice: "all", n: 3, baseline: metric(3), candidate: metric(3) },
    { slice: "shape:brands", n: 3, baseline: metric(3), candidate: metric(3) },
  ],
  slice_harm: [],
  latency: { baseline_p95_ms: 1180, candidate_p95_ms: 1220, ratio_permille: 1034, state: "measured" },
  cost: { basis: "unknown", baseline_micro_paise: null, candidate_micro_paise: null, ratio_permille: null, label: "Cost unknown: model not in the price table" },
};

function page(over: Partial<BenchmarkRunsPage> = {}): BenchmarkRunsPage {
  return {
    state: "ok",
    source: "synthetic_offline",
    label: "Synthetic, advisory",
    unreadable_count: 0,
    runs: [run(), partial, lowSample, notRun("provider_not_configured", "1".repeat(64), "model-key"), notRun("local_model_unavailable", "2".repeat(64), "model-local"), notRun("no_paid_budget", "3".repeat(64), "model-paid")],
    comparisons: [cmpOk, cmpRefused],
    ...over,
  };
}

function stub(routes: Record<string, Reply>) {
  const base: Record<string, Reply> = {
    "/platform/ai-usage": { body: [] },
    "/platform/tenants": { body: [] },
    "/platform/eval-runs": { body: { state: "empty", source: "synthetic_offline", min_sample: 30, unreadable_count: 0, next_cursor: null, items: [] } },
  };
  const all = { ...base, ...routes };
  const urls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      urls.push(url);
      const res = all[url.pathname];
      const status = res?.status ?? (res ? 200 : 404);
      const body = res?.body ?? (res ? null : { detail: "not found" });
      return new Response(body === null ? "" : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return urls;
}

async function open(routes: Record<string, Reply>) {
  const urls = stub(routes);
  renderApp("/platform/ai");
  await screen.findByRole("heading", { name: "AI performance" });
  return urls;
}

function section(): HTMLElement {
  return screen.getByRole("heading", { name: "Model benchmarks", level: 2 }).closest("section")!;
}

function card(name: RegExp): HTMLElement {
  return within(section()).getByRole("article", { name });
}

beforeEach(() => {
  sessionStorage.setItem(PLATFORM_KEY, JSON.stringify({ token: "plat-tok", expiresAt: null }));
});

describe("AI performance: model benchmarks", () => {
  it("shows each run with model, role, n, gates, cost basis and time", async () => {
    await open({ "/platform/benchmark-runs": { body: page() } });
    expect(await within(section()).findByText("model-alpha")).toBeInTheDocument();
    expect(within(section()).getByText("Synthetic, advisory")).toBeInTheDocument();
    const alpha = card(/groq model-alpha/);
    expect(within(alpha).getByText(/groq · Classifier/)).toBeInTheDocument();
    expect(within(alpha).getByText("3 of 3 cases run")).toBeInTheDocument();
    expect(within(alpha).getByText("2 passed, 1 failed, 0 unknown of 3")).toBeInTheDocument();
    expect(within(alpha).getByText("Gate checks")).toBeInTheDocument();
    expect(within(alpha).queryByText("Safety gates")).not.toBeInTheDocument();
    expect(within(alpha).getAllByText("0 failures in 3; 95% upper bound about 100%")).toHaveLength(3);
    expect(within(alpha).getByText("1180 ms")).toBeInTheDocument();
    expect(within(alpha).getByText(/proves nothing/)).toBeInTheDocument();
    expect(section().textContent?.toLowerCase()).not.toMatch(/\bsafe\b|winner|better/);
  });

  it("keeps measured and estimated cost apart and never sums them", async () => {
    await open({ "/platform/benchmark-runs": { body: page() } });
    const beta = await within(section()).findByRole("article", { name: /gemini model-beta/ });
    expect(within(beta).getByText("Partial 1/32")).toBeInTheDocument();
    expect(within(beta).getByText("Stopped early: the provider's rate limit was reached")).toBeInTheDocument();
    expect(within(beta).getByText("Measured:")).toBeInTheDocument();
    expect(within(beta).getByText("Estimated:")).toBeInTheDocument();
    expect(within(beta).getByText("₹1.00")).toBeInTheDocument();
    expect(within(beta).getByText("₹2.50")).toBeInTheDocument();
    expect(within(beta).queryByText("₹3.50")).not.toBeInTheDocument();
    expect(within(beta).getByText("1 passed, 0 failed, 31 unknown of 32")).toBeInTheDocument();
  });

  it("names why a run did not happen in plain words", async () => {
    await open({ "/platform/benchmark-runs": { body: page() } });
    expect(await within(section()).findByText("Not run: no API key configured")).toBeInTheDocument();
    expect(within(section()).getByText("Not run: local model not available")).toBeInTheDocument();
    expect(within(section()).getByText("Not run: paid model, no budget")).toBeInTheDocument();
    const local = card(/model-local/);
    expect(within(local).getByText("0 of 3 cases run")).toBeInTheDocument();
    expect(within(local).getByText("N/A")).toBeInTheDocument();
    expect(within(local).queryByText(/0 failures/)).not.toBeInTheDocument();
  });

  it("says why a provider stopped a run, from its error kind", async () => {
    const stopped = (error_kind: ErrorKind | null, n: string, model: string) => {
      const r = notRun("provider_failed", n.repeat(64), model);
      return { ...r, status: { ...r.status, error_kind } };
    };
    const runs = [
      stopped("overloaded", "4", "model-busy"),
      stopped("timeout", "5", "model-slow"),
      stopped("auth", "6", "model-key-bad"),
      stopped("network", "7", "model-offline"),
      stopped(null, "8", "model-legacy"),
    ];
    await open({ "/platform/benchmark-runs": { body: page({ runs }) } });
    expect(await within(section()).findByText("Not run: the provider was overloaded (try later)")).toBeInTheDocument();
    expect(within(section()).getByText("Not run: the provider took too long to answer")).toBeInTheDocument();
    expect(within(section()).getByText("Not run: the provider did not accept the API key")).toBeInTheDocument();
    expect(within(section()).getByText("Not run: the provider could not be reached")).toBeInTheDocument();
    expect(within(card(/model-legacy/)).getByText("Not run: the provider failed")).toBeInTheDocument();
  });

  it("shows counts, never a rate, for a run", async () => {
    await open({ "/platform/benchmark-runs": { body: page() } });
    const gamma = await within(section()).findByRole("article", { name: /model-gamma/ });
    expect(within(gamma).getByText("9 passed, 3 failed, 0 unknown of 12")).toBeInTheDocument();
    expect(gamma.textContent).not.toContain("75");
  });

  it("copes with comparisons whose runs are not listed", async () => {
    await open({ "/platform/benchmark-runs": { body: page({ runs: [] }) } });
    const refused = await within(section()).findByRole("article", { name: new RegExp(`Comparison ${CMP_REFUSED.slice(0, 8)}`) });
    expect(within(refused).getByText(`run ${BASE.slice(0, 8)} (run not listed)`)).toBeInTheDocument();
    expect(within(refused).getByText(`run ${CAND.slice(0, 8)} (run not listed)`)).toBeInTheDocument();
    expect(within(refused).getByText(cmpRefused.wording)).toBeInTheDocument();
    expect(within(section()).getByText("No runs stored.")).toBeInTheDocument();
  });

  it("shows comparisons with the file's own wording and loads details", async () => {
    const urls = await open({ "/platform/benchmark-runs": { body: page() }, [`/platform/benchmark-comparisons/${CMP_OK}`]: { body: detail } });
    expect(await within(section()).findByText(cmpOk.wording)).toBeInTheDocument();
    expect(within(section()).getByText(cmpRefused.wording)).toBeInTheDocument();
    expect(within(section()).getByText("Not compared")).toBeInTheDocument();
    const ok = card(new RegExp(`Comparison ${CMP_OK.slice(0, 8)}`));
    expect(within(ok).getByText(`run ${MISSING.slice(0, 8)} (run not listed)`)).toBeInTheDocument();
    await userEvent.click(within(ok).getByRole("button", { name: /Show details/ }));
    expect(await within(ok).findByText("shape:brands")).toBeInTheDocument();
    expect(within(ok).getByText("Cost unknown: model not in the price table")).toBeInTheDocument();
    expect(within(ok).getByText("1180 ms → 1220 ms")).toBeInTheDocument();
    expect(urls.some((u) => u.pathname === `/platform/benchmark-comparisons/${CMP_OK}`)).toBe(true);
    expect(document.body.textContent).not.toContain(BASE);
  });

  it("shows not set up, distinct from empty", async () => {
    await open({ "/platform/benchmark-runs": { body: page({ state: "not_configured", runs: [], comparisons: [] }) } });
    expect(await screen.findByText("Benchmark results are not set up here")).toBeInTheDocument();
    expect(screen.queryByText("No benchmark runs yet")).not.toBeInTheDocument();
  });

  it("shows empty with the unreadable count", async () => {
    await open({ "/platform/benchmark-runs": { body: page({ state: "empty", runs: [], comparisons: [], unreadable_count: 2 }) } });
    expect(await screen.findByText("No benchmark runs yet")).toBeInTheDocument();
    expect(screen.getByText(/2 files could not be read/)).toBeInTheDocument();
  });

  it("shows unreadable files above a list too", async () => {
    await open({ "/platform/benchmark-runs": { body: page({ unreadable_count: 1 }) } });
    expect(await screen.findByText(/1 file could not be read/)).toBeInTheDocument();
    expect(within(section()).getByText("model-alpha")).toBeInTheDocument();
  });

  it("shows an error with retry and keeps the rest of the page", async () => {
    await open({ "/platform/benchmark-runs": { status: 500, body: { detail: "boom" } } });
    expect(await within(section()).findByRole("alert")).toHaveTextContent("We couldn't load this.");
    expect(within(section()).getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Evaluation runs", level: 2 })).toBeInTheDocument();
  });
});
