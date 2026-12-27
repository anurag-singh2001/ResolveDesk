# System architecture

ResolveDesk runs customer support and business operations for multiple businesses on a shared application. A customer starts from an order. Staff can investigate, approve a remedy and check the provider's result. Start debugging with the tenant, the authenticated role, the order and the recorded case state. These determine which actions and evidence the application may expose.

## Processes and entry points

| Surface | Entry point | Responsibility |
| --- | --- | --- |
| Tenant web app | `web/src/main.tsx` and `web/src/App.tsx` | Theme, browser history, authentication, lazy pages and role gates |
| Platform console | `/platform` and `app/api/routes_platform.py` | Operator sign-in, cross-business monitoring and scenario tools |
| HTTP API | `app/main.py` | Creates FastAPI, installs middleware, registers routers and owns process startup and shutdown |
| Workflow runtime | `app/engine/` | Case transitions, approvals, execution, verification and recovery |
| Persistence | `app/core/db.py`, `app/core/models.py` and `migrations/` | Transaction boundaries, SQLAlchemy mappings and Alembic revisions |
| Integrations | `app/connectors/` and `mocks/` | Provider contracts, mock implementations and optional persistent demo state |
| Developer tools | `scripts/`, `simulator/`, `evals/` and `ui/` | Operational commands, synthetic history, evaluation harness and Streamlit debug UI |

The React client and API run separately in development. Open `/docs` on the **web origin** for this handbook. On the **API origin**, `/docs` opens FastAPI's interactive endpoint reference. For instructions written for end users, open `/help`. The help loader in `web/src/manual/index.ts` renders role manuals from `docs/manual/` with Marked and sanitizes the result with DOMPurify.

## Technology and version sources

Use `pyproject.toml` for Python constraints, `uv.lock` for resolved packages and `web/package.json` with its npm lockfile for the client. These versions describe the repository snapshot. Check the lockfiles when reproducing behavior across machines.

| Layer | Components |
| --- | --- |
| Runtime | Python 3.12, Uvicorn 0.54.0, FastAPI 0.161.0, Pydantic 2.14.1, PyJWT 2.15.1 |
| Storage | Neon PostgreSQL, pgvector extension, SQLAlchemy 2.1.6, psycopg 3.3.6, Alembic 1.20.1 |
| Agent execution | LangGraph 1.2.17, LangChain Core 1.7.0, LangGraph Postgres checkpointer 3.2.0 |
| Document processing | pypdf 7.3.1, FastEmbed 0.9.0, pgvector Python adapter 0.5.1 |
| Browser | React 18.3.1, React Router 6.30.6, TypeScript 5.6.3, Vite 6.4.5, Tailwind CSS 3.4.15, Recharts 2.15.4 |
| Engineering | Node 20 in CI, Vitest 3.2.7, pytest 9.1.1, Ruff 0.17.2, Streamlit 1.66.1 |

## From a business folder to a running tenant

`verticals/coffee_chain.yaml` and `verticals/cloud_kitchen.yaml` define reusable business packs. Each folder under `tenants/` combines `tenant.yaml`, `catalogue.csv`, policy Markdown and YAML scenarios. The demo folders are `brewco` and `spice_route`. Start with `app/core/verticals.py` for the pack contract and `app/core/tenant_config.py` for the business configuration.

`app/core/tenant_loader.py` imports configuration with stable identifiers derived from slugs. Loading unchanged configuration is idempotent. Generating synthetic order history is a separate operation that can replace existing data. Keep configuration refresh and scenario reseeding separate in development.

`app/core/settings_resolver.py` starts with pack defaults and applies organization, brand and location overrides in order. A value setting can be replaced. A limit takes the smaller of its inherited value and the override. To debug a refund cap, inspect every level for the order's brand and location. Monetary fields ending in `_paise` store integers. Check `app/core/business_time.py` before comparing an event timestamp with a local business date.

## Trace a customer order request

1. The browser discovers businesses via `GET /auth/businesses` and signs in with `POST /auth/login`. `GET /me` supplies the current identity and capabilities. The client in `web/src/api/client.ts` attaches the bearer token, parses JSON and reports authenticated 401 responses to the session handler.
2. A customer opens `/orders/:orderId`. `app/api/deps.py` verifies the token and starts a tenant transaction for `GET /orders/{order_id}`. `tenant_session` sets `app.tenant_id` locally to that transaction for PostgreSQL row-level security.
3. `app/core/tenancy.py` builds `TenantContext` from the current user and membership rows. The API reloads permissions on each request. Customer orders must belong to the authenticated customer's record. Location managers and franchisee owners have assigned locations and any applicable brand restrictions. HQ access stays inside its business.
4. `app/api/routes_orders.py` applies `visible_orders()` before returning the order, names, line items and fulfilled quantities. An inaccessible order looks missing. For cases, `visible_case` also checks case ownership and the linked order.
5. A successful authenticated POST or PUT emits `resolvedesk:changed` in the browser. The request's database dependency closes before background workflow work starts. A successful submission can therefore appear in the UI before a provider result exists.

Check identity for a 401, role for a 403 and object scope or disabled features for a 404. Browser navigation guards improve usability. Each router must independently enforce access.

## Find the screen for a change

Start with `web/src/lib/roles.ts` for navigation and `web/src/App.tsx` for route guards. Check both when adding a page or changing a permission.

| Area | Browser routes | Server behavior to inspect |
| --- | --- | --- |
| HQ home | `/home` | `routes_home.py` with the pure rules in `app/core/home.py`. HQ and franchisee owners only (403 otherwise, like `/insights`); it is their landing page in `homePath`. Location managers land on `/queue`. |
| Support | `/cases`, `/queue`, `/dashboard` | Staff work by assigned scope. Customers see their own cases only. |
| Business performance | `/insights`, `/segments` | HQ and franchisee owners can open insights. Staff can view segment aggregates independently of growth. `routes_segments.py` suppresses small groups below `small_cell_min` for non-HQ users. |
| Campaigns | `/growth`, `/growth/calendar`, `/growth/brands` | Require staff and the business feature flag. The brand view also requires HQ. |
| Channels | `/channels` | HQ and franchisee owners. `routes_channels.py` reads the catalogue from the vertical pack and computes each status in `app/core/channels.py`. Only HQ may post a request. |
| Policies | `/policies` | `routes_policies.py` scopes document visibility and restricts PDF changes to HQ. |
| Demo tools | `/demo` | HQ browser view. Check the environment guard around the admin router before debugging an unavailable operation. |

## Build a web screen from the shared pieces

Rules live in `.claude/skills/ui-standards/SKILL.md`. Use these before writing anything new.

| Need | Use |
| --- | --- |
| Read data | `lib/useApi.ts`; `keepPrevious` for filters only; show `refreshError` |
| Loading, empty, error, no match, offline | `components/states.tsx` (`Section`, skeletons, `Updating`, `NoMatch`) |
| A write that matters | `lib/useAction.ts` with a read-only `check`; set `guarded` only when the server refuses duplicates |
| Keyboard focus through an action | `useKeepFocus(box, busy)` in `lib/useFocusWhenLost.ts`; `PageError` when a page's record did not load |
| A low-risk choice | `lib/useOptimistic.ts`; never money, approvals, campaigns, policy, consent or privacy |
| "Did my send arrive?" | `lib/arrived.ts` with a key lookup (`/customer/sent/{key}`, `/policies/uploads/{key}`); one `newKey()` per form until the server answers |
| Confirm step | `components/ConfirmPanel.tsx` |
| Focus after a control goes away | `lib/useFocusWhenLost.ts` |
| A wide table | `ScrollRegion` in `components/ui.tsx` (a keyboard stop only while it scrolls) |
| Filters | `lib/useFilters.ts` and `components/FilterBar.tsx`, kept in the address |
| Title, heading focus, scroll | `lib/usePageArrival.ts`; add the route's title there |

Reads stop after 30 seconds, writes after 60, and uploads and other slow calls after 180. In development, run `await __axeCheck()` in the browser console to check a page in both themes. The platform portal still has its own fetch code without these limits (S27.5).

## Separate the operator from tenant staff

An `hq_owner` manages one business, including its PDF lifecycle and privacy queue. The platform operator has a separate login, signing key, token audience and restricted database access to aggregate views. `app/core/platform_auth.py` rejects tenant tokens on operator routes. Platform tokens omit tenant identity and cannot authorize tenant calls.

The portal's **Channel requests** page (`GET /platform/channel-requests`) is the one platform read that is not an aggregate: it lists the business contact an HQ owner typed into a "we use this" request, through the `platform_channel_requests_v` view.

Platform routes return 404 when required configuration is absent. Inspect `PLATFORM_ADMIN_EMAIL`, `PLATFORM_ADMIN_PASSWORD_HASH`, `PLATFORM_DATABASE_URL` and the separate `PLATFORM_JWT_SECRET` configuration by name only. Scenario execution also requires a distinct writable scratch database. Keep these settings server-side.

## Local startup and operational checks

1. Install Python dependencies with `uv sync --frozen` and run `npm ci` inside `web/`. Review `env.example` and `app/config.py`. Settings are cached. Restart the process after changing the environment or the file selected by `ENV_FILE`.
2. Start `make api` at port 8000 and `make web` at the usual Vite port 5173. The browser uses `VITE_API_URL`, defaulting to `http://localhost:8000`. Match the exact browser origin, including port, in the API's comma-separated `WEB_ORIGINS`.
3. `GET /health` checks the process. Verify database connectivity separately with the configured application role and a scoped read. Reserve `MIGRATION_DATABASE_URL` and `MAINT_DATABASE_URL` for their designated commands. Keep test credentials separate from demo targets.
4. Inspect startup logs for optional error recording and scheduler initialization. Either can fail while the API stays available. `MOCK_STATE_FILE` controls mock persistence. Check that setting when provider results appear to disappear after a restart.

An unset `APP_ENV` selects production safeguards. Production rejects demo authentication, the development signing secret and the model response cache. Keep credentials, customer messages and raw provider output out of developer documentation and work logs.

## Proposed case tracing

Sprint 19 is planned. The current usage and job recorder in `app/core/telemetry.py` already isolates recording errors. Keep it intact. Proposed tracing starts disabled and uses a bounded memory collector only for controlled tests. Discard its contents after each test. No new migration, production storage, export endpoint or platform permission is planned.

| Boundary | Proposed observation |
| --- | --- |
| Case requests and background work | Establish a fresh request link. Bind a workflow only after validating tenant and case access. Pass context explicitly to background tasks and clear it on exit. |
| Direct case questions | Follow `app/api/routes_case_questions.py`. Record access before any permitted lookup. Distinguish policy selection from model invocation. |
| Workflow and approval | In `app/engine/graph.py`, use the validated workflow run internally after the resume claim. Capture pause, fresh attempt, duplicate and busy outcomes separately. Cover the direct execution fallback in `app/engine/agent_runner.py`. |
| Provider, execution and verification | Distinguish cache, retry and fallback without consuming usage twice. Record provider result and verifier verdict separately. Never use diagnostics to decide payment status. |
| Evaluation | Link synthetic variants inside the test harness. Keep timing and generated IDs out of deterministic Sprint 18 artifacts. |

For the restart test, let the test harness hold a temporary mapping from a validated tenant and workflow run to a random opaque link across worker lifetimes. Never emit the mapping, raw workflow IDs or the checkpoint thread. A missing binding produces an explicit gap. The test proves worker continuity within a test run. Durable recovery after collector loss is outside this proposal.

Use fixed codes and bounded numeric fields. Exclude identifiers from business records, amounts, headers, URLs, SQL, credentials, messages, model inputs and outputs, PDF text, embeddings, document identifiers, retrieval scores and exception details. Do not perform network or storage work during a business transaction. Drop an event if the collector is unavailable. Never log its payload.

See `docs/sprints/sprint-19.md` for acceptance scenarios and remaining decisions.
