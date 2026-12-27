"""Migration 0044 (S27.9) rendered as offline SQL, without a database. The live rights are checked
in tests/isolation/test_scenario_lab_routes.py."""

import importlib.util
import io
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

PATH = Path(__file__).resolve().parents[2] / "migrations/versions/0044_lab_run_requests.py"


def _sql(step: str) -> str:
    spec = importlib.util.spec_from_file_location("m0044", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buf = io.StringIO()
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buf}
    )
    with Operations.context(ctx):
        getattr(module, step)()
    return " ".join(buf.getvalue().split())


def test_revision_follows_0043():
    text = PATH.read_text(encoding="utf-8")
    assert 'revision: str = "0044"' in text and 'down_revision: str | None = "0043"' in text


def test_the_key_is_unique_and_no_role_gets_a_table_right():
    sql = _sql("upgrade")
    assert "request_key varchar(64) PRIMARY KEY" in sql
    assert "ON CONFLICT ON CONSTRAINT lab_run_requests_pkey DO NOTHING" in sql
    assert "REVOKE ALL ON lab_run_requests FROM PUBLIC" in sql
    assert "GRANT SELECT" not in sql and "GRANT INSERT" not in sql


def test_only_the_platform_role_may_call_the_function_and_its_search_path_is_fixed():
    sql = _sql("upgrade")
    fn = "platform_lab_run_claim(text, text, text, text)"
    assert "SECURITY DEFINER SET search_path = pg_catalog, pg_temp" in sql
    assert f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC" in sql
    assert sql.count("GRANT EXECUTE") == 1
    assert f"GRANT EXECUTE ON FUNCTION {fn} TO resolvedesk_platform" in sql


def test_downgrade_drops_both():
    sql = _sql("downgrade")
    assert "DROP FUNCTION IF EXISTS platform_lab_run_claim(text, text, text, text)" in sql
    assert "DROP TABLE IF EXISTS lab_run_requests" in sql
