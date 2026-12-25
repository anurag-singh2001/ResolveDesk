"""S23.C2: channel_requests, an HQ owner's "we use this" request for a catalogue channel.

Tenant-owned: tenant_id, RLS enabled AND forced with the standard tenant policy
(migrations/rls.py). Append-only for the app role: UPDATE, DELETE and TRUNCATE are taken away
(it keeps SELECT and INSERT from the default privileges), so a request is never silently changed.
A request carries a contact name and an email or phone (at least one, by CHECK) and a short note.
`request_day` is the tenant's local date; the unique key (tenant_id, channel_key, request_day)
allows one request per channel per day, so a repeat cannot flood the platform list. Nothing is
sent anywhere.

The platform owner reads the list only through `platform_channel_requests_v` (S9.1 pattern: an
owner-owned view with security_barrier, SELECT granted to resolvedesk_platform only, taken back
from the app and maintenance roles; no table grant). Unlike the aggregate views it returns the
business contact the HQ owner typed in for the platform: that is the whole point of a request
(owner decision 2026-12-25). It returns name, channel, contact and date only: no note, no row
id, no tenant id and no user id.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.rls import disable_rls, enable_rls

APP_ROLE = "resolvedesk_app"
PLATFORM_ROLE = "resolvedesk_platform"
TABLE = "channel_requests"
VIEW = "platform_channel_requests_v"

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("channel_key", sa.String(32), nullable=False),
        sa.Column("contact_name", sa.String(120), nullable=False),
        sa.Column("contact_email", sa.String(254), nullable=True),
        sa.Column("contact_phone", sa.String(20), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("request_day", sa.Date(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id", "created_by"], ["users.tenant_id", "users.id"]),
        sa.CheckConstraint(
            "contact_email IS NOT NULL OR contact_phone IS NOT NULL",
            name="ck_channel_requests_contact",
        ),
        sa.CheckConstraint("char_length(note) <= 500", name="ck_channel_requests_note"),
        sa.UniqueConstraint(
            "tenant_id", "channel_key", "request_day", name="uq_channel_requests_day"
        ),
    )  # fmt: skip
    op.create_index("ix_channel_requests_tenant_id", TABLE, ["tenant_id"])
    enable_rls(TABLE)  # ENABLE + FORCE ROW LEVEL SECURITY + tenant_isolation policy
    op.execute(
        f"CREATE TRIGGER trg_{TABLE}_updated_at BEFORE UPDATE ON {TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN "
        f"RAISE EXCEPTION 'role {APP_ROLE} missing: run scripts/neon_bootstrap.sql first'; "
        f"END IF; GRANT SELECT, INSERT ON {TABLE} TO {APP_ROLE}; "
        f"REVOKE UPDATE, DELETE, TRUNCATE ON {TABLE} FROM {APP_ROLE}; "
        f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{PLATFORM_ROLE}') THEN "
        f"REVOKE ALL ON {TABLE} FROM {PLATFORM_ROLE}; END IF; END $$"
    )

    op.execute(
        f"""
        CREATE VIEW {VIEW} WITH (security_barrier = true, security_invoker = false) AS
        SELECT o.slug::text AS tenant_slug, o.name::text AS tenant_name,
               r.channel_key::text AS channel_key, r.contact_name::text AS contact_name,
               r.contact_email::text AS contact_email, r.contact_phone::text AS contact_phone,
               r.created_at AS requested_at
        FROM public.{TABLE} r JOIN public.organizations o ON o.id = r.tenant_id
        """
    )
    op.execute(
        f"""
        DO $$ DECLARE r text; BEGIN
            FOREACH r IN ARRAY ARRAY['{APP_ROLE}', 'resolvedesk_maint'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format('REVOKE ALL ON {VIEW} FROM %I', r);
                END IF;
            END LOOP;
        END $$
        """
    )
    op.execute(f"REVOKE ALL ON {VIEW} FROM PUBLIC")
    op.execute(f"GRANT SELECT ON {VIEW} TO {PLATFORM_ROLE}")


def downgrade() -> None:
    op.execute(f"DROP VIEW IF EXISTS {VIEW}")
    disable_rls(TABLE)
    op.drop_table(TABLE)
