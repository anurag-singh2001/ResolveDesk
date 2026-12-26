"""S24: simulated delivery-partner webhooks: partner_endpoints, partner_events, lookup function.

Everything here serves a SIMULATION (no real partner is connected or claimed).

- partner_endpoints: one simulated webhook endpoint per delivery-app source and location.
  Tenant-owned, RLS enabled AND forced with the standard policy. The app role may only SELECT
  it (INSERT, UPDATE, DELETE and TRUNCATE are taken away); the dev seed writes it as the
  maintenance role. No signing secret is stored: it is derived from the server secret.
- partner_endpoint_lookup(endpoint uuid): the webhook arrives with no login, so the receiver
  must find the endpoint's tenant before any tenant is set, which RLS (rightly) never allows the
  app role. This SECURITY DEFINER function, owned by the migration owner (0013 pattern), returns
  tenant_id, source_key, location_id and a disabled flag for ONE endpoint id, and nothing else:
  no label, no list, no other tenant's data. The app role may only EXECUTE it. It relies on the
  owner having BYPASSRLS (true on Neon, see migrations/rls.py); without it the function returns
  no rows, which fails closed (every request gets the uniform 401).
- partner_events: every request a known endpoint received and its outcome. RLS forced;
  append-only for the app role (SELECT, INSERT). The partial unique index on
  (tenant_id, endpoint_id, event_id) for applied and ignored events is the idempotency key: a
  repeat is logged as `duplicate` and changes nothing. Rejected and invalid requests keep
  event_id NULL (CHECK), so a rejected event_id can never block a later valid one.

The maintenance role keeps the default table rights (migration 0010) for the seed and test
cleanup; the platform role gets nothing.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_rls, enable_rls

APP_ROLE = "resolvedesk_app"
PLATFORM_ROLE = "resolvedesk_platform"
ENDPOINTS = "partner_endpoints"
EVENTS = "partner_events"
LOOKUP = "partner_endpoint_lookup"

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
    ]  # fmt: skip


def _grants(sql: str) -> None:
    """Fail loudly if the app role is missing: a skipped REVOKE would leave rights too wide."""
    op.execute(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN "
        f"RAISE EXCEPTION 'role {APP_ROLE} missing: run scripts/neon_bootstrap.sql first'; "
        f"END IF; {sql}; "
        f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{PLATFORM_ROLE}') THEN "
        f"REVOKE ALL ON {ENDPOINTS}, {EVENTS} FROM {PLATFORM_ROLE}; END IF; END $$"
    )


def upgrade() -> None:
    op.create_table(
        ENDPOINTS,
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        *_stamps(),
        sa.Column("source_key", sa.String(32), nullable=False),
        sa.Column("location_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id", "location_id"], ["locations.tenant_id", "locations.id"]),
        sa.UniqueConstraint("tenant_id", "id", name="uq_partner_endpoints_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "source_key", "location_id", name="uq_partner_endpoints_source_location"
        ),
        sa.CheckConstraint("source_key ~ '^[a-z][a-z0-9_]{0,31}$'", name="ck_partner_endpoints_source"),
    )  # fmt: skip
    op.create_index("ix_partner_endpoints_tenant_id", ENDPOINTS, ["tenant_id"])
    enable_rls(ENDPOINTS)  # ENABLE + FORCE ROW LEVEL SECURITY + tenant_isolation policy

    op.create_table(
        EVENTS,
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        *_stamps(),
        sa.Column("endpoint_id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.String(80), nullable=True),
        sa.Column("type", sa.String(32), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("order_ref", sa.String(64), nullable=True),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "summary", postgresql.JSONB(astext_type=sa.Text()), server_default="{}",
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "endpoint_id"], ["partner_endpoints.tenant_id", "partner_endpoints.id"]
        ),
        sa.CheckConstraint(
            "status IN ('applied', 'duplicate', 'ignored', 'rejected', 'invalid')",
            name="ck_partner_events_status",
        ),
        sa.CheckConstraint(
            "(status IN ('applied', 'duplicate', 'ignored')) = (event_id IS NOT NULL)",
            name="ck_partner_events_event_id",
        ),
    )  # fmt: skip
    op.create_index("ix_partner_events_tenant_id", EVENTS, ["tenant_id"])
    op.create_index("ix_partner_events_tenant_received", EVENTS, ["tenant_id", "received_at"])
    op.create_index(
        "uq_partner_events_event",
        EVENTS,
        ["tenant_id", "endpoint_id", "event_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('applied', 'ignored')"),
    )
    enable_rls(EVENTS)

    for table in (ENDPOINTS, EVENTS):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    op.execute(
        f"""
        CREATE FUNCTION {LOOKUP}(endpoint uuid)
        RETURNS TABLE (tenant_id uuid, source_key text, location_id uuid, disabled boolean)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT e.tenant_id, e.source_key::text, e.location_id, e.disabled_at IS NOT NULL
            FROM public.{ENDPOINTS} e
            WHERE e.id = endpoint
        $$
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {LOOKUP}(uuid) FROM PUBLIC")
    _grants(
        f"GRANT EXECUTE ON FUNCTION {LOOKUP}(uuid) TO {APP_ROLE}; "
        f"GRANT SELECT ON {ENDPOINTS} TO {APP_ROLE}; "
        f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON {ENDPOINTS} FROM {APP_ROLE}; "
        f"GRANT SELECT, INSERT ON {EVENTS} TO {APP_ROLE}; "
        f"REVOKE UPDATE, DELETE, TRUNCATE ON {EVENTS} FROM {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {LOOKUP}(uuid)")
    disable_rls(EVENTS)
    op.drop_table(EVENTS)
    disable_rls(ENDPOINTS)
    op.drop_table(ENDPOINTS)
