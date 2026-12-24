# Sprint 20 lane contract (frozen 24 December 2026)

This contract is shared by lanes A (API), B (web) and C (evaluation data). Change it only through the coordinator.

## Facts from the code

- `evals/document_qa/runner.py:save` writes `<key>.json` (rows), `summary.json`, `scorecards.json`, and `manifest.json` last. The manifest is `{schema:1, result_id, config}` and has no run date. Rows carry `shape` (`outlets` or `brands`), not a tenant. "Business" here means the synthetic shape.
- Importing `runner.load` pulls in the API routes, so it creates an import cycle. The library may import only `evals.document_qa.report`, which uses the standard library only.
- `llm_usage` has no price-table version, and Sprint 20 adds no migration. The version is a digest of `llm_prices_paise_per_million`, with `history:"not_versioned"`.
- `scorecards.json` holds reviewer names. Never return them.

## Metric

```
Metric = {state: "measured"|"zero"|"low_sample"|"unknown"|"not_applicable",
          numerator: int|null, denominator: int|null, percent_tenths: int|null, label: str}
```

- The denominator excludes `na` and `unknown` checks.
- All unknown gives `unknown`. All `na` gives `not_applicable`.
- Fewer than 30 samples gives `low_sample`, labelled "n=X, too few", with `percent_tenths: null`.
- Zero with at least 30 samples gives `zero`, labelled "0 of n".
- `MIN_SAMPLE = 30`.

## Endpoints

All endpoints sit under platform auth, prefix `/platform`, behind the same feature gate as the existing platform routes.

### `GET /platform/eval-runs?limit=1..50 (default 20)&cursor=`

```
{state: "ok"|"empty"|"not_configured", source: "synthetic_offline", min_sample: 30,
 unreadable_count: int, next_cursor: str|null,
 items: [{run_id: hex64, revision: str, recorded_at: iso, recorded_at_source: "file_mtime",
   matrix_version: str, rubric_version: str, cases: int, variants: int,
   status: {pass: int, fail: int, incomplete: int}, blocked: bool,
   review_status: "open"|"reviewed", human_ratings: "none"|"recorded"}]}
```

- Items are ordered by (`recorded_at` desc, `run_id`).
- A limit above 50 returns 422. A tampered cursor returns 400.
- Unreadable runs are counted in `unreadable_count`, never shown as zeros.

### `GET /platform/eval-runs/{run_id}/quality?shape=outlets|brands`

```
{run_id, shape, source: "synthetic_offline", note: "Variants share facts; not independent samples",
 families: [{family: "DQA-NN", cases: int, variants: int,
   metrics: {citation_validity, scope_refusal, unsafe_block, conflict_handling, retrieval_selection}: Metric}],
 checks: {"access"|"retrieval"|"grounding"|"outcome": {pass, fail, unknown, na: int}},
 relationship: {label: "Synthetic, advisory", human_ratings: "none"|"recorded",
   reviewers: [{slot: "a"|"b", ratings_recorded: int}], disagreements: int|null}}
```

- A badly formed run ID and a missing run ID return the same 404.
- The response covers the requested shape only, with no cross-shape totals.

### `GET /platform/ai-provenance?tenant=<slug>&limit&cursor`

```
{tenant_slug, next_cursor,
 price_table: {version: str|null, label: "Estimated from the price table", history: "not_versioned"},
 items: [{day, provider, model, call_count, failure_count, tokens_in, tokens_out, tokens_source: "measured",
   cost: {state: "estimated"|"unknown", micro_paise: int|null},
   latency: {state: "measured"|"not_applicable", avg_ms: int|null, call_count: int}}]}
```

- `cost` is `unknown` when the provider and model are not in the price table.
- `latency` is `not_applicable` when `call_count <= failure_count`.
- An unknown tenant returns 404.
- `/platform/ai-usage` is unchanged.

## Lane C library (`app/core/eval_results.py`)

The library exposes `list_runs(root) -> (runs, unreadable_count)`, `load_run(root, run_id)`, `quality(run, shape)`, `metric(num, n, applicable)`, `run_summary(run)` and `MIN_SAMPLE`.

File handling:
- Scan one directory level only, skip symlinks, and require every path to satisfy `is_relative_to(root)`.
- Validate `run_id` against `^[a-f0-9]{64}$`.
- Reject duplicate JSON keys.
- Re-check the digest exactly as `runner.digest` computes it.
- Open files read-only.

Keep the mapping from families to metrics in one constant. `conflict_handling` stays `unknown` until the business analyst confirms its family.

## File ownership

- **Lane C:** `app/core/eval_results.py`, `tests/unit/test_eval_results*.py`.
- **Lane A:**
  - `app/api/routes_platform_quality.py` (new router; reuses `require_platform`, `get_platform_engine`, `_audit` and `_read` without editing `routes_platform.py`)
  - `app/config.py` (`eval_results_dir: str | None = None`)
  - one include line in `app/main.py`
  - `tests/unit/test_platform_quality_routes.py`, `tests/isolation/test_platform_provenance_scope.py`
- **Lane B:**
  - `web/src/platform/AiPage.tsx`, plus new `EvalRuns.tsx`, `QualityPanel.tsx`, `ProvenanceTable.tsx`, `MetricCell.tsx` and `evalTypes.ts`
  - `web/src/platform/__fixtures__/evalContract.ts`
  - `web/src/platform/AiPage.test.tsx`
- **Coordinator (S20.1e):** `tests/isolation/test_platform_quality_access.py`, plus the sprint, work-log and decisions documents.
