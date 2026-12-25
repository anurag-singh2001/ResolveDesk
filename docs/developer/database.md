# Database and tenant isolation

ResolveDesk uses PostgreSQL on Neon, SQLAlchemy 2, psycopg, Alembic and pgvector. Start with `app/core/models.py` for domain mappings and `docs/developer/schema.md` for column details. Read `migrations/versions/` for database policies, indexes, grants, functions and platform views. The ORM alone cannot explain what a connection can see or change.

## Which database will this command touch?

The inventory in `docs/sprints/sprint-15-retention.md` recorded one Neon branch on 18 December 2026. Demo and test occupied separate databases on that branch. A third evaluation database existed, with no confirmation that its data was disposable. Recheck the target before writing. Checking out a Git branch leaves database selection unchanged.

| Connection role | Demo or application | Disposable tests | Responsibility |
| --- | --- | --- | --- |
| Application | `DATABASE_URL` | `TEST_DATABASE_URL` | Pooled request and job traffic with row-level security |
| Migration | `MIGRATION_DATABASE_URL` | `TEST_MIGRATION_DATABASE_URL` | Direct owner connection for schema changes and shared pack writes |
| Maintenance | `MAINT_DATABASE_URL` | `TEST_MAINT_DATABASE_URL` | Tenant-scoped cleanup with permission to delete engine records |

Within each column, verify the same project, branch and database across all three roles. Between columns, require distinct databases. `APP_ENV` controls application behaviour. The fixtures in `tests/conftest.py` explicitly select the test connections, migrate the target and can replace tenant history. Setting the environment to test alone leaves ordinary scripts using the application connections.

`make db-check` runs `scripts/db_check.py` against both application roles. It checks connectivity, the vector extension and whether the roles are superusers or can bypass row security. It cannot establish that the databases differ or validate the other roles. Keep `PLATFORM_DATABASE_URL` separate. Migration `0028_platform_admin_role.py` restricts the platform role to approved views and functions, outside tenant request handling.

## How a request acquires a tenant

1. `app/api/deps.py` reads the bearer identity and extracts the tenant and user IDs. During setup, `tenant_id_for` in `app/core/tenancy.py` derives stable organization identifiers from tenant slugs.
2. `tenant_session` in `app/core/db.py` validates the tenant UUID, starts a transaction and sets `app.tenant_id` with transaction-local `set_config`. The setting expires at transaction end, which allows the pool to reuse a connection for another tenant.
3. `migrations/rls.py` enables and forces row-level security (RLS). Both `USING` and `WITH CHECK` compare the row's `tenant_id` with the current setting. Missing and empty settings yield no readable rows and prevent inserts for the application role. An owner with `BYPASSRLS` must still filter explicitly.
4. Within that transaction, `load_context` resolves the actor's current authorization. Check role, permitted brands and locations or authenticated customer ownership. A customer and a staff member can share the same tenant. Use `visible_case` in `app/api/routes_cases.py` and the authorized order relationship before returning evidence.

For new tables, include tenant identity in foreign keys so a child cannot reference a parent in a different organization. Register tenant models in `TENANT_MODELS`, apply RLS in the migration and test missing context, cross-tenant writes and narrower same-tenant visibility. Close the transaction before contacting an external provider. Background work must acquire its own scoped session.

## Follow a case through storage

| Domain | Relationships and invariants |
| --- | --- |
| Organization | `organizations` anchors the tenant. `location_brands` joins branches to brands. `memberships` links users to roles, with brand and location grants. `tenant_settings` and `feature_flags` customize the shared vertical pack. |
| Order | `transactions` records customer, brand and location. Join `line_items`, `payments` and `fulfilments` for facts. Monetary amounts use integer paise. |
| Support | `tickets` and `ticket_messages` hold the conversation. `cases` connects the customer and order to `workflow_runs`. Consent history, data requests and erasure notices have separate records. |
| Decision | `action_proposals` binds action, case and parameters to a hash. Follow supersessions and check approval hash and expiry before execution. Inspect `executions`, `verifications` and order-level `refund_operations` before retrying. |
| Evidence | `audit_events` and `domain_events` preserve business history. `llm_usage` records model activity. `job_runs` and `platform_job_runs` distinguish tenant work from platform work. |
| Growth | `signals` support campaign planning. Audience membership, campaign approvals, playbook entries and manual spend are separate from support decisions. |

## Retrieval storage

Migration `0012_policy_documents_and_chunks.py` groups sections under `policy_documents` by tenant and document key. Effective dates use an exclusive end. Scope can be tenant-wide, brand-specific or location-specific. A composite foreign key ties `policy_chunks` to its document and cascades physical deletion. Section references are unique within a tenant. Python `meta` maps to the JSONB column `metadata`. The vector index uses HNSW with cosine distance over 384 dimensions.

Migration `0038_policy_pdf_lifecycle.py` adds source type, publication state, uploader and page count. The application stores derived content and vectors. The business retains the original. Markdown synchronization in `app/rag/ingest.py` limits cleanup to Markdown records. Model retrieval excludes PDFs. A separate selector checks reviewed case policies. A populated index alone does not authorize an excerpt.

Migration `0039_policy_pdf_review.py` adds six nullable columns to the existing RLS-protected `policy_documents` table. A composite foreign key keeps reviewers inside the tenant. A check constraint requires complete review evidence for new indexed publications. Existing publications have no approved passage and stay staff-only. Revocation preserves evidence for later retention processing. Treat `public_passage` as sensitive derived text during cleanup and recovery.

Migration `0040_pdf_retention.py` adds `organizations.pdf_retention_days` with a default of seven and a range of 1–30. Five nullable lifecycle fields on `policy_documents` record retirement time and reason, purge deadline, hold and completion. Existing forced RLS and tenant grants still apply. Earlier revocations have unknown cutoffs and require review. A database constraint prevents a completed purge before its deadline or while held.

The PDF lifecycle uses the tenant policy lock for publication, retirement, setting changes, holds and cleanup. Deadlines use elapsed 24-hour days from the earliest cutoff. An expired draft or published version is inaccessible before the daily job persists the transition. Markdown and support-message retention are independent.

S16.2b uses existing validation and audit JSON fields. A shared transaction advisory lock on the tenant protects case decisions even when the policy query finds zero rows. Publication and withdrawal take the exclusive lock before locking document rows. The selector then reads the current evidence in a separate statement. Release the transaction before calling any external service.

## Channel requests and the platform view

`channel_requests` (migration 0041) is tenant-owned with forced RLS. The app role may only select and insert, so a request is never edited or deleted by request code. The platform role has no grant on the table. It reads `platform_channel_requests_v`, an owner-owned view with `security_barrier` that returns tenant slug and name, channel key, contact and time, with no note and no row, tenant or user id. The route shows at most 100 requests per tenant, so one tenant cannot push the others out. A unique key on (tenant, channel, `request_day`, the tenant's local date) allows one request per channel per day; a repeat returns the saved request. The app and maintenance roles have no grant on the view. The channel catalogue itself is not a table: it lives in the vertical pack definition stored in `vertical_packs`, so a pack reload is needed before a new card shows.

## Schema changes and recovery

Compare `uv run alembic heads` with `uv run alembic current` on the intended target. `migrations/env.py` accepts an explicit connection URL override for tests. Otherwise it uses the migration setting. Review grants and rollback effects before upgrading. `make migrate` upgrades to head and calls the development refresh. Seeding is a separate, history-replacing operation.

The approved demo policy keeps six hours of Neon history. Before a risky migration or first purge, take a manual snapshot, set a 24-hour expiry and verify it. These are operator steps. An in-place branch restore would roll back demo and test together.

Restore into isolation with traffic, workers, connectors and model calls disabled. Reconcile revocations, replacements, expiry and purges against trusted history outside the restore. If evidence is incomplete, quarantine restored PDFs and reissue from reviewed originals. Reconcile execution keys with provider outcomes before resuming work. Verify isolation and removal checks, record temporary copies and confirm their expiry.
