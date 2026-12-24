"""Sprint 21 benchmark routes, without a database: platform staff only, audited before any file
is read, explicit not_configured and empty states, and one 404 for a bad or missing comparison.
Tenant tokens come from every tenant folder (both business shapes); no tenant is named."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import routes_platform_quality as q
from app.api.routes_platform import get_platform_engine
from app.config import get_settings
from app.core.auth import issue_token
from app.core.tenant_config import load_tenant, tenant_dirs
from app.main import create_app
from tests.isolation.test_platform_admin import platform_env  # noqa: F401  (fixture)
from tests.unit.test_benchmark_results import (
    COMPARISONS,
    RUNS,
    fixture,
    save_comparison,
    save_run,
)
from tests.unit.test_platform_quality_routes import ACTOR, StubEngine, make_client  # noqa: F401

RUNS_PATH = "/platform/benchmark-runs"
ROUTES = (RUNS_PATH, f"/platform/benchmark-comparisons/{'a' * 64}")
AUDIT_RUNS = [{"actor": ACTOR, "route": "GET /platform/benchmark-runs"}]
AUDIT_DETAIL = [{"actor": ACTOR, "route": "GET /platform/benchmark-comparisons"}]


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


# ---- access ------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ROUTES)
def test_no_token_is_401_and_reads_nothing(make_client, stored, path):  # noqa: F811
    engine = StubEngine({})
    assert make_client(engine, authed=False).get(path).status_code == 401
    assert engine.statements == []


@pytest.mark.parametrize("folder", tenant_dirs(), ids=lambda d: d.name)
@pytest.mark.parametrize("path", ROUTES)
def test_tenant_tokens_of_every_business_are_403_and_unaudited(platform_env, stored, folder, path):  # noqa: F811
    load_tenant(folder)  # every tenant folder (both business shapes) is a real tenant
    engine = StubEngine({})
    app = create_app()
    app.dependency_overrides[get_platform_engine] = lambda: engine
    token = issue_token(uuid.uuid4(), uuid.uuid4())
    resp = TestClient(app).get(path, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert "runs" not in resp.text and "cells" not in resp.text
    assert engine.statements == []


@pytest.mark.parametrize("path", ROUTES)
def test_feature_off_is_404(monkeypatch, stored, path):
    for name in ("PLATFORM_ADMIN_EMAIL", "PLATFORM_ADMIN_PASSWORD_HASH", "PLATFORM_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    engine = StubEngine({})
    app = create_app()
    app.dependency_overrides[get_platform_engine] = lambda: engine
    resp = TestClient(app).get(path, headers={"Authorization": "Bearer x"})
    get_settings.cache_clear()
    assert resp.status_code == 404 and engine.statements == []


def test_not_on_platform_role_fails_closed_before_reading(make_client, stored):  # noqa: F811
    engine = StubEngine({}, role="resolvedesk_app")
    assert make_client(engine).get(RUNS_PATH).status_code == 503


# ---- states ------------------------------------------------------------------------------


def test_not_configured(make_client, no_bench_dir):  # noqa: F811
    engine = StubEngine({})
    body = make_client(engine).get(RUNS_PATH).json()
    assert body == {
        "state": "not_configured", "source": "synthetic_offline", "label": "Synthetic, advisory",
        "unreadable_count": 0, "runs": [], "comparisons": [],
    }  # fmt: skip
    assert engine.audits == AUDIT_RUNS


def test_missing_folder_is_not_configured(make_client, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("BENCHMARK_RESULTS_DIR", str(tmp_path / "absent"))
    get_settings.cache_clear()
    body = make_client(StubEngine({})).get(RUNS_PATH).json()
    get_settings.cache_clear()
    assert body["state"] == "not_configured"


def test_empty_and_unreadable_are_explicit(make_client, bench_dir):  # noqa: F811
    client = make_client(StubEngine({}))
    assert client.get(RUNS_PATH).json()["state"] == "empty"
    broken = bench_dir / "runs" / "broken"
    broken.mkdir(parents=True)
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")
    body = client.get(RUNS_PATH).json()
    assert (body["state"], body["unreadable_count"], body["runs"]) == ("empty", 1, [])


def test_runs_and_comparisons_are_listed_with_labels_only(make_client, stored):  # noqa: F811
    engine = StubEngine({})
    resp = make_client(engine).get(RUNS_PATH)
    body = resp.json()
    assert body["state"] == "ok" and body["unreadable_count"] == 0
    assert body["label"] == "Synthetic, advisory"
    states = {r["status"]["state"] for r in body["runs"]}
    assert states == {"complete", "partial", "not_run"}
    for run in body["runs"]:
        assert set(run) == set(q.BenchmarkRunItem.model_fields)
        assert all("safe" not in g["label"].lower() for g in run["gates"])
    outcomes = {c["outcome"] for c in body["comparisons"]}
    assert outcomes == {fixture(n)["outcome"] for n in COMPARISONS}
    for comparison in body["comparisons"]:
        assert "cells" not in comparison
    assert '"rows"' not in resp.text and "question" not in resp.text
    assert engine.audits == AUDIT_RUNS


@pytest.mark.parametrize("name", COMPARISONS)
def test_comparison_detail_matches_the_file(make_client, stored, name):  # noqa: F811
    value = fixture(name)
    engine = StubEngine({})
    body = make_client(engine).get(f"/platform/benchmark-comparisons/{value['comparison_id']}")
    assert body.status_code == 200
    out = body.json()
    for key in set(value) - {"schema", "kind"}:
        assert out[key] == value[key], key
    assert out["label"] == "Synthetic, advisory"
    assert engine.audits == AUDIT_DETAIL


@pytest.mark.parametrize("bad", ["a" * 64, "not-an-id", "A" * 64, "a" * 63 + "g", "a" * 65, "a.b"])
def test_bad_and_missing_ids_are_the_same_404(make_client, stored, bad):  # noqa: F811
    engine = StubEngine({})
    resp = make_client(engine).get(f"/platform/benchmark-comparisons/{bad}")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "benchmark comparison not found"}
    assert engine.audits == AUDIT_DETAIL


def test_tampered_comparison_is_the_same_404(make_client, stored):  # noqa: F811
    value = fixture("comparison_ok")
    path = stored / "comparisons" / f"{value['comparison_id']}.json"
    path.write_bytes(path.read_bytes().replace(b"no_change", b"switch_proposed"))
    resp = make_client(StubEngine({})).get(
        f"/platform/benchmark-comparisons/{value['comparison_id']}"
    )
    assert resp.status_code == 404
    assert resp.json() == {"detail": "benchmark comparison not found"}


def test_detail_without_folder_is_the_same_404(make_client, no_bench_dir):  # noqa: F811
    resp = make_client(StubEngine({})).get(f"/platform/benchmark-comparisons/{'a' * 64}")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "benchmark comparison not found"}


def test_response_models_refuse_unknown_fields():
    with pytest.raises(ValueError):
        q.BenchmarkRunsPage(state="ok", unreadable_count=0, runs=[], comparisons=[], text="x")
