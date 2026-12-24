"""AI provenance (S20.1d) on the real platform role: one tenant per response, labelled origins.

Same fixtures as the S9.1 platform tests. The two tenants are freshly generated (never a real
slug); each gets usage rows with its own marker model names. Tests never name a tenant.
"""

import json
import uuid

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.core.db import tenant_session
from app.core.models import LlmUsage
from tests.isolation.test_platform_admin import (  # noqa: F401  (fixtures)
    _clean_settings,
    _platform_headers,
    _slugs,
    papi,
    platform_engine,
    platform_env,
)

pytestmark = pytest.mark.isolation

PRICED_PROVIDER = "gemini"


def _usage(tenant_id, provider, model, calls, failures, cost, latency):
    return LlmUsage(
        tenant_id=tenant_id, role="main", provider=provider, model=model, calls=calls,
        input_tokens=10 * calls, output_tokens=5 * calls, estimated_cost_micro_paise=cost,
        failures=failures, latency_ms=latency, outcome="error" if failures >= calls else "ok",
    )  # fmt: skip


@pytest.fixture(scope="module")
def marked(app_engine, tenants):
    """Per tenant: a priced model, an unpriced model and a failures-only provider row."""
    out = {}
    for t in tenants:
        tag = uuid.uuid4().hex[:10]
        models = {"priced": f"priced-{tag}", "unpriced": f"unpriced-{tag}", "failed": f"fail-{tag}"}
        with tenant_session(t.tenant_id, app_engine) as s:
            s.add(_usage(t.tenant_id, PRICED_PROVIDER, models["priced"], 4, 0, 777, 400))
            s.add(_usage(t.tenant_id, PRICED_PROVIDER, models["unpriced"], 2, 0, 0, 100))
            s.add(_usage(t.tenant_id, "groq", models["failed"], 3, 3, 0, 900))
        out[t.tenant_id] = models
    return out


@pytest.fixture
def priced_env(monkeypatch, marked):
    table = {f"{PRICED_PROVIDER}/{m['priced']}": [10, 40] for m in marked.values()}
    monkeypatch.setenv("LLM_PRICES_PAISE_PER_MILLION", json.dumps(table))
    get_settings.cache_clear()


def _all_items(client, headers, slug, limit=2):
    items, cursor = [], None
    while True:
        params = {"tenant": slug, "limit": limit} | ({"cursor": cursor} if cursor else {})
        resp = client.get("/platform/ai-provenance", params=params, headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["tenant_slug"] == slug
        items += body["items"]
        cursor = body["next_cursor"]
        if cursor is None:
            return items, body


def test_priced_unpriced_and_failures_only(papi, app_engine, tenants, marked, priced_env):  # noqa: F811
    headers = _platform_headers(papi)
    for t in tenants:
        models = marked[t.tenant_id]
        items, body = _all_items(papi, headers, _slugs(app_engine, t))
        by_model = {it["model"]: it for it in items}
        assert by_model[models["priced"]]["cost"] == {"state": "estimated", "micro_paise": 777}
        assert by_model[models["unpriced"]]["cost"] == {"state": "unknown", "micro_paise": None}
        failed = by_model[models["failed"]]
        assert failed["latency"] == {"state": "not_applicable", "avg_ms": None, "call_count": 3}
        assert by_model[models["priced"]]["latency"] == {
            "state": "measured", "avg_ms": 100, "call_count": 4,
        }  # fmt: skip
        assert body["price_table"]["version"].startswith("sha256:")
        assert body["price_table"]["history"] == "not_versioned"


def test_two_tenants_are_never_mixed(papi, app_engine, tenants, marked):  # noqa: F811
    headers = _platform_headers(papi)
    a, b = tenants
    for own, other in ((a, b), (b, a)):
        items, _ = _all_items(papi, headers, _slugs(app_engine, own), limit=50)
        text = json.dumps(items)
        assert all(m in text for m in marked[own.tenant_id].values())
        assert not any(m in text for m in marked[other.tenant_id].values())
        assert _slugs(app_engine, other) not in text


def test_unknown_tenant_is_404(papi):  # noqa: F811
    resp = papi.get(
        "/platform/ai-provenance",
        params={"tenant": f"no-such-{uuid.uuid4().hex[:8]}"},
        headers=_platform_headers(papi),
    )
    assert resp.status_code == 404


def test_no_token_is_401(papi, app_engine, tenants):  # noqa: F811
    slug = _slugs(app_engine, tenants[0])
    assert papi.get("/platform/ai-provenance", params={"tenant": slug}).status_code == 401


def test_provenance_audit_row_is_actor_and_route_only(papi, owner_engine, app_engine, tenants):  # noqa: F811
    slug = _slugs(app_engine, tenants[0])
    headers = _platform_headers(papi)
    with owner_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM platform_audit_events")).scalar()
    resp = papi.get("/platform/ai-provenance", params={"tenant": slug}, headers=headers)
    assert resp.status_code == 200
    with owner_engine.connect() as c:
        after = c.execute(text("SELECT count(*) FROM platform_audit_events")).scalar()
        row = c.execute(
            text("SELECT actor, route FROM platform_audit_events ORDER BY occurred_at DESC LIMIT 1")
        ).one()
    assert after == before + 1
    assert tuple(row) == ("platform_admin", "GET /platform/ai-provenance")


def test_existing_ai_usage_route_is_unchanged(papi, app_engine, tenants, marked):  # noqa: F811
    resp = papi.get("/platform/ai-usage", headers=_platform_headers(papi))
    assert resp.status_code == 200
    rows = resp.json()
    assert isinstance(rows, list)
    slugs = {_slugs(app_engine, t) for t in tenants}
    assert slugs <= {r["tenant_slug"] for r in rows}
    assert {
        "tenant_slug", "day", "provider", "model", "purpose", "outcome", "run_count",
        "call_count", "failure_count", "tokens_in", "tokens_out", "cost_micro_paise",
        "latency_ms_total",
    } == set(rows[0])  # fmt: skip
