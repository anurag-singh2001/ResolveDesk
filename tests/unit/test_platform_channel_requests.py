"""GET /platform/channel-requests (S23.C2), without a database.

A stub engine plays the platform role, records the audit call and answers the view from
in-memory rows. Made-up tenant slugs only.
"""

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api.routes_platform import (
    CHANNEL_REQUESTS_PER_TENANT,
    PLATFORM_ROLE,
    get_platform_engine,
    require_platform,
)
from app.api.routes_platform import _feature_on as feature_on
from app.main import create_app

ACTOR = "operator@example.test"
ROW = {
    "tenant_slug": "acme_eats",
    "tenant_name": "Acme Eats",
    "channel_key": "made_up_app",
    "contact_name": "A. Person",
    "contact_email": "a@example.test",
    "contact_phone": None,
    "requested_at": datetime(2026, 12, 25, 9, 0, tzinfo=UTC),
}


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows, self._scalar = rows or [], scalar

    def scalar(self):
        return self._scalar

    def mappings(self):
        return iter(self._rows)


class StubEngine:
    def __init__(self, role: str = PLATFORM_ROLE):
        self.role = role
        self.audits: list[dict] = []
        self.sql: list[str] = []

    def begin(self):
        engine = self

        class _Ctx:
            def __enter__(self):
                return engine

            def __exit__(self, *exc):
                return False

        return _Ctx()

    def execute(self, clause, params=None):
        sql = str(clause)
        self.sql.append(sql)
        if sql == "SELECT current_user":
            return _Result(scalar=self.role)
        if "platform_audit_record" in sql:
            self.audits.append(dict(params or {}))
            return _Result()
        if "platform_channel_requests_v" in sql:
            return _Result(rows=[ROW])
        raise AssertionError(f"unexpected SQL: {sql}")


def _client(engine: StubEngine, authed: bool = True) -> TestClient:
    app = create_app()
    app.dependency_overrides[feature_on] = lambda: None
    app.dependency_overrides[get_platform_engine] = lambda: engine
    if authed:
        app.dependency_overrides[require_platform] = lambda: ACTOR
    return TestClient(app)


def test_platform_owner_lists_requests_and_the_read_is_audited():
    engine = StubEngine()
    res = _client(engine).get("/platform/channel-requests")
    assert res.status_code == 200
    [row] = res.json()
    assert row["tenant_name"] == "Acme Eats"
    assert row["channel_key"] == "made_up_app"
    assert row["contact_email"] == "a@example.test"
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/channel-requests"}]
    # Only the view is read, never the table.
    assert not any("FROM channel_requests" in s for s in engine.sql)


def test_refuses_to_read_as_any_role_but_the_platform_role():
    engine = StubEngine(role="resolvedesk_app")
    assert _client(engine).get("/platform/channel-requests").status_code == 503
    assert engine.audits == []


def test_needs_a_platform_token():
    assert _client(StubEngine(), authed=False).get("/platform/channel-requests").status_code == 401


def test_list_is_capped_per_tenant_and_has_no_note():
    engine = StubEngine()
    body = _client(engine).get("/platform/channel-requests").json()
    assert "note" not in body[0]
    [sql] = [s for s in engine.sql if "platform_channel_requests_v" in s]
    assert "PARTITION BY tenant_slug ORDER BY requested_at DESC" in sql
    assert f"n <= {CHANNEL_REQUESTS_PER_TENANT}" in sql
    assert "note" not in sql
    assert 0 < CHANNEL_REQUESTS_PER_TENANT <= 500
