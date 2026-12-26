"""Migration 0041 (S23.C2) rendered as offline SQL, without a database.

Proves the new tenant table gets forced RLS with the standard policy, an append-only app role,
no platform table grant, and a platform-only view. The live checks (RLS really forced, the app
role really denied) are in tests/isolation, run against a database.
"""

import importlib.util
import io
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

from migrations.rls import TENANT_PREDICATE

PATH = Path(__file__).resolve().parents[2] / "migrations/versions/0041_channel_requests.py"


def _sql(step: str) -> str:
    spec = importlib.util.spec_from_file_location("m0041", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buf = io.StringIO()
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buf}
    )
    with Operations.context(ctx):
        getattr(module, step)()
    return " ".join(buf.getvalue().split())


def test_revision_follows_0040():
    text = PATH.read_text(encoding="utf-8")
    assert 'revision: str = "0041"' in text and 'down_revision: str | None = "0040"' in text


def test_table_has_tenant_id_and_forced_rls_with_the_standard_policy():
    sql = _sql("upgrade")
    assert "CREATE TABLE channel_requests" in sql
    assert "tenant_id UUID NOT NULL" in sql
    assert "ALTER TABLE channel_requests ENABLE ROW LEVEL SECURITY" in sql
    assert "ALTER TABLE channel_requests FORCE ROW LEVEL SECURITY" in sql
    predicate = " ".join(TENANT_PREDICATE.split())
    assert f"CREATE POLICY tenant_isolation ON channel_requests USING ({predicate})" in sql
    assert "contact_email IS NOT NULL OR contact_phone IS NOT NULL" in sql
    assert "char_length(note) <= 500" in sql
    assert "request_day DATE NOT NULL" in sql
    assert "CONSTRAINT uq_channel_requests_day UNIQUE (tenant_id, channel_key, request_day)" in sql


def test_app_role_is_append_only_and_platform_has_no_table_grant():
    sql = _sql("upgrade")
    assert "GRANT SELECT, INSERT ON channel_requests TO resolvedesk_app" in sql
    assert "REVOKE UPDATE, DELETE, TRUNCATE ON channel_requests FROM resolvedesk_app" in sql
    assert "REVOKE ALL ON channel_requests FROM resolvedesk_platform" in sql


def test_platform_reads_only_through_its_view():
    sql = _sql("upgrade")
    assert "CREATE VIEW platform_channel_requests_v WITH (security_barrier = true" in sql
    assert "REVOKE ALL ON platform_channel_requests_v FROM PUBLIC" in sql
    assert "GRANT SELECT ON platform_channel_requests_v TO resolvedesk_platform" in sql
    view = sql.split("CREATE VIEW platform_channel_requests_v", 1)[1].split("FROM public", 1)[0]
    for hidden in ("r.id", "r.tenant_id", "r.created_by", "note"):
        assert hidden not in view


def test_downgrade_drops_view_then_table():
    sql = _sql("downgrade")
    assert sql.index("DROP VIEW IF EXISTS platform_channel_requests_v") < sql.index(
        "DROP TABLE channel_requests"
    )
