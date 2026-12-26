"""Migration 0042 (S24) rendered as offline SQL, without a database.

Both new tables get tenant_id and forced RLS with the standard policy; the app role may only
read endpoints and only read and append events; the lookup function is SECURITY DEFINER with a
fixed search_path and returns four columns for one endpoint. Live checks are in tests/isolation.
"""

import importlib.util
import io
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

from migrations.rls import TENANT_PREDICATE

PATH = Path(__file__).resolve().parents[2] / "migrations/versions/0042_partner_webhooks.py"


def _sql(step: str) -> str:
    spec = importlib.util.spec_from_file_location("m0042", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buf = io.StringIO()
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buf}
    )
    with Operations.context(ctx):
        getattr(module, step)()
    return " ".join(buf.getvalue().split())


def test_revision_follows_0041():
    text = PATH.read_text(encoding="utf-8")
    assert 'revision: str = "0042"' in text and 'down_revision: str | None = "0041"' in text


def test_both_tables_have_tenant_id_and_forced_rls():
    sql = _sql("upgrade")
    predicate = " ".join(TENANT_PREDICATE.split())
    for table in ("partner_endpoints", "partner_events"):
        assert f"CREATE TABLE {table}" in sql
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in sql
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in sql
        assert f"CREATE POLICY tenant_isolation ON {table} USING ({predicate})" in sql
    assert sql.count("tenant_id UUID NOT NULL") >= 2


def test_event_key_is_unique_for_first_outcomes_and_rejections_keep_no_event_id():
    sql = _sql("upgrade")
    assert (
        "CREATE UNIQUE INDEX uq_partner_events_event ON partner_events "
        "(tenant_id, endpoint_id, event_id) WHERE status IN ('applied', 'ignored')"
    ) in sql
    assert "(status IN ('applied', 'duplicate', 'ignored')) = (event_id IS NOT NULL)" in sql
    assert "FOREIGN KEY(tenant_id, endpoint_id) REFERENCES partner_endpoints (tenant_id, id)" in sql


def test_app_role_reads_endpoints_and_appends_events_only():
    sql = _sql("upgrade")
    assert "GRANT SELECT ON partner_endpoints TO resolvedesk_app" in sql
    assert (
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON partner_endpoints FROM resolvedesk_app" in sql
    )
    assert "GRANT SELECT, INSERT ON partner_events TO resolvedesk_app" in sql
    assert "REVOKE UPDATE, DELETE, TRUNCATE ON partner_events FROM resolvedesk_app" in sql
    assert "REVOKE ALL ON partner_endpoints, partner_events FROM resolvedesk_platform" in sql


def test_lookup_function_is_narrow_security_definer():
    sql = _sql("upgrade")
    fn = sql.split("CREATE FUNCTION partner_endpoint_lookup", 1)[1].split("$$", 2)
    head, body = fn[0], fn[1]
    assert "SECURITY DEFINER" in head and "SET search_path = pg_catalog, pg_temp" in head
    assert (
        "RETURNS TABLE (tenant_id uuid, source_key text, location_id uuid, disabled boolean)"
        in head
    )
    assert "WHERE e.id = endpoint" in body and "label" not in body
    assert "REVOKE ALL ON FUNCTION partner_endpoint_lookup(uuid) FROM PUBLIC" in sql
    assert "GRANT EXECUTE ON FUNCTION partner_endpoint_lookup(uuid) TO resolvedesk_app" in sql


def test_downgrade_drops_function_then_events_then_endpoints():
    sql = _sql("downgrade")
    assert (
        sql.index("DROP FUNCTION IF EXISTS partner_endpoint_lookup")
        < sql.index("DROP TABLE partner_events")
        < sql.index("DROP TABLE partner_endpoints")
    )
