"""Sprint 20 platform quality routes (S20.1e): only platform staff, one tenant per response.

Covers the three new routes (eval runs, run quality, AI provenance): every tenant role of both
business shapes is refused and leaves no platform audit row; missing or junk tokens are 401; the
feature gate hides everything; eval-run pages have defined edges; two tenants' planted markers
never cross and never reach the logs. Tests never name a tenant: tenant users come from every
folder under tenants/, provenance tenants are freshly generated.

Feature-gate and token tests use an engine that fails on any touch, so they run without a
database; the rest use the real platform role (same fixtures as the S9.1 and S20.1d tests).
"""

import json
import logging
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.deps import get_db_engine
from app.api.routes_platform import get_platform_engine
from app.config import DEV_JWT_SECRET, get_settings
from app.core.tenant_config import load_tenant
from app.main import create_app
from tests.helpers import login
from tests.isolation.test_platform_admin import (  # noqa: F401  (fixtures)
    _clean_settings,
    _forged,
    _platform_headers,
    _slugs,
    papi,
    platform_engine,
    platform_env,
)
from tests.isolation.test_platform_provenance_scope import marked  # noqa: F401  (fixture)
from tests.unit.test_platform_quality_routes import (  # noqa: F401  (results_dir is a fixture)
    PROMPT_MARKER,
    REPLY_MARKER,
    REVIEWER_MARKER,
    _eval_row,
    _save_run,
    results_dir,
)

pytestmark = pytest.mark.isolation

RUN_ID = "a" * 64
ROUTES = (
    ("/platform/eval-runs", {}),
    (f"/platform/eval-runs/{RUN_ID}/quality", {"shape": "outlets"}),
    (f"/platform/eval-runs/{RUN_ID}/quality", {"shape": "brands"}),
    ("/platform/ai-provenance", {"tenant": "any-business"}),
)
FILE_MARKERS = (PROMPT_MARKER, REPLY_MARKER, REVIEWER_MARKER)
TENANT_ROLES = {"hq_owner", "franchisee_owner", "location_manager", "customer"}


class _UntouchableEngine:
    """Stands in for the platform engine where a request must be refused before any read."""

    def __init__(self):
        self.touched: list[str] = []

    def __getattr__(self, name):
        self.touched.append(name)
        raise AssertionError(f"platform engine touched: {name}")


def _client_without_db(engine: _UntouchableEngine) -> TestClient:
    application = create_app()
    application.dependency_overrides[get_platform_engine] = lambda: engine
    application.dependency_overrides[get_db_engine] = lambda: engine
    return TestClient(application)


def _audit_count(owner_engine) -> int:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM platform_audit_events")).scalar()


def _enable_app_loggers() -> None:
    """alembic's fileConfig (run by the app_engine fixture) disables existing loggers."""
    for name, lg in logging.root.manager.loggerDict.items():
        if name.startswith("app") and isinstance(lg, logging.Logger):
            lg.disabled = False


# ---- feature gate and tokens (no database) -----------------------------------------------


@pytest.mark.parametrize(("path", "params"), ROUTES)
@pytest.mark.parametrize("auth", [None, "Bearer x"])
def test_feature_gate_off_hides_every_route(monkeypatch, path, params, auth):
    for name in ("PLATFORM_ADMIN_EMAIL", "PLATFORM_ADMIN_PASSWORD_HASH", "PLATFORM_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    engine = _UntouchableEngine()
    headers = {"Authorization": auth} if auth else {}
    resp = _client_without_db(engine).get(path, params=params, headers=headers)
    assert resp.status_code == 404
    assert engine.touched == []


@pytest.mark.parametrize(("path", "params"), ROUTES)
@pytest.mark.parametrize("token", ["none", "junk", "empty-bearer", "tenant-secret", "dev-secret"])
def test_missing_or_garbage_token_is_401(platform_env, path, params, token):  # noqa: F811
    engine = _UntouchableEngine()
    headers = {
        "none": {},
        "junk": {"Authorization": "Bearer junk"},
        "empty-bearer": {"Authorization": "Bearer "},
        "tenant-secret": _forged(get_settings().jwt_secret),
        "dev-secret": _forged(DEV_JWT_SECRET),
    }[token]
    resp = _client_without_db(engine).get(path, params=params, headers=headers)
    assert resp.status_code == 401
    assert "items" not in resp.text
    assert engine.touched == []


# ---- tenant users of both shapes are refused, unaudited ----------------------------------


def test_every_tenant_role_is_403_with_no_platform_audit(papi, seeded, tenant, owner_engine):  # noqa: F811
    cfg = seeded[tenant.name]
    roles = {u.role for u in cfg.users}
    assert roles <= TENANT_ROLES and {"hq_owner", "customer"} <= roles
    before = _audit_count(owner_engine)
    for user in cfg.users:
        headers = login(papi, cfg.slug, user.email)
        for path, params in ROUTES:
            if "tenant" in params:  # ask for the user's own business: still refused
                params = {"tenant": cfg.slug}
            resp = papi.get(path, params=params, headers=headers)
            assert resp.status_code == 403, (user.role, path)
            assert "items" not in resp.text and "families" not in resp.text, (user.role, path)
    assert _audit_count(owner_engine) == before


# ---- eval-run pagination edges (tmp results dir) -----------------------------------------


def _runs(results_dir, count):  # noqa: F811
    """count runs with distinct times; returns run IDs newest first."""
    keys = [
        _save_run(results_dir / f"r{i}", [_eval_row(f"{i + 10:02d}-a")], 1_000_000 + 60 * i)
        for i in range(count)
    ]
    return keys[::-1]


def _page(client, headers, **params):
    resp = client.get("/platform/eval-runs", params=params, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_empty_results_dir_is_an_empty_state(papi, results_dir):  # noqa: F811
    body = _page(papi, _platform_headers(papi))
    assert (body["state"], body["items"], body["next_cursor"]) == ("empty", [], None)
    assert body["unreadable_count"] == 0


def test_exactly_one_page_has_no_cursor(papi, results_dir):  # noqa: F811
    keys = _runs(results_dir, 3)
    body = _page(papi, _platform_headers(papi), limit=3)
    assert body["state"] == "ok" and body["next_cursor"] is None
    assert [it["run_id"] for it in body["items"]] == keys


def test_exact_page_boundary_ends_without_an_empty_page(papi, results_dir):  # noqa: F811
    keys = _runs(results_dir, 4)
    headers = _platform_headers(papi)
    first = _page(papi, headers, limit=2)
    assert first["next_cursor"] is not None
    second = _page(papi, headers, limit=2, cursor=first["next_cursor"])
    assert second["next_cursor"] is None
    assert [it["run_id"] for it in first["items"] + second["items"]] == keys


def test_tampered_cursor_is_400_and_limit_51_is_422(papi, results_dir):  # noqa: F811
    _runs(results_dir, 3)
    headers = _platform_headers(papi)
    cursor = _page(papi, headers, limit=1)["next_cursor"]
    for bad in (cursor + "A", cursor[:-1], "garbage!", cursor.swapcase()):
        resp = papi.get("/platform/eval-runs", params={"cursor": bad}, headers=headers)
        assert resp.status_code == 400 and resp.json() == {"detail": "invalid cursor"}, bad
    assert papi.get("/platform/eval-runs", params={"limit": 51}, headers=headers).status_code == 422


# ---- provenance: two tenants, planted markers --------------------------------------------


def _provenance(client, headers, slug):
    items, cursor = [], None
    while True:
        params = {"tenant": slug, "limit": 2} | ({"cursor": cursor} if cursor else {})
        resp = client.get("/platform/ai-provenance", params=params, headers=headers)
        assert resp.status_code == 200, resp.text
        items += resp.json()["items"]
        cursor = resp.json()["next_cursor"]
        if cursor is None:
            return json.dumps(items)


def test_markers_stay_under_their_own_tenant_and_out_of_logs(
    papi,  # noqa: F811
    app_engine,
    owner_engine,
    tenants,
    marked,  # noqa: F811
    results_dir,  # noqa: F811
    caplog,
):
    _save_run(results_dir / "r1", [_eval_row("01-a"), _eval_row("01-a", shape="brands")], 1_000)
    _enable_app_loggers()
    headers = _platform_headers(papi)
    a, b = tenants
    slugs = {t.tenant_id: _slugs(app_engine, t) for t in tenants}
    tenant_markers = [m for t in tenants for m in marked[t.tenant_id].values()]
    with caplog.at_level(logging.DEBUG):
        for own, other in ((a, b), (b, a)):
            seen = _provenance(papi, headers, slugs[own.tenant_id])
            assert all(m in seen for m in marked[own.tenant_id].values())
            assert not any(m in seen for m in marked[other.tenant_id].values())
            assert slugs[other.tenant_id] not in seen
        runs = papi.get("/platform/eval-runs", headers=headers)
        run_id = runs.json()["items"][0]["run_id"]
        quality = [
            papi.get(f"/platform/eval-runs/{run_id}/quality", params={"shape": s}, headers=headers)
            for s in ("outlets", "brands")
        ]
    for resp in (runs, *quality):  # eval results are per shape: no tenant data at all
        assert resp.status_code == 200
        assert not any(m in resp.text for m in (*tenant_markers, *slugs.values(), *FILE_MARKERS))
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert not any(m in logged for m in (*tenant_markers, *FILE_MARKERS))
    with owner_engine.connect() as c:
        routes = c.execute(
            text("SELECT route FROM platform_audit_events ORDER BY occurred_at DESC LIMIT 20")
        ).scalars().all()  # fmt: skip
    audited = " ".join(routes)
    assert not any(m in audited for m in (*tenant_markers, *slugs.values(), run_id))


@pytest.mark.parametrize("bad", ["UPPER", "a'; DROP", "", "x" * 65, "../t", "-lead"])
def test_unknown_tenant_404_is_identical_to_malformed(papi, bad):  # noqa: F811
    headers = _platform_headers(papi)
    unknown = papi.get(
        "/platform/ai-provenance",
        params={"tenant": f"no-such-{uuid.uuid4().hex[:8]}"},
        headers=headers,
    )
    malformed = papi.get("/platform/ai-provenance", params={"tenant": bad}, headers=headers)
    assert unknown.status_code == malformed.status_code == 404
    assert unknown.json() == malformed.json() == {"detail": "unknown tenant"}


def test_tenant_folders_cover_both_business_shapes(tenant):
    """Guards the role test above: every folder loads and has staff plus customers."""
    cfg = load_tenant(tenant)
    roles = {u.role for u in cfg.users}
    assert "customer" in roles and roles & {"hq_owner", "franchisee_owner", "location_manager"}
