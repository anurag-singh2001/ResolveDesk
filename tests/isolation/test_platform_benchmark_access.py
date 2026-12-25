"""Sprint 21 benchmark routes (S21.1e): only platform staff, explicit states, one 404.

Mirrors the Sprint 20 access tests (test_platform_quality_access.py): every tenant role of both
business shapes is refused and leaves no platform audit row; missing or junk tokens are 401; the
feature gate hides both routes; the runs page says not_configured, empty or ok with the golden
fixtures' counts; a malformed, missing or tampered comparison ID returns the same 404. Tests
never name a tenant: tenant users come from every folder under tenants/.

Feature-gate and token tests use an engine that fails on any touch, so they run without a
database; the rest use the real platform role (same fixtures as the S9.1 and S20.1e tests).
"""

import json

import pytest
from sqlalchemy import text

from app.config import DEV_JWT_SECRET, get_settings
from tests.helpers import login
from tests.isolation.test_platform_admin import (  # noqa: F401  (fixtures)
    _clean_settings,
    _forged,
    _platform_headers,
    papi,
    platform_engine,
    platform_env,
)
from tests.isolation.test_platform_quality_access import (
    TENANT_ROLES,
    _audit_count,
    _client_without_db,
    _UntouchableEngine,
)
from tests.unit.test_benchmark_results import (
    COMPARISONS,
    RUNS,
    fixture,
    reseal_comparison,
    save_comparison,
    save_run,
)

pytestmark = pytest.mark.isolation

RUNS_PATH = "/platform/benchmark-runs"
DETAIL = "/platform/benchmark-comparisons/{}"
ROUTES = (RUNS_PATH, DETAIL.format("a" * 64))
NOT_FOUND = {"detail": "benchmark comparison not found"}
RUNS_ROUTE = "GET /platform/benchmark-runs"
DETAIL_ROUTE = "GET /platform/benchmark-comparisons"
# Case and gate counts of the golden fixtures, worked out by hand from their rows.
EXPECTED_CASES = {
    "run_complete": {"n": 3, "passed": 2, "failed": 1, "unknown": 0},
    "run_partial": {"n": 3, "passed": 1, "failed": 0, "unknown": 2},
    "run_not_run": {"n": 3, "passed": 0, "failed": 0, "unknown": 3},
}
EXPECTED_GATE_N = {"run_complete": 3, "run_partial": 1, "run_not_run": 0}


@pytest.fixture
def bench_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHMARK_RESULTS_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def no_bench_dir(monkeypatch):
    monkeypatch.delenv("BENCHMARK_RESULTS_DIR", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def stored(bench_dir):
    for name in RUNS:
        save_run(bench_dir, name)
    for name in COMPARISONS:
        save_comparison(bench_dir, name)
    return bench_dir


def _audited_routes(owner_engine, limit=5) -> list[str]:
    with owner_engine.connect() as c:
        return c.execute(
            text("SELECT route FROM platform_audit_events ORDER BY occurred_at DESC LIMIT :n"),
            {"n": limit},
        ).scalars().all()  # fmt: skip


# ---- feature gate and tokens (no database) -----------------------------------------------


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("auth", [None, "Bearer x"])
def test_feature_gate_off_hides_both_routes(monkeypatch, stored, path, auth):
    for name in ("PLATFORM_ADMIN_EMAIL", "PLATFORM_ADMIN_PASSWORD_HASH", "PLATFORM_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    engine = _UntouchableEngine()
    headers = {"Authorization": auth} if auth else {}
    resp = _client_without_db(engine).get(path, headers=headers)
    assert resp.status_code == 404
    assert "runs" not in resp.text and "cells" not in resp.text
    assert engine.touched == []


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("token", ["none", "junk", "empty-bearer", "tenant-secret", "dev-secret"])
def test_missing_or_garbage_token_is_401(platform_env, stored, path, token):  # noqa: F811
    engine = _UntouchableEngine()
    headers = {
        "none": {},
        "junk": {"Authorization": "Bearer junk"},
        "empty-bearer": {"Authorization": "Bearer "},
        "tenant-secret": _forged(get_settings().jwt_secret),
        "dev-secret": _forged(DEV_JWT_SECRET),
    }[token]
    resp = _client_without_db(engine).get(path, headers=headers)
    assert resp.status_code == 401
    assert "runs" not in resp.text and "cells" not in resp.text
    assert engine.touched == []


# ---- tenant users of both shapes are refused, unaudited ----------------------------------


def test_every_tenant_role_is_403_with_no_platform_audit(
    papi,  # noqa: F811
    seeded,
    tenant,
    owner_engine,
    stored,
):
    cfg = seeded[tenant.name]
    roles = {u.role for u in cfg.users}
    assert roles <= TENANT_ROLES and {"hq_owner", "customer"} <= roles
    comparison_id = fixture("comparison_ok")["comparison_id"]  # a real, stored ID
    before = _audit_count(owner_engine)
    for user in cfg.users:
        headers = login(papi, cfg.slug, user.email)
        for path in (RUNS_PATH, DETAIL.format(comparison_id)):
            resp = papi.get(path, headers=headers)
            assert resp.status_code == 403, (user.role, path)
            assert "runs" not in resp.text and "cells" not in resp.text, (user.role, path)
            assert comparison_id not in resp.text, (user.role, path)
    assert _audit_count(owner_engine) == before


# ---- states (platform staff, real audit) -------------------------------------------------


def _runs_page(papi):  # noqa: F811
    resp = papi.get(RUNS_PATH, headers=_platform_headers(papi))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["source"], body["label"]) == ("synthetic_offline", "Synthetic, advisory")
    return body


def test_unset_results_dir_is_not_configured(papi, owner_engine, no_bench_dir):  # noqa: F811
    body = _runs_page(papi)
    assert (body["state"], body["runs"], body["comparisons"]) == ("not_configured", [], [])
    assert body["unreadable_count"] == 0
    assert _audited_routes(owner_engine, 1) == [RUNS_ROUTE]


def test_empty_results_dir_is_empty(papi, bench_dir):  # noqa: F811
    body = _runs_page(papi)
    assert (body["state"], body["runs"], body["comparisons"]) == ("empty", [], [])
    assert body["unreadable_count"] == 0


def test_golden_fixtures_are_ok_with_their_counts(papi, owner_engine, stored):  # noqa: F811
    body = _runs_page(papi)
    assert body["state"] == "ok" and body["unreadable_count"] == 0
    by_id = {r["result_id"]: r for r in body["runs"]}
    assert set(by_id) == {fixture(n)["manifest"]["result_id"] for n in RUNS}
    for name in RUNS:
        run = by_id[fixture(name)["manifest"]["result_id"]]
        # The API always sends error_kind; a file without the key reads as null (S22).
        assert run["status"] == {"error_kind": None, **fixture(name)["manifest"]["status"]}, name
        assert run["cases"] == EXPECTED_CASES[name], name
        assert {g["n"] for g in run["gates"]} == {EXPECTED_GATE_N[name]}, name
        assert all(g["failures"] == 0 for g in run["gates"]), name
    comparisons = {c["comparison_id"]: c for c in body["comparisons"]}
    assert set(comparisons) == {fixture(n)["comparison_id"] for n in COMPARISONS}
    assert comparisons[fixture("comparison_ok")["comparison_id"]]["outcome"] == "no_change"
    refused = comparisons[fixture("comparison_refused")["comparison_id"]]
    assert refused["outcome"] == "refused" and refused["comparable"] is False
    assert _audited_routes(owner_engine, 1) == [RUNS_ROUTE]


def test_stored_comparison_is_returned_without_schema_and_kind(papi, owner_engine, stored):  # noqa: F811
    value = fixture("comparison_ok")
    resp = papi.get(DETAIL.format(value["comparison_id"]), headers=_platform_headers(papi))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "schema" not in body and "kind" not in body
    assert body["comparison_id"] == value["comparison_id"]
    assert body["source"] == "synthetic_offline"
    audited = _audited_routes(owner_engine, 1)
    assert audited == [DETAIL_ROUTE] and value["comparison_id"] not in audited[0]


# ---- one 404 for malformed, missing and tampered comparison IDs --------------------------


def _tampered(root) -> str:
    """A stored file whose content no longer matches its ID (wording edited in place)."""
    value = fixture("comparison_ok")
    value["wording"] = value["wording"] + " (edited)"
    path = root / "comparisons" / f"{value['comparison_id']}.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return value["comparison_id"]


def _renamed(root) -> str:
    """A self-consistent comparison saved under another comparison's file name."""
    value = reseal_comparison(fixture("comparison_ok") | {"wording": "No change was shown."})
    wrong = "b" * 64
    (root / "comparisons" / f"{wrong}.json").write_text(json.dumps(value), encoding="utf-8")
    return wrong


@pytest.mark.parametrize(
    "make_id",
    [
        lambda root: "c" * 64,  # well formed, not stored
        lambda root: "A" * 64,  # upper case
        lambda root: "a" * 63,  # too short
        lambda root: "a" * 65,  # too long
        lambda root: "..%5C..%5Csecrets",  # backslashes stay in one path segment
        lambda root: fixture("comparison_ok")["comparison_id"] + ".json",
        lambda root: fixture("run_complete")["manifest"]["result_id"],  # a run, not a comparison
        _tampered,
        _renamed,
    ],
    ids=[
        "missing",
        "upper",
        "short",
        "long",
        "traversal",
        "suffix",
        "run-id",
        "tampered",
        "renamed",
    ],  # fmt: skip
)
def test_bad_comparison_ids_share_one_404(papi, owner_engine, stored, make_id):  # noqa: F811
    headers = _platform_headers(papi)
    bad = make_id(stored)
    resp = papi.get(DETAIL.format(bad), headers=headers)
    assert resp.status_code == 404, resp.text
    assert resp.json() == NOT_FOUND
    audited = _audited_routes(owner_engine, 1)
    assert audited == [DETAIL_ROUTE] and bad not in audited[0]


def test_missing_comparison_with_no_results_dir_is_the_same_404(papi, no_bench_dir):  # noqa: F811
    resp = papi.get(DETAIL.format("c" * 64), headers=_platform_headers(papi))
    assert resp.status_code == 404 and resp.json() == NOT_FOUND
