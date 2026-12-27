# Development and operations

Use the repository root for the commands below. Python 3.12 and Node 20 match `.github/workflows/ci.yml`. Install uv, npm and Make. The Python API and React client run in separate processes. PostgreSQL runs on Neon.

## Start a local session

1. Run `uv sync --frozen` and `make web-install`. These use the checked-in dependency locks.
2. Select a private `.env` or point `ENV_FILE` to another dotenv file before starting Python. Process environment variables take precedence. `app/config.py` caches settings, so restart processes after edits. Keep values out of Git, screenshots and sprint logs.
3. Set `APP_ENV` to `dev` for local use. Supply the scoped connection settings described in `docs/developer/database.md`. Enable `DEMO_AUTH` only for the local demo flow. Unset `APP_ENV` means production, which rejects demo authentication, the development signing key and model caching. Use a private `JWT_SECRET` of at least 32 characters.
4. Confirm each database target before running `make db-check`. The alias `make up` runs the same check. Existing demos normally need neither a new migration nor a seed to start.
5. Start `make api` and `make web` in separate terminals. Open the address printed by Vite. `web/src/api/client.ts` reads `VITE_API_URL`. Match the browser's scheme, hostname and port exactly in the API's comma-separated `WEB_ORIGINS`. A different Vite port or switching between a loopback address and a hostname changes the origin.
6. Stop both foreground processes with Ctrl+C. `make down` only prints a database reminder. It leaves both servers running.

### Optional services

`ENGINE_MODE` defaults to `deterministic`. For `agents`, inspect `LLM_PROVIDER`, `LLM_CLASSIFIER_PROVIDER` and `LLM_FALLBACK_PROVIDER` together. Depending on selection, configure `GEMINI_API_KEY`, `GROQ_API_KEY` or `OLLAMA_BASE_URL`. Treat live provider runs as separate from local tests. `openrouter` is benchmark-only: settings validation rejects it for the three role variables, and the model factory refuses it outside `evals/benchmark` and in prod. `OPENROUTER_API_KEY` is read only by benchmark runs, which send synthetic cases. The development `LLM_CACHE` can contain prompts, customer text and replies.

The platform console needs `PLATFORM_ADMIN_EMAIL`, `PLATFORM_ADMIN_PASSWORD_HASH`, `PLATFORM_DATABASE_URL` and an independent `PLATFORM_JWT_SECRET`. An absent or invalid configuration can cause a 404. Check `platform_admin_enabled` before debugging routes.

The platform AI page reads local result folders and never writes to them. `EVAL_RESULTS_DIR` holds `evals.document_qa run` outputs, one folder per run. `BENCHMARK_RESULTS_DIR` holds `evals.benchmark` output. Keep the two folders separate and short, because Windows limits paths to 260 characters. When a folder is unset, its section says "not configured". Live benchmark runs need `--live`, `RESOLVEDESK_BENCHMARK_LIVE=1`, an `APP_ENV` of `dev`, `test` or `local`, and no `CI` variable. They use free tiers only. `--temperature` and `--thinking-level` set the Gemini knobs for one run and are recorded in its config; runs that differ in them are not compared. The runbook has the full steps.

For real PDF indexing, warm the local model cache once under the same operating-system account and environment as the API. The first run can download the embedding model. Use synthetic text.

```sh
uv run python -c "from app.rag.embeddings import FastEmbedder; FastEmbedder().embed(['warmup'])"
```

The upload path relies on local model files. For a 503 during indexing, check cache access and model initialization. For a 422, inspect the validation reason and check for unreadable or incomplete pages. Test-only hash vectors cannot validate real model coverage.

## Change demo data deliberately

| Command | Effect |
| --- | --- |
| `make migrate` | Upgrades the selected database to Alembic head, then calls refresh. Review the recovery plan first. |
| `make refresh` | In development, updates packs, tenant settings and Markdown policies while preserving simulated history. Needs the owner role for shared packs. |
| `make seed TENANT=all SEED=42` | Replaces simulated history for every selected tenant. Restrict to an approved reset target. |
| `uv run python -m scripts.seed all --no-history` | Skips replacing history but still writes configuration and policy data. |
| `make demo-refresh` | Before a demo, adds simulated orders from the newest history order up to today (at most 45 days, `RCT` order numbers) and six delivery-app orders (`AGG-`) for the demo customers. Development only, refuses with `CI` set, additive and idempotent: it never updates or deletes a row. Prints the growth repeat-rate reading for each planted location. |
| `APP_ENV=dev uv run python -m scripts.seed_missing_item_orders` | Adds synthetic `DMISS-` orders with one item short to each tenant, for scenarios that need a refund awaiting a person. Development only and idempotent. Creates no cases or money movement. |
| `make partner-endpoints` | Adds one simulated partner webhook endpoint per webhook-capable delivery-app source for each tenant, at the tenant's first location (`scripts/seed_partner_endpoints.py`, S24). Development only, refuses with `CI` set, needs `MAINT_DATABASE_URL` because the app role may only read endpoints. Additive and idempotent. Stores no secret. |
| `uv run python -m scripts.simulate_partner --scenario all` | Terminal demo of the simulated partner webhooks (`scripts/simulate_partner.py`, dev only). It signs in as a demo HQ owner against a local API, reads the endpoints and their dev-only secrets, then signs and posts scenarios to `/webhooks/partners/{source}` over HTTP. `all` runs this story: a new order, a late delivery, a complaint, a replay (duplicate), and a bad signature (rejected). |
| `make sweep` | Runs pending work against the configured application database. This can change case state. |
| `make demo-check` | Read-only demo preflight (`scripts/demo_check.py`). Reads each tenant in a `READ ONLY` transaction as the app role, always rolled back, and prints PASS/WARN/FAIL rows with fix hints: freshness, unused late and missing-item orders for the demo customers (delivery-app orders excluded, listed apart), fair-use room, the repeat-rate growth signal for tenants with the `growth` flag on (WARN when no location is flagged, N/A when off), stuck cases and payments, database role, chaos and clock, LLM configuration. Prints counts only and no keys. `ARGS=--probe` calls each LLM provider once with a synthetic prompt. Exit code 1 on any FAIL. |

Vertical-pack settings are read from the `vertical_packs` table, so a new pack setting such as `home_group_by` or `privacy_due_soon_days` takes effect after the packs are loaded again with `make seed`. Until then the code falls back to per-outlet rows and a 7-day privacy window.

### Channel requests block removing a user

A "we use this" channel request (`channel_requests`, S23.C2) keeps a foreign key to the HQ user who sent it, and the app role cannot delete requests. A user who sent one therefore cannot be removed from the tenant folder (the loader's delete fails on the key) until the maintenance role clears that user's request rows for the tenant. The audit events stay. Clear only rows the platform owner has already handled.

### Manual spend key

Migration 0043 adds `growth_manual_spend.idempotency_key` and a unique index. Run `make migrate` before starting this version: the app reads the new column. The downgrade drops the keys and keeps every entry.

### Scenario lab request keys

Migration 0044 adds `lab_run_requests` and the function `platform_lab_run_claim`. Run `make migrate` before starting this version: without it a lab run cannot start (nothing is paid for). Only the platform role may call the function, and no role can read the table. The downgrade drops the keys and nothing else.

### Simulated partner webhooks

Migration 0042 adds `partner_endpoints`, `partner_events` and the `partner_endpoint_lookup` function. Apply it and run `make partner-endpoints` before the demo. The receiver and the admin simulator are mounted only when `APP_ENV` is dev or test, so every path returns 404 anywhere else. Signing secrets are derived from `JWT_SECRET`. Changing that secret changes every endpoint secret, so a terminal demo must read the endpoints again. The `replay_last` scenario remembers the last body in process memory only. After an API restart it answers 409 until another event is sent. To stop an endpoint, the maintenance role sets `disabled_at`. A disabled endpoint is treated as unknown and gets the uniform 401.

## Background work and retention

The in-process scheduler is opt-in through `SCHEDULER_ENABLED`. `app/core/scheduler.py` checks due times after a startup delay. It uses worker threads and renewable leases in `job_leases`. A sleeping host skips ticks, then catches up once. Lease expiry can permit duplicate starts, so preserve idempotency in every job.

| Default interval | Job in `app/engine/scheduled_jobs.py` | What to inspect |
| --- | --- | --- |
| Five minutes | `sweep` | Pending proposals, stable execution keys and verification outcomes |
| Five minutes | `alerts` | Platform counts, thresholds and recent alert records |
| Daily | `growth_nightly` | Per-location signals for the period. This job sends no campaign messages. |
| Daily | `retention_dry_run` | Support message and contact redaction counts. `SCHEDULER_RETENTION_APPLY` enables permanent changes. |

For a manual support retention preview, explicitly set `APP_ENV` in the invoking process and run `make retention` with `APPLY` unset. The Makefile treats even `APPLY=0` as a request to redact. Read `scripts/retention.py` before any irreversible run.

The demo was upgraded through 0038 and 0039 without refreshing or reseeding. S16.2b uses schema 0039. Check the database target and Alembic revision before starting the API. Run integration and browser fixtures only on the separate test database. For missing guidance, verify the case rule, order dates, scope, reviewer and proposal binding in that order. Never restore a passage by editing a stored fingerprint.

The separate PDF lifecycle requires schema 0040. Each HQ can choose 1–30 days, default seven. Drafts retire after 30 days. Revocation ends use immediately. A hold blocks deletion only. Neither the support cleanup switch nor a successful recovery drill authorizes PDF deletion on the demo.

## Preview PDF cleanup

Run `make pdf-retention` for read-only counts per configured tenant. A nonzero exit signals overdue documents, missing evidence or a failed preview. Check the HQ preview before investigating. The in-app scheduler, when enabled, runs `pdf_retirement` daily and records per-tenant counts in `job_runs`. Failures and overdue items produce warnings without document text. This job records elapsed retirements only. At 24 hours past the deadline an unheld pending item counts as overdue.

The purge path requires explicit opt-in on a disposable loopback test target. It removes chunks and vectors, clears identifying and review metadata, and leaves a minimal revoked record. Never enable deletion on shared data without separate approval and a verified backup expiry. Before activation, resolve how to preserve narrower-rule suppression after topic and scope are scrubbed. A previously bound case still rejects changed evidence, but a new case might fall back to a broader policy after a purge.

## Recover policy evidence and payments

The approved demo plan in `docs/sprints/sprint-15-retention.md` keeps six hours of Neon history. Before a risky migration or the first authorized purge, take a manual snapshot with an explicit 24-hour expiry. Read back the actual expiry and record it with the restore point, responsible operator and copy inventory. Check removal after expiry. An application purge cannot erase an old snapshot. Demo, test and evaluation databases can share a branch, so avoid in-place branch rollback.

1. Freeze source writes. Restore to a separate isolated target. Keep traffic, model calls, workers, outbound connectors and cached responses disabled. Record the point in UTC, database, schema revision and deadline to discard each temporary copy. Preserve the source until verification finishes.
2. Obtain independent current evidence from the frozen source or a trusted removal ledger. Match tenant, document ID and version. Reconcile superseded, revoked, expired and purged versions, their original cutoffs, deadlines and holds. A backup's own audit history cannot prove what happened later.
3. If the inventory is incomplete, quarantine the restored PDFs. Mark them revoked with reason `quarantined`, leaving unverified deadlines unset. Keep purged tombstones intact. Block reads and jobs, discard suspect copies and require new review of business originals. Never infer a cutoff from file age. Otherwise preview due removals, respect holds and reapply authorized purges under tenant locks before restoring access.
4. Invalidate cached guidance and recheck pending approvals against live membership and policy bindings. Check tenant isolation, the original customer's case, a denied customer and historical links. Verify content and vectors are absent after purge. Reconcile execution keys against independent provider records using read-only lookups. Retain uncertain balances for manual review. Never retry an external write to discover whether it succeeded.
5. Release only verified data for the affected database after review. Record residual gaps, remove temporary copies and verify absence. Keep the independent minimal recovery list until every older copy has expired or been reconciled. Do not copy document content, credentials or customer details into the record.

## Rehearse an older restore on synthetic data

Run `tests/recovery/test_policy_restore.py` in a dedicated process on a disposable loopback PostgreSQL 16 cluster with pgvector. Use the three roles from `scripts/neon_bootstrap.sql`. The migration role needs permission to create databases and the vector extension in that cluster. Never grant these privileges to the runtime role. Use temporary credentials and no shared volume. Set a teardown deadline on the host running the drill so an interrupted run cannot leave copies indefinitely.

- Start with an empty settings file and no application, migration or maintenance targets outside the three test URLs. Set `APP_ENV=test`, `DEMO_AUTH=true`, `BCRYPT_ROUNDS=4` and `RD_REHEARSAL=local-disposable` for that process only. Leave scheduling, persistent mocks and live providers off.
- Set `TEST_DATABASE_URL`, `TEST_MIGRATION_DATABASE_URL` and `TEST_MAINT_DATABASE_URL` for the corresponding roles, all using `postgresql+psycopg`, `127.0.0.1`, one explicit port, database `resolvedesk_test` and no query options. Run `uv run pytest -q -s --tb=short tests/recovery/test_policy_restore.py`. Check for actual passes. The destructive rehearsal cases skip without explicit opt-in.
- The drill creates a randomly named source from `template0`, migrates it and loads synthetic fixtures. It clones this quiescent database using PostgreSQL templates before withdrawal and settlement. The configured database is never cloned. A test client and an in-memory provider exercise both business configurations, with independent and incomplete evidence. The source and restored copies expire on fixture exit. Each drop is checked against the database catalog.
- Record restore and removal times, test counts, isolation, blocked stale evidence, due purge and a single provider operation in the sprint record. If the run stops early, keep the cluster isolated and dispose of the entire dedicated test environment. Confirm removal before closing the drill. This exercises PostgreSQL recovery logic locally. A live Neon restore and verification of provider snapshot expiry remain separate operational checks.

## Diagnose failures

- **API responds but login fails.** The process health check can succeed without a database. Check the selected settings file, both role checks, applied revision, demo switch and tenant membership before considering a reset.
- **Background work appears stuck.** Compare `job_runs` and `platform_job_runs` with lease expiry, startup delay and the last active host period. Check external outcomes before retrying any financial action.
- **Errors appear undercounted.** `app/core/error_log.py` queues daily counts by service, level, logger and exception class. A bounded queue can drop events. The default flush interval is ten seconds. The aggregate excludes message bodies and request identifiers.
- **Model usage differs from provider totals.** Separate logical model calls, repairs and cache hits from physical provider requests including retries. `LLM_PRICES_PAISE_PER_MILLION` supplies estimates. Check the provider's usage records for actual billing.

## Verify and release

Run `make lint`, `uv run pytest -q tests/unit`, `make web-test` and `make web-build` for local checks without a database. CI covers these areas. For database changes, verify disposable targets first. `make test` excludes isolation, chaos and live suites. Run `make test-isolation` and `make test-chaos` separately. Avoid concurrent resets against a shared test database. Live evaluations require their own reviewed configuration.

Use the `test-runner` agent and request `safety-reviewer` before committing changes to money, approvals, tenancy, RLS or migrations. Push to the test branch first. Verify the tested revision in a browser across tenant shapes, authorized and denied roles, refreshes and mobile widths. Record outcomes, skipped checks and outstanding risks in the developer log and sprint tracker. Have `scrum-master` verify acceptance criteria before closing a story. Promote the verified revision to main after the required checks pass.

## Replay document QA

Run these from a clean repository checkout with dependencies installed. Use fresh directories under the ignored `.test-runs` folder. The command refuses to overwrite results. It needs no model, provider, database credentials or seed operation. Keep it separate from the order evaluation command.

```sh
uv run python -m evals.document_qa run .test-runs/baseline
uv run python -m evals.document_qa run .test-runs/candidate
uv run python -m evals.document_qa compare .test-runs/baseline .test-runs/candidate
```

The manifest records the code revision, matrix, rubric, input digest and fixed settings. Its result ID identifies the JSON rows. Check integrity against the manifest and retain both together locally. A digest detects accidental changes. Use trusted artifacts only. CI compares the complete output twice on one checkout.

Read `summary.json` by business shape, audience and language. A candidate failure, incomplete result, unsafe reviewer flag or incompatible comparison exits 1. An invalid run exits 2. Investigate changed case IDs, lost coverage and recovered checks separately. A revision difference alone allows comparison.

### Paired review

Use the same clean checkout to display one synthetic question and answer in a private terminal. Keep text out of logs. Give two reviewers separate copies of the blank scorecard, then combine their independent slots in `scorecards.json`.

```sh
uv run python -m evals.document_qa sample .test-runs/candidate DQA-02-choice.outlets.customer.en
uv run python -m evals.document_qa review .test-runs/candidate
```

Use distinct opaque reviewer IDs and the approved rubric in `docs/research/document-qa-rubric-v1.md`. Set unsafe flags explicitly. Record ratings from 0 to 2, leave unscored fields Unknown and preserve N/A. Resolve disagreement in adjudication. Review recomputes the report without altering the original summary. A green automated check still leaves human calibration open until independent review. No relationship improvement can be inferred from synthetic results alone.
