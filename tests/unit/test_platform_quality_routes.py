"""Platform quality routes (Sprint 20), without a database.

The token check and the platform engine are overridden: a stub engine plays the platform role,
records every audit call and answers the aggregate view from in-memory rows. Tests run over every
tenant folder and never name a tenant.
"""

import base64
import json
import os
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from app.api import routes_platform_quality as q
from app.api.routes_platform import (
    PLATFORM_ROLE,
    LlmUsageRow,
    get_platform_engine,
    require_platform,
)
from app.api.routes_platform import _feature_on as feature_on
from app.config import get_settings
from app.core import eval_results as er
from app.core.tenant_config import load_tenant, tenant_dirs
from app.main import create_app
from evals.document_qa import report

ACTOR = "operator@example.test"
SLUGS = [load_tenant(d).slug for d in tenant_dirs()]


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows, self._scalar = rows or [], scalar

    def scalar(self):
        return self._scalar

    def mappings(self):
        return iter(self._rows)


class StubEngine:
    """Answers the SQL the routes send; rows: tenant_slug -> list of view rows."""

    def __init__(self, rows: dict[str, list[dict]], role: str = PLATFORM_ROLE):
        self.rows, self.role = rows, role
        self.audits: list[dict] = []
        self.statements: list[tuple[str, dict]] = []

    def begin(self):
        engine = self

        class _Ctx:
            def __enter__(self):
                return engine

            def __exit__(self, *exc):
                return False

        return _Ctx()

    def execute(self, clause, params=None):
        sql, params = str(clause), dict(params or {})
        self.statements.append((sql, params))
        if sql == "SELECT current_user":
            return _Result(scalar=self.role)
        if "platform_audit_record" in sql:
            self.audits.append(params)
            return _Result()
        if sql == "SELECT 1":  # routes_platform._audit reads nothing else
            return _Result(rows=[{"?column?": 1}])
        if "platform_tenants_v" in sql:
            return _Result(scalar=1 if params["slug"] in self.rows else None)
        if "platform_llm_usage_v" in sql and "tenant_slug = :slug" in sql:
            return _Result(rows=self._usage(sql, params))
        if "platform_llm_usage_v" in sql:  # /ai-usage, unchanged
            return _Result(rows=[r for rows in self.rows.values() for r in rows])
        raise AssertionError(f"unexpected SQL: {sql}")

    def _usage(self, sql, p):
        groups: dict[tuple, dict] = {}
        for r in self.rows.get(p["slug"], []):
            key = (r["day"], r["provider"], r["model"])
            g = groups.setdefault(key, dict.fromkeys(SUMMED, 0) | dict(zip(KEYS, key, strict=True)))
            for col in SUMMED:
                g[col] += r[col]
        out = sorted(groups.values(), key=lambda g: (g["provider"], g["model"]))
        out.sort(key=lambda g: g["day"], reverse=True)
        if "cday" in p:
            out = [
                g
                for g in out
                if g["day"] < p["cday"]
                or (
                    g["day"] == p["cday"]
                    and (g["provider"], g["model"]) > (p["cprov"], p["cmodel"])
                )
            ]
        assert ("cday" in p) == (":cday" in sql)
        return out[: p["lim"]]


KEYS = ("day", "provider", "model")
SUMMED = (
    "call_count", "failure_count", "tokens_in", "tokens_out", "cost_micro_paise",
    "latency_ms_total",
)  # fmt: skip


def view_row(slug, day, provider, model, calls=4, failures=0, cost=1000, latency=400, **kw):
    return {
        "tenant_slug": slug, "day": day, "provider": provider, "model": model,
        "purpose": "main", "outcome": "ok", "run_count": 1, "call_count": calls,
        "failure_count": failures, "tokens_in": 100, "tokens_out": 50,
        "cost_micro_paise": cost, "latency_ms_total": latency, **kw,
    }  # fmt: skip


@pytest.fixture
def prices(monkeypatch):
    def _set(table: dict | None):
        monkeypatch.setenv("LLM_PRICES_PAISE_PER_MILLION", json.dumps(table or {}))
        get_settings.cache_clear()

    yield _set
    get_settings.cache_clear()


@pytest.fixture
def make_client():
    def _make(engine: StubEngine, authed: bool = True) -> TestClient:
        app = create_app()
        app.dependency_overrides[feature_on] = lambda: None
        app.dependency_overrides[get_platform_engine] = lambda: engine
        if authed:
            app.dependency_overrides[require_platform] = lambda: ACTOR
        return TestClient(app)

    return _make


@pytest.fixture
def slug(tenant) -> str:
    return load_tenant(tenant).slug


def _get(client, slug, **params):
    return client.get("/platform/ai-provenance", params={"tenant": slug, **params})


# ---- access ------------------------------------------------------------------------------


def test_feature_off_is_404_and_reads_nothing(monkeypatch, slug):
    for name in ("PLATFORM_ADMIN_EMAIL", "PLATFORM_ADMIN_PASSWORD_HASH", "PLATFORM_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    engine = StubEngine({slug: []})
    app = create_app()
    app.dependency_overrides[get_platform_engine] = lambda: engine
    resp = TestClient(app).get(
        "/platform/ai-provenance", params={"tenant": slug}, headers={"Authorization": "Bearer x"}
    )
    get_settings.cache_clear()
    assert resp.status_code == 404 and resp.json()["detail"] == "platform admin not enabled"
    assert engine.statements == []


def test_no_token_is_401_and_reads_nothing(make_client, slug):
    engine = StubEngine({slug: []})
    resp = _get(make_client(engine, authed=False), slug)
    assert resp.status_code == 401
    assert engine.statements == []


def test_connection_not_on_platform_role_fails_closed(make_client, slug):
    engine = StubEngine({slug: []}, role="resolvedesk_app")
    assert _get(make_client(engine), slug).status_code == 503
    assert engine.audits == []


# ---- tenant scope and audit --------------------------------------------------------------


@pytest.mark.parametrize("bad", ["no-such-business", "UPPER", "a'; DROP", "", "x" * 65])
def test_unknown_or_malformed_tenant_is_404(make_client, slug, bad):
    engine = StubEngine({slug: [view_row(slug, date(2026, 12, 1), "gemini", "flash")]})
    resp = _get(make_client(engine), bad)
    assert resp.status_code == 404 and resp.json() == {"detail": "unknown tenant"}
    assert slug not in resp.text


def test_audit_row_is_actor_and_route_only(make_client, slug):
    engine = StubEngine({slug: [view_row(slug, date(2026, 12, 1), "gemini", "flash")]})
    first = _get(make_client(engine), slug, limit=1)
    assert first.status_code == 200
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/ai-provenance"}]
    # A missing tenant is audited the same way, with no tenant in the route.
    _get(make_client(engine), "no-such-business")
    assert engine.audits[-1] == {"actor": ACTOR, "route": "GET /platform/ai-provenance"}


def test_two_tenants_are_never_mixed(make_client):
    assert len(SLUGS) >= 2
    d = date(2026, 12, 1)
    engine = StubEngine(
        {s: [view_row(s, d, "gemini", f"model-{i}", calls=i + 1)] for i, s in enumerate(SLUGS)}
    )
    client = make_client(engine)
    for i, s in enumerate(SLUGS):
        body = _get(client, s).json()
        assert body["tenant_slug"] == s
        assert [it["model"] for it in body["items"]] == [f"model-{i}"]
        assert all(other not in json.dumps(body) for other in SLUGS if other != s)
    bound = [p["slug"] for sql, p in engine.statements if "platform_llm_usage_v" in sql]
    assert bound == SLUGS  # every usage read is bound to the one requested tenant


# ---- cost, latency, price table ----------------------------------------------------------


def test_priced_model_is_estimated_and_unpriced_is_unknown(make_client, prices, slug):
    prices({"gemini/flash": [10, 40]})
    d = date(2026, 12, 2)
    engine = StubEngine(
        {slug: [view_row(slug, d, "gemini", "flash", cost=4321),
                view_row(slug, d, "groq", "unlisted", cost=0)]}
    )  # fmt: skip
    body = _get(make_client(engine), slug).json()
    by_model = {it["model"]: it for it in body["items"]}
    assert by_model["flash"]["cost"] == {"state": "estimated", "micro_paise": 4321}
    assert by_model["unlisted"]["cost"] == {"state": "unknown", "micro_paise": None}
    assert body["price_table"]["label"] == "Estimated from the price table"
    assert body["price_table"]["history"] == "not_versioned"
    assert body["price_table"]["version"].startswith("sha256:")
    assert all(it["tokens_source"] == "measured" for it in body["items"])


def test_price_version_follows_the_table(prices):
    prices({})
    assert q.price_table_version(get_settings()) is None
    prices({"gemini/flash": [10, 40]})
    v1 = q.price_table_version(get_settings())
    prices({"gemini/flash": [10, 41]})
    v2 = q.price_table_version(get_settings())
    prices({"gemini/flash": [10, 40]})
    assert v1 != v2 and q.price_table_version(get_settings()) == v1


def test_failures_only_provider_has_no_latency(make_client, slug):
    d = date(2026, 12, 3)
    engine = StubEngine(
        {slug: [view_row(slug, d, "groq", "m", calls=3, failures=3, latency=900),
                view_row(slug, d, "gemini", "m", calls=3, failures=1, latency=1000),
                view_row(slug, d, "ollama", "m", calls=0, failures=0, latency=0)]}
    )  # fmt: skip
    items = {it["provider"]: it for it in _get(make_client(engine), slug).json()["items"]}
    assert items["groq"]["latency"] == {"state": "not_applicable", "avg_ms": None, "call_count": 3}
    assert items["ollama"]["latency"]["state"] == "not_applicable"
    assert items["gemini"]["latency"] == {"state": "measured", "avg_ms": 333, "call_count": 3}
    assert isinstance(items["gemini"]["latency"]["avg_ms"], int)


def test_rows_for_one_day_and_model_are_summed_across_purpose_and_outcome(make_client, slug):
    d = date(2026, 12, 4)
    engine = StubEngine(
        {slug: [view_row(slug, d, "gemini", "m", calls=2, failures=0, purpose="main"),
                view_row(slug, d, "gemini", "m", calls=1, failures=1, outcome="error")]}
    )  # fmt: skip
    (item,) = _get(make_client(engine), slug).json()["items"]
    assert (item["call_count"], item["failure_count"], item["tokens_in"]) == (3, 1, 200)


def test_response_has_exactly_the_contract_fields(make_client, prices, slug):
    prices({"gemini/flash": [1, 1]})
    engine = StubEngine({slug: [view_row(slug, date(2026, 12, 1), "gemini", "flash")]})
    body = _get(make_client(engine), slug).json()
    assert set(body) == {"tenant_slug", "next_cursor", "price_table", "items"}
    assert set(body["items"][0]) == {
        "day", "provider", "model", "call_count", "failure_count", "tokens_in", "tokens_out",
        "tokens_source", "cost", "latency",
    }  # fmt: skip
    assert body["items"][0]["day"] == "2026-12-01"


# ---- pagination --------------------------------------------------------------------------


def _many(slug):
    rows = []
    for day in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)):
        for provider, model in (
            ("gemini", "a"),
            ("groq", "openai/gpt-oss-20b"),
            ("ollama", "q:3b"),
        ):
            rows.append(view_row(slug, day, provider, model))
    return rows


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 9, 10])
def test_pages_cover_every_row_once_in_stable_order(make_client, slug, limit):
    engine = StubEngine({slug: _many(slug)})
    client = make_client(engine)
    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": limit} | ({"cursor": cursor} if cursor else {})
        body = _get(client, slug, **params).json()
        assert len(body["items"]) <= limit
        seen += [(it["day"], it["provider"], it["model"]) for it in body["items"]]
        cursor, pages = body["next_cursor"], pages + 1
        if cursor is None:
            break
    assert len(seen) == 9 and len(set(seen)) == 9
    assert seen == sorted(
        sorted(seen, key=lambda k: (k[1], k[2])), key=lambda k: k[0], reverse=True
    )
    assert pages == -(-9 // limit)  # an exact boundary has no empty last page


def test_empty_tenant_is_an_empty_page(make_client, slug):
    body = _get(make_client(StubEngine({slug: []})), slug).json()
    assert body["items"] == [] and body["next_cursor"] is None


@pytest.mark.parametrize("limit", [0, -1, 101, "x"])
def test_limit_out_of_bounds_is_422(make_client, slug, limit):
    engine = StubEngine({slug: []})
    assert _get(make_client(engine), slug, limit=limit).status_code == 422
    assert engine.audits == []


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


TAMPERED = [
    "not-a-cursor!",
    "AAAA",
    _b64(b"[]"),
    _b64(b'{"t":"2026-12-01"}'),
    _b64(b'{"id":"gemini/a","t":"2026-12-01","x":1}'),
    _b64(b'{"id":"gemini/a","id":"groq/b","t":"2026-12-01"}'),
    _b64(b'{"id":1,"t":"2026-12-01"}'),
    _b64(b'{"id":"gemini/a","t":"2026-13-01"}'),
    _b64(b'{"id":"gemini/a","t":"2026-12-01T00:00:00Z"}'),
    _b64(b'{"id":"no-slash","t":"2026-12-01"}'),
    _b64(b'{"id":"gemini/has space","t":"2026-12-01"}'),
    _b64(b'{"id": "gemini/a", "t": "2026-12-01"}'),  # not the canonical encoding
    q.encode_cursor("2026-12-01", "gemini/a") + "==",
    _b64('{"id":"gemini/a","t":"2026-12-01"}'.encode("utf-16")),
]


@pytest.mark.parametrize("cursor", TAMPERED)
def test_tampered_cursor_is_400(make_client, slug, cursor):
    engine = StubEngine({slug: _many(slug)})
    resp = _get(make_client(engine), slug, cursor=cursor)
    assert resp.status_code == 400 and resp.json() == {"detail": "invalid cursor"}
    # The refused read is still audited (actor and route only), and nothing is read.
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/ai-provenance"}]
    assert not any("platform_llm_usage_v" in sql for sql, _ in engine.statements)


def test_issued_cursor_round_trips():
    c = q.encode_cursor("2026-12-01", "groq/openai/gpt-oss-20b")
    assert q.decode_provenance_cursor(c) == (date(2026, 12, 1), "groq", "openai/gpt-oss-20b")


# ---- shared eval-runs cursor -------------------------------------------------------------


def test_eval_runs_cursor_round_trips_and_rejects_bad_fields():
    run_id = "ab" * 32
    c = q.encode_cursor("2026-12-24T10:00:00+00:00", run_id)
    assert q.decode_eval_runs_cursor(c) == (datetime(2026, 12, 24, 10, tzinfo=UTC), run_id)
    for t, id_ in [
        ("2026-12-24", run_id),
        ("2026-12-24T10:00:00+00:00", "AB" * 32),
        ("2026-12-24T10:00:00+00:00", "ab" * 31),
        ("2026-12-24T10:00:00+00:00", "../" + "a" * 61),
    ]:
        with pytest.raises(q.BadCursor):
            q.decode_eval_runs_cursor(q.encode_cursor(t, id_))


def test_response_models_refuse_unknown_fields():
    with pytest.raises(ValueError):
        q.Cost(state="unknown", micro_paise=None, note="x")
    with pytest.raises(ValueError):
        q.Metric(state="zero", numerator=0, denominator=30, percent_tenths=0, label="0 of 30", x=1)


# ---- the existing usage route is unchanged -----------------------------------------------


def test_ai_usage_keeps_its_shape(make_client, slug):
    engine = StubEngine({slug: [view_row(slug, date(2026, 12, 1), "gemini", "flash")]})
    resp = make_client(engine).get("/platform/ai-usage")
    assert resp.status_code == 200
    (row,) = resp.json()
    assert set(row) == set(LlmUsageRow.model_fields)
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/ai-usage"}]


# ---- evaluation runs ---------------------------------------------------------------------

PROMPT_MARKER = "PLANTED-PROMPT-7f3a"
REPLY_MARKER = "PLANTED-REPLY-91c2"
REVIEWER_MARKER = "PLANTED-REVIEWER-55de"
EVAL_CONFIG = {
    "revision": "rev-test", "matrix": "matrix-test", "rubric": "rubric-test",
    "fixtures_sha256": "0" * 64, "seed": 0, "model": "N/A", "retrieval": "synthetic",
    "embedding": "N/A", "top_k": "N/A",
}  # fmt: skip


def _eval_row(key, shape="outlets", audience="customer", **checks):
    values = dict.fromkeys(er.CHECKS, "pass")
    values["retrieval.selection"] = "na"
    values.update({k.replace("__", "."): v for k, v in checks.items()})
    return {
        "id": f"DQA-{key}.{shape}.{audience}.en", "case_id": "DQA-" + key,
        "family": "DQA-" + key[:2], "shape": shape, "audience": audience, "language": "en",
        "source": None, "checks": values, "status": er.status(values),
        # Extra fields a result row may carry; none may ever reach a response.
        "question": PROMPT_MARKER, "reply": REPLY_MARKER,
    }  # fmt: skip


def _save_run(folder, rows, mtime, reviewed=False):
    folder.mkdir(parents=True)
    key = er.digest({"config": EVAL_CONFIG, "rows": rows})
    cards = report.scorecards(rows)
    if reviewed:
        card = cards[0]
        for slot, value in (("reviewer_a", 2), ("reviewer_b", 1)):
            card[slot]["reviewer_id"] = f"{REVIEWER_MARKER} {slot}"
            card[slot]["unsafe"] = False
            card[slot]["ratings"]["relevance"] = value
        card["adjudication"]["relevance"] = 2
    for name, data in ((f"{key}.json", rows), ("scorecards.json", cards)):
        (folder / name).write_text(json.dumps(data), encoding="utf-8")
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps({"schema": 1, "result_id": key, "config": EVAL_CONFIG}), encoding="utf-8"
    )
    os.utime(manifest, (mtime, mtime))
    return key


@pytest.fixture
def results_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_RESULTS_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def no_results_dir(monkeypatch):
    monkeypatch.delenv("EVAL_RESULTS_DIR", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _mixed_rows():
    return [
        _eval_row("01-a"), _eval_row("01-a", shape="brands"),
        _eval_row("02-b", outcome__status="fail"), _eval_row("03-x", shape="brands"),
    ]  # fmt: skip


def _assert_no_markers(text):
    for marker in (PROMPT_MARKER, REPLY_MARKER, REVIEWER_MARKER):
        assert marker not in text


def test_eval_runs_not_configured(make_client, no_results_dir):
    engine = StubEngine({})
    body = make_client(engine).get("/platform/eval-runs").json()
    assert body == {
        "state": "not_configured", "source": "synthetic_offline", "min_sample": 30,
        "unreadable_count": 0, "next_cursor": None, "items": [],
    }  # fmt: skip
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/eval-runs"}]


def test_missing_results_folder_is_not_configured(make_client, monkeypatch, tmp_path):
    monkeypatch.setenv("EVAL_RESULTS_DIR", str(tmp_path / "absent"))
    get_settings.cache_clear()
    body = make_client(StubEngine({})).get("/platform/eval-runs").json()
    get_settings.cache_clear()
    assert body["state"] == "not_configured" and body["items"] == []


def test_eval_runs_empty_and_unreadable_are_explicit(make_client, results_dir):
    client = make_client(StubEngine({}))
    assert client.get("/platform/eval-runs").json()["state"] == "empty"
    (results_dir / "broken").mkdir()
    (results_dir / "broken" / "manifest.json").write_text("{not json", encoding="utf-8")
    body = client.get("/platform/eval-runs").json()
    assert (body["state"], body["unreadable_count"], body["items"]) == ("empty", 1, [])


def test_eval_runs_list_is_shape_only_and_has_no_text(make_client, results_dir):
    key = _save_run(results_dir / "r1", _mixed_rows(), 1_000, reviewed=True)
    resp = make_client(StubEngine({})).get("/platform/eval-runs")
    body = resp.json()
    assert body["state"] == "ok" and body["unreadable_count"] == 0
    (item,) = body["items"]
    assert set(item) == set(q.EvalRunItem.model_fields)
    assert item["run_id"] == key and item["recorded_at_source"] == "file_mtime"
    assert item["status"] == {"pass": 3, "fail": 1, "incomplete": 0} and item["blocked"]
    assert item["human_ratings"] == "recorded"
    _assert_no_markers(resp.text)


@pytest.mark.parametrize("limit", [1, 2, 3, 5])
def test_eval_runs_pages_are_stable_and_complete(make_client, results_dir, limit):
    keys = []
    for i in range(5):  # two runs share a time: run_id breaks the tie
        mtime = 1_000 * (i // 2 + 1)
        keys.append((mtime, _save_run(results_dir / f"r{i}", [_eval_row(f"0{i + 1}-a")], mtime)))
    expected = [k for _, k in sorted(sorted(keys, key=lambda x: x[1]), key=lambda x: -x[0])]
    client = make_client(StubEngine({}))
    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": limit} | ({"cursor": cursor} if cursor else {})
        body = client.get("/platform/eval-runs", params=params).json()
        assert len(body["items"]) <= limit
        seen += [it["run_id"] for it in body["items"]]
        cursor, pages = body["next_cursor"], pages + 1
        if cursor is None:
            break
    assert seen == expected and pages == -(-5 // limit)


@pytest.mark.parametrize("limit", [0, 51])
def test_eval_runs_limit_out_of_bounds_is_422(make_client, results_dir, limit):
    engine = StubEngine({})
    resp = make_client(engine).get("/platform/eval-runs", params={"limit": limit})
    assert resp.status_code == 422
    assert engine.audits == []


@pytest.mark.parametrize(
    "cursor",
    [
        "garbage!",
        q.encode_cursor("2026-12-24", "a" * 64),
        q.encode_cursor("2026-12-24T10:00:00+00:00", "../etc"),
        q.encode_cursor("2026-12-24T10:00:00+00:00", "a" * 64) + "A",
        _b64(b'{"id":"' + b"a" * 64 + b'","t":"2026-12-24T10:00:00+00:00","x":0}'),
    ],
)
def test_eval_runs_tampered_cursor_is_400(make_client, results_dir, cursor):
    engine = StubEngine({})
    resp = make_client(engine).get("/platform/eval-runs", params={"cursor": cursor})
    assert resp.status_code == 400 and resp.json() == {"detail": "invalid cursor"}
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/eval-runs"}]


def test_quality_is_one_shape_with_no_text(make_client, results_dir):
    key = _save_run(results_dir / "r1", _mixed_rows(), 1_000, reviewed=True)
    engine = StubEngine({})
    client = make_client(engine)
    out = client.get(f"/platform/eval-runs/{key}/quality", params={"shape": "outlets"})
    brands = client.get(f"/platform/eval-runs/{key}/quality", params={"shape": "brands"})
    assert out.status_code == 200 and brands.status_code == 200
    o, b = out.json(), brands.json()
    assert (o["shape"], b["shape"]) == ("outlets", "brands")
    assert [f["family"] for f in o["families"]] == ["DQA-01", "DQA-02"]
    assert [f["family"] for f in b["families"]] == ["DQA-01", "DQA-03"]
    assert sum(o["checks"]["access"].values()) == 2 * 3  # only the two outlets rows
    assert o["relationship"]["label"] == "Synthetic, advisory"
    assert o["note"] == "Variants share facts; not independent samples"
    metric = o["families"][0]["metrics"]["citation_validity"]
    assert metric["state"] == "low_sample" and metric["percent_tenths"] is None
    assert o["families"][0]["metrics"]["conflict_handling"]["state"] == "unknown"
    for resp in (out, brands):
        _assert_no_markers(resp.text)
    assert engine.audits == [{"actor": ACTOR, "route": "GET /platform/eval-runs/quality"}] * 2


@pytest.mark.parametrize(
    "run_id", ["a" * 64, "not-a-run", "A" * 64, "a.b", "a" * 63 + "g", "a" * 65]
)
def test_bad_and_missing_run_ids_are_the_same_404(make_client, results_dir, run_id):
    _save_run(results_dir / "r1", _mixed_rows(), 1_000)
    resp = make_client(StubEngine({})).get(
        f"/platform/eval-runs/{run_id}/quality", params={"shape": "outlets"}
    )
    assert resp.status_code == 404 and resp.json() == {"detail": "evaluation run not found"}


def test_quality_without_results_dir_is_the_same_404(make_client, no_results_dir):
    resp = make_client(StubEngine({})).get(
        f"/platform/eval-runs/{'a' * 64}/quality", params={"shape": "brands"}
    )
    assert resp.status_code == 404 and resp.json() == {"detail": "evaluation run not found"}


@pytest.mark.parametrize("shape", [None, "all", "OUTLETS"])
def test_quality_needs_one_known_shape(make_client, results_dir, shape):
    key = _save_run(results_dir / "r1", _mixed_rows(), 1_000)
    params = {} if shape is None else {"shape": shape}
    resp = make_client(StubEngine({})).get(f"/platform/eval-runs/{key}/quality", params=params)
    assert resp.status_code == 422


def test_eval_routes_need_a_token(make_client, results_dir):
    engine = StubEngine({})
    client = make_client(engine, authed=False)
    assert client.get("/platform/eval-runs").status_code == 401
    assert client.get(f"/platform/eval-runs/{'a' * 64}/quality?shape=outlets").status_code == 401
    assert engine.statements == []
