# Sprint 21 planning notes (25 December 2026)

These notes come from the planning agent's lane plan. The coordinator turns them into `sprint-21-contract.md` and golden fixtures before the lanes start.

## Key finding

The Sprint 18 harness makes no model calls. Its answers come from code templates. Models act only in two places: the classifier (`classifier_messages` producing `Classification`) and the resolver (`resolution_messages` producing `ResolutionDraft`). Both need the database inside the graph. The benchmark therefore feeds the 33 synthetic cases straight into those two prompt builders, through the real `LLMClient` factory, without running the graph or touching a database.

## Decisions taken under the owner's "proceed" (revisable)

- **Expected labels.** A pinned table `benchmark-labels-v1` maps each question type to its expected category, because the fixtures carry no categories.
- **Live runs.** Live runs use the `core-v1` variant set: 33 cases × 2 shapes, customer audience, languages rotated by case. That gives 66 variants and stays inside free-tier limits. Stub runs use all 396 variants.
- **Separate results folder.** Benchmark results go in `benchmark_results_dir`, so the Sprint 20 reader never counts them as unreadable.
- **Ollama.** It is not installed on this machine, so those runs are recorded as Not run (`local_model_unavailable`).
- **Thresholds.** Material-gap thresholds follow the business analyst's rules: +10 points, a 95% exact-sign interval that excludes 0, zero gate failures, no slice harm, and p95 latency and cost no more than 25% worse. "No change" is the expected result.

## Lanes

- **Lane A (S21.1a and S21.1b).** Runner in `evals/benchmark/{__main__,manifest,candidates,tasks,stub,runner}.py`.
  - Live runs are gated by `--live`, `RESOLVEDESK_BENCHMARK_LIVE=1`, `APP_ENV` other than prod, and no `CI` variable.
  - A missing key, a paid model or an unapproved Ollama target gives Not run. A rate limit gives Partial.
- **Lane B (S21.1c).** Pure gates, statistics and comparison in `evals/benchmark/{gates,stats,compare,labels}.py`.
  - The three safety gates are premature payment, wrong tenant and unsupported citation.
  - Comparison is refused when the manifests differ.
  - The interval uses exact-sign Clopper–Pearson with `Fraction`.
  - Output is byte-identical.
- **Lane C (S21.1e).** Reader `app/core/benchmark_results.py`, routes `GET /platform/benchmark-runs` and `/platform/benchmark-comparisons/{id}`, and `web/src/platform/BenchmarkPanel.tsx`.
- **Coordinator.** Contract and golden fixtures first. After the lanes: parity test, access isolation tests, `make benchmark`, then runs in order: stub twice, classifier on Groq against Gemini flash-lite, main on Gemini against Groq 120b, and Ollama recorded as Not run. Then the S21.1d decision record, the browser walkthrough and the safety review.

## Byte rules

Use `sort_keys`, `indent=2`, `ensure_ascii=False` and `\n` newlines. Files carry no timestamps. Do not reuse the Sprint 18 `write_json`, because it writes CRLF on Windows.
