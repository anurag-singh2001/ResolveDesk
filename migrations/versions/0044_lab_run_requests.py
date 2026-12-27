"""S27.9: lab_run_requests, so one paid scenario lab request starts one run.

A lab run calls the real models and costs money. The page sends one key per request; the primary
key makes a repeat (a retry after a lost answer) find the first request instead of starting again.
It is stored, not held in memory, so a server restart does not forget it.

The platform role keeps no right on any table: it claims a key through one SECURITY DEFINER
function, like platform_audit_record (0028). There is no tenant data here, only the key, who asked,
a hash of the choices and the run id, so there is no tenant_id and no RLS; no other role can read
it. The downgrade drops the keys only; runs and their reports are files.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "resolvedesk_platform"
FUNCTION = "platform_lab_run_claim(text, text, text, text)"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE lab_run_requests (
            request_key varchar(64) PRIMARY KEY CHECK (request_key <> ''),
            actor varchar(64) NOT NULL CHECK (actor <> ''),
            choices_hash varchar(64) NOT NULL,
            run_id varchar(32) NOT NULL,
            requested_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("REVOKE ALL ON lab_run_requests FROM PUBLIC")
    # Default privileges may have handed the new table to a role: take that back.
    op.execute(
        f"""
        DO $$ DECLARE r text; BEGIN
            FOREACH r IN ARRAY ARRAY['resolvedesk_app', 'resolvedesk_maint', '{ROLE}'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format('REVOKE ALL ON lab_run_requests FROM %I', r);
                END IF;
            END LOOP;
        END $$
        """
    )
    # Two calls with one key: the second waits on the first's insert, then reads its row.
    # Without a run id it only looks the key up: no row means the key was never used.
    op.execute(
        """
        CREATE FUNCTION platform_lab_run_claim(
            p_key text, p_actor text, p_choices_hash text, p_run_id text
        )
        RETURNS TABLE (is_new boolean, run_id text, choices_hash text)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
        DECLARE v_new boolean := false;
        BEGIN
            IF p_run_id IS NOT NULL THEN
                INSERT INTO public.lab_run_requests (request_key, actor, choices_hash, run_id)
                VALUES (p_key, left(p_actor, 64), p_choices_hash, p_run_id)
                ON CONFLICT ON CONSTRAINT lab_run_requests_pkey DO NOTHING;
                v_new := FOUND;
            END IF;
            RETURN QUERY
                SELECT v_new, q.run_id::text, q.choices_hash::text
                FROM public.lab_run_requests q WHERE q.request_key = p_key;
        END
        $$
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO {ROLE}")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}")
    op.execute("DROP TABLE IF EXISTS lab_run_requests")
