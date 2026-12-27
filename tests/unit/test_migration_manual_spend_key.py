"""Migration 0043 (S25.10) rendered as offline SQL, without a database."""

import importlib.util
import io
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core.models import ManualSpend

PATH = Path(__file__).resolve().parents[2] / "migrations/versions/0043_manual_spend_key.py"


def _sql(step: str) -> str:
    spec = importlib.util.spec_from_file_location("m0043", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buf = io.StringIO()
    ctx = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buf}
    )
    with Operations.context(ctx):
        getattr(module, step)()
    return " ".join(buf.getvalue().split())


def test_revision_follows_0042():
    text = PATH.read_text(encoding="utf-8")
    assert 'revision: str = "0043"' in text and 'down_revision: str | None = "0042"' in text


def test_key_is_optional_and_unique_per_tenant_and_person():
    sql = _sql("upgrade")
    assert "ADD COLUMN idempotency_key VARCHAR(64);" in sql  # nullable: old entries have none
    assert (
        "CREATE UNIQUE INDEX uq_growth_manual_spend_key ON growth_manual_spend "
        "(tenant_id, entered_by, idempotency_key) WHERE idempotency_key IS NOT NULL"
    ) in sql
    assert "GRANT" not in sql and "POLICY" not in sql  # append-only and RLS are untouched


def test_model_matches_the_index():
    index = next(i for i in ManualSpend.__table__.indexes if i.name == "uq_growth_manual_spend_key")
    assert index.unique
    assert [c.name for c in index.columns] == ["tenant_id", "entered_by", "idempotency_key"]


def test_downgrade_removes_the_key_and_no_entry():
    sql = _sql("downgrade")
    assert "DROP INDEX uq_growth_manual_spend_key" in sql
    assert "DROP COLUMN idempotency_key" in sql
    assert "DELETE" not in sql and "DROP TABLE" not in sql
