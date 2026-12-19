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

`ENGINE_MODE` defaults to `deterministic`. For `agents`, inspect `LLM_PROVIDER`, `LLM_CLASSIFIER_PROVIDER` and `LLM_FALLBACK_PROVIDER` together. Depending on selection, configure `GEMINI_API_KEY`, `GROQ_API_KEY` or `OLLAMA_BASE_URL`. Treat live provider runs as separate from local tests. The development `LLM_CACHE` can contain prompts, customer text and replies.

The platform console needs `PLATFORM_ADMIN_EMAIL`, `PLATFORM_ADMIN_PASSWORD_HASH`, `PLATFORM_DATABASE_URL` and an independent `PLATFORM_JWT_SECRET`. An absent or invalid configuration can cause a 404. Check `platform_admin_enabled` before debugging routes.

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
| `make sweep` | Runs pending work against the configured application database. This can change case state. |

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

PDF retention has a separate approved design in `docs/sprints/sprint-15-retention.md`. Withdrawal ends use immediately. The planned purge delay is seven days by default, configurable by HQ from one to thirty days. Unpublished drafts retire after thirty days. The support retention job does not implement this PDF schedule.

## Diagnose failures

- **API responds but login fails.** The process health check can succeed without a database. Check the selected settings file, both role checks, applied revision, demo switch and tenant membership before considering a reset.
- **Background work appears stuck.** Compare `job_runs` and `platform_job_runs` with lease expiry, startup delay and the last active host period. Check external outcomes before retrying any financial action.
- **Errors appear undercounted.** `app/core/error_log.py` queues daily counts by service, level, logger and exception class. A bounded queue can drop events. The default flush interval is ten seconds. The aggregate excludes message bodies and request identifiers.
- **Model usage differs from provider totals.** Separate logical model calls, repairs and cache hits from physical provider requests including retries. `LLM_PRICES_PAISE_PER_MILLION` supplies estimates. Check the provider's usage records for actual billing.

## Verify and release

Run `make lint`, `uv run pytest -q tests/unit`, `make web-test` and `make web-build` for local checks without a database. CI covers these areas. For database changes, verify disposable targets first. `make test` excludes isolation, chaos and live suites. Run `make test-isolation` and `make test-chaos` separately. Avoid concurrent resets against a shared test database. Live evaluations require their own reviewed configuration.

Use the `test-runner` agent and request `safety-reviewer` before committing changes to money, approvals, tenancy, RLS or migrations. Push to the test branch first. Verify the tested revision in a browser across tenant shapes, authorized and denied roles, refreshes and mobile widths. Record outcomes, skipped checks and outstanding risks in the developer log and sprint tracker. Have `scrum-master` verify acceptance criteria before closing a story. Promote the verified revision to main after the required checks pass.
