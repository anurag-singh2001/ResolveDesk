"""Demo preflight against the test database: it reads every tenant and changes no rows.

Runs for every tenant folder and never names one. Needs TEST_DATABASE_URL (skipped otherwise).
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.db import read_only_tenant_session, tenant_session
from app.core.models import (
    ActionProposal,
    Approval,
    AuditEvent,
    Case,
    Customer,
    DomainEvent,
    Execution,
    RefundOperation,
    Signal,
    TenantSetting,
    Transaction,
    WorkflowRun,
)
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import tenant_dirs
from scripts import demo_check

TABLES = (
    Transaction,
    Customer,
    Case,
    WorkflowRun,
    ActionProposal,
    Approval,
    Execution,
    RefundOperation,
    TenantSetting,
    AuditEvent,
    DomainEvent,
    Signal,
)


def _counts(engine, slug: str) -> dict[str, int]:
    with tenant_session(tenant_id_for(slug), engine) as s:
        return {t.__tablename__: s.scalar(select(func.count()).select_from(t)) for t in TABLES}


def test_demo_check_changes_no_rows(app_engine, seeded_history):
    slugs = [cfg.slug for cfg in seeded_history.values()]
    before = {slug: _counts(app_engine, slug) for slug in slugs}
    code, checks = demo_check.run([], engine=app_engine, folders=tenant_dirs())
    after = {slug: _counts(app_engine, slug) for slug in slugs}
    assert after == before
    names = {(c.business, c.name) for c in checks}
    for slug in slugs:
        assert (slug, "database read") not in names, "the tenant could not be read"
        assert (slug, "fair use (30 days)") in names
        assert (slug, "stuck cases") in names
        assert (slug, "growth signal") in names  # PASS, WARN or N/A, read from the real DB
    assert ("-", "database role") in names
    assert code in (0, 1)


def test_read_only_session_refuses_writes(app_engine, seeded_history, tenant):
    tid = tenant_id_for(seeded_history[tenant.name].slug)
    with read_only_tenant_session(tid, app_engine) as s:
        assert s.scalar(text("SHOW transaction_read_only")) == "on"
        assert s.scalar(text("SELECT current_setting('app.tenant_id')")) == str(tid)
        with pytest.raises(DBAPIError, match="read-only"):
            s.execute(text("UPDATE tenant_settings SET updated_at = :t"), {"t": datetime.now(UTC)})
