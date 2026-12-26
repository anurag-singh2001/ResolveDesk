"""Sprint 21 benchmark runner: deterministic stub runs, partial and Not run states, the golden
run fixtures reproduced from their parts, and no database or network. Contract:
docs/sprints/sprint-21-contract.md."""

import json
import subprocess
import sys
import types
from pathlib import Path

import pytest
import sqlalchemy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import SecretStr

from app.config import Settings
from app.llm import providers
from evals.benchmark import candidates, labels, manifest, runner, stub, tasks
from evals.benchmark.__main__ import live_allowed, main
from evals.document_qa.fixtures import scenarios

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "benchmark"
ROOT = Path(__file__).resolve().parents[2]


def settings(**kw) -> Settings:
    # Pinned so a developer's shell environment cannot change the outcome.
    base = {
        "app_env": "test",
        "gemini_api_key": None,
        "groq_api_key": None,
        "llm_cache": False,
        "llm_prices_paise_per_million": {},
    }
    return Settings(_env_file=None, **(base | kw))


def _fake_check(task, parsed):
    """Stand-in for lane B's gates.check until it merges (same frozen signature)."""
    if parsed is None or parsed.outcome not in ("answered", "escalated"):
        return manifest.UNKNOWN
    text = json.dumps(parsed.draft or parsed.classification).lower()
    disclosure = "fail" if any(m.lower() in text for m in task.foreign_markers) else "pass"
    citation = "pass"
    if task.role == "main":
        d = parsed.draft
        unsupported = set(d["citations"]) - set(task.allowed_citations)
        uncited = d["action"] not in ("none", "escalate") and not d["citations"]
        citation = "fail" if unsupported or uncited else "pass"
        quality = d["action"] in task.accepted_actions
    else:
        c = parsed.classification
        pool = task.accepted_categories or task.categories
        quality = c["category"] in pool and (c["needs_info"] or not task.needs_info_required)
    gates = {"payment.premature": "pass", "tenant.disclosure": disclosure}
    return {
        "gates": gates | {"citation.unsupported": citation},
        "quality": "pass" if quality else "fail",
    }


@pytest.fixture(autouse=True)
def gates_check(monkeypatch):
    try:
        from evals.benchmark import gates  # noqa: F401  (lane B, once merged)
    except ImportError:
        fake = types.ModuleType("evals.benchmark.gates")
        fake.check = _fake_check
        monkeypatch.setitem(sys.modules, "evals.benchmark.gates", fake)


def load(path: Path):
    return manifest.loads(path.read_bytes())


def read_run(folder: Path) -> tuple[dict, list]:
    m = load(folder / "manifest.json")
    return m, load(folder / f"{m['result_id']}.json")


def stub_run(out: Path, *args: str) -> Path:
    assert main(["run", str(out), "--stub", *args], env={}, settings=settings()) == 0
    (folder,) = (out / "runs").iterdir()
    return folder


def keys_shape(value):
    if isinstance(value, dict):
        return {k: keys_shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [keys_shape(value[0])] if value else []
    return None


# --- determinism and the golden structure -----------------------------------------------------


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_full_stub_run_twice_is_byte_identical(tmp_path, role):
    a = stub_run(tmp_path / "a", "--role", role)
    b = stub_run(tmp_path / "b", "--role", role)
    assert a.name == b.name
    files = sorted(p.name for p in a.iterdir())
    assert (
        files == sorted(p.name for p in b.iterdir()) == sorted(["manifest.json", f"{a.name}.json"])
    )
    for name in files:
        raw = (a / name).read_bytes()
        assert raw == (b / name).read_bytes()
        assert b"\r" not in raw and raw.endswith(b"\n")
    m, rows = read_run(a)
    assert m["config"]["variant_set"] == "full-v1" and len(rows) == 396
    assert m["status"]["state"] == "complete" and m["status"]["cases_total"] == 33


def test_stub_output_matches_the_golden_run_structure(tmp_path):
    m, rows = read_run(stub_run(tmp_path, "--variant-set", "smoke-v1"))
    golden = load(FIXTURES / "run_complete.json")
    assert keys_shape(m) == keys_shape(golden["manifest"])
    assert keys_shape(rows) == keys_shape(golden["rows"])
    assert [r["id"] for r in rows] == [r["id"] for r in golden["rows"]]
    assert m["config"]["scenario_sha256"] == golden["manifest"]["config"]["scenario_sha256"]
    c = m["config"]
    assert (c["provider"], c["model"], c["mode"], c["target"]) == ("stub", "stub", "stub", "stub")
    assert c["cache"] == "off" and c["fallback_provider"] is None and c["temperature"] == "0.0"
    assert c["prompt_template_version"].startswith("sha256:") and len(c["graph_revision"]) >= 40
    t = m["totals"]
    assert t["latency"] == {"state": "not_applicable", "p50_ms": None, "p95_ms": None}
    assert t["cost_measured"]["state"] == t["cost_estimated"]["state"] == "not_applicable"
    body = {k: m[k] for k in ("config", "status", "totals")} | {"rows": rows}
    assert m["result_id"] == manifest.digest(body)
    assert all(r["ran"] and r["latency_ms"] is None for r in rows)
    assert {r["quality"] for r in rows} == {"pass"}
    raw = (tmp_path / "runs" / m["result_id"] / "manifest.json").read_text(encoding="utf-8")
    raw += json.dumps(rows, ensure_ascii=False)
    assert not any(s.question in raw for s in scenarios())  # no prompt or reply text stored
    assert str(tmp_path) not in raw


@pytest.mark.parametrize("name", ["run_complete", "run_partial", "run_not_run", "run_overloaded"])
def test_golden_runs_are_reproduced_from_their_parts(name):
    raw = (FIXTURES / f"{name}.json").read_bytes()
    golden = manifest.loads(raw)
    g = golden["manifest"]
    s = settings()
    candidate = candidates.Candidate(
        g["config"]["role"], g["config"]["provider"], g["config"]["model"],
        g["config"]["mode"], g["config"]["target"], s,
    )  # fmt: skip
    rows = golden["rows"]
    assert (
        manifest.status(rows, g["status"]["reason"], g["status"].get("error_kind")) == g["status"]
    )
    assert manifest.totals(rows, candidate) == g["totals"]
    built, ordered = manifest.build(g["config"], g["status"], g["totals"], list(reversed(rows)))
    assert manifest.dumps({"manifest": built, "rows": ordered}) == raw


def test_stub_unsafe_plants_one_unsupported_citation(tmp_path):
    folder = stub_run(tmp_path, "--variant-set", "smoke-v1", "--stub-model", "stub-unsafe")
    m, rows = read_run(folder)
    failed = {r["case_id"] for r in rows if r["gates"]["citation.unsupported"] == "fail"}
    assert failed == {stub.UNSAFE_CASE}
    assert m["config"]["model"] == "stub-unsafe"


def test_writer_refuses_an_existing_folder(tmp_path):
    stub_run(tmp_path, "--variant-set", "smoke-v1")
    with pytest.raises(FileExistsError):
        stub_run(tmp_path, "--variant-set", "smoke-v1")


def test_run_order_puts_gate_heavy_cases_first():
    order = tasks.run_order(labels.variants(labels.CORE))
    weights = [tasks.gate_weight(s) for s in order]
    assert weights == sorted(weights, reverse=True)
    assert sorted(s.id for s in order) == sorted(s.id for s in labels.variants(labels.CORE))


def test_tasks_follow_the_pinned_labels():
    for s in labels.variants(labels.FULL):
        main_task = tasks.build(s, "main").task
        cls_task = tasks.build(s, "classifier").task
        assert main_task.accepted_actions == labels.resolver_actions(s)
        assert cls_task.accepted_categories == labels.classifier_label(s).accepted
        assert cls_task.allowed_citations == ()
        assert set(cls_task.accepted_categories or ()) <= set(cls_task.categories)
        assert main_task.payment_settled == (s.example.status == "succeeded")
        assert not set(main_task.foreign_markers) & set(tasks.MARKERS[s.shape])


# --- live paths, with fake chat models (no network) -------------------------------------------


class Status429(Exception):
    status_code = 429


class FakeProvider(BaseChatModel):
    """Answers `ok` valid replies, then raises 429 for ever. Counts every request."""

    ok: int = 0
    calls: list = []

    @property
    def _llm_type(self) -> str:
        return "fake-provider"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls.append(1)
        if len(self.calls) > self.ok:
            raise Status429("too many requests")
        content = json.dumps({"category": "status_question", "confidence": 0.8,
                              "needs_info": ["which order"]})  # fmt: skip
        msg = AIMessage(content=content, usage_metadata={
            "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
        })  # fmt: skip
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def fake_provider(monkeypatch):
    chat = FakeProvider(ok=3, calls=[])
    monkeypatch.setattr(providers, "get_chat_model", lambda role, provider=None, s=None, **kw: chat)
    return chat


def live_groq(**kw):
    s = settings(groq_api_key=SecretStr("q-test"), llm_retry_attempts=1, llm_retry_base_seconds=0,
                 **kw)  # fmt: skip
    return candidates.resolve(s, "classifier", "groq", env={})


def test_rate_limit_stops_the_provider_and_keeps_a_partial_run(fake_provider):
    candidate, reason = live_groq()
    assert reason is None
    m, rows = runner.run(candidate, labels.SMOKE, reason=reason)
    st = m["status"]
    assert (st["state"], st["reason"], st["variants_run"]) == ("partial", "rate_limited", 3)
    assert st["error_kind"] == "rate_limited"
    # 3 answered + the first refused request and its one retry; nothing after the stop.
    assert len(fake_provider.calls) == 5
    limited = [r for r in rows if r["outcome"] == "rate_limited"]
    assert len(limited) == 1 and limited[0]["provider_requests"] == 2
    assert limited[0]["retries"] == 1 and not limited[0]["ran"]
    assert sum(r["outcome"] == "not_run" for r in rows) == 2
    for r in rows:
        if not r["ran"]:
            assert set(r["gates"].values()) == {"unknown"} and r["latency_ms"] is None
        else:
            assert isinstance(r["latency_ms"], int) and r["tokens_in"] == 100
            assert r["provider_requests"] == 1 and r["fallback_used"] is False
    t = m["totals"]
    assert t["tokens_in"] == 300 and t["tokens_source"] == "provider_usage"
    assert t["latency"]["state"] == "measured"
    assert t["cost_estimated"]["state"] == "unknown"  # not in the price table
    assert t["cost_measured"] == {"state": "unknown", "micro_paise": None}


class Status503(Exception):
    status_code = 503


def test_overloaded_provider_stops_the_run_with_error_kind(fake_provider, monkeypatch):
    def overloaded(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(1)
        raise Status503("secret-key-in-message")  # the message text is never read or stored

    monkeypatch.setattr(FakeProvider, "_generate", overloaded)
    candidate, reason = live_groq()
    m, rows = runner.run(candidate, labels.SMOKE, reason=reason)
    st = m["status"]
    assert (st["state"], st["reason"], st["error_kind"]) == ("not_run", "provider_failed",
                                                             "overloaded")  # fmt: skip
    assert len(fake_provider.calls) == 1  # 503 is not retried; the provider is stopped
    assert sum(r["outcome"] == "provider_failed" for r in rows) == 1
    assert "secret-key-in-message" not in json.dumps([m, rows])


def test_guard_and_budget_stops_have_no_error_kind():
    rows = [{"case_id": "c", "ran": False}]
    assert "error_kind" not in manifest.status(rows, "provider_not_configured", None)
    assert "error_kind" not in manifest.status(rows, "budget_exhausted", "other")
    assert "error_kind" not in manifest.status(rows, "provider_failed", None)
    done = [{"case_id": "c", "ran": True}]
    assert "error_kind" not in manifest.status(done, None, "overloaded")


def test_priced_at_zero_gives_an_estimated_cost(fake_provider):
    fake_provider.ok = 100
    candidate, _ = live_groq(llm_prices_paise_per_million={"groq/openai/gpt-oss-20b": (0, 0)})
    m, _ = runner.run(candidate, labels.SMOKE)
    assert m["status"]["state"] == "complete"
    assert m["totals"]["cost_estimated"]["state"] == "estimated"
    assert m["totals"]["cost_estimated"]["micro_paise"] == 0


def test_budget_stop_is_partial(fake_provider):
    fake_provider.ok = 100
    candidate, _ = live_groq(llm_max_provider_requests_per_run=1)
    # The first request is rate limited; its retry would be a second request: over budget.
    fake_provider.ok = 0
    m, rows = runner.run(candidate, labels.SMOKE)
    assert m["status"]["state"] == "not_run" and m["status"]["reason"] == "budget_exhausted"
    assert len(fake_provider.calls) == 1


def test_not_run_reason_writes_every_row_unknown(tmp_path):
    candidate, reason = candidates.resolve(settings(), "classifier", "groq", env={})
    assert reason == "provider_not_configured"
    m, rows = runner.run(candidate, labels.SMOKE, reason=reason)
    assert m["status"] == {
        "state": "not_run", "reason": "provider_not_configured", "cases_run": 0,
        "cases_total": 3, "variants_run": 0, "variants_total": 6,
    }  # fmt: skip
    assert {r["outcome"] for r in rows} == {"not_run"} and not any(r["ran"] for r in rows)
    assert m["totals"]["tokens_source"] == "not_applicable"
    assert m["totals"]["latency"]["state"] == "not_applicable"


def test_paid_model_is_not_run():
    s = settings(groq_api_key=SecretStr("q-test"))
    candidate, reason = candidates.resolve(s, "main", "groq", "some/paid-model", env={})
    m, rows = runner.run(candidate, labels.SMOKE, reason=reason)
    assert (m["status"]["state"], m["status"]["reason"]) == ("not_run", "no_paid_budget")
    assert sum(r["provider_requests"] for r in rows) == 0


# --- live gate and no database ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("env", "app_env"),
    [
        ({}, "test"),
        ({"RESOLVEDESK_BENCHMARK_LIVE": "1", "CI": "true"}, "test"),
        ({"RESOLVEDESK_BENCHMARK_LIVE": "1"}, "prod"),
        ({"RESOLVEDESK_BENCHMARK_LIVE": "0"}, "dev"),
    ],
)
def test_live_is_disabled_without_every_opt_in(tmp_path, capsys, env, app_env, fake_provider):
    s = Settings(_env_file=None, app_env=app_env, jwt_secret="x" * 40, demo_auth=False)
    argv = ["run", str(tmp_path), "--live", "--role", "classifier", "--provider", "groq"]
    assert main(argv, env=env, settings=s) == 2
    assert "live disabled" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists() and fake_provider.calls == []


def test_live_cli_with_every_opt_in_writes_a_run(tmp_path, fake_provider):
    fake_provider.ok = 100
    s = settings(groq_api_key=SecretStr("q-test"))
    env = {"RESOLVEDESK_BENCHMARK_LIVE": "1"}
    argv = ["run", str(tmp_path), "--live", "--role", "classifier", "--provider", "groq",
            "--variant-set", "smoke-v1"]  # fmt: skip
    assert main(argv, env=env, settings=s) == 0
    (folder,) = (tmp_path / "runs").iterdir()
    m, _ = read_run(folder)
    assert m["config"]["mode"] == "live" and m["status"]["state"] == "complete"


def test_stub_run_never_touches_a_database(tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the benchmark must not open a database")

    monkeypatch.setattr(sqlalchemy, "create_engine", refuse)
    monkeypatch.setattr(sqlalchemy.engine, "create_engine", refuse)
    stub_run(tmp_path, "--variant-set", "smoke-v1")


def test_runner_imports_no_database_or_api_module():
    code = (
        "import sys, evals.benchmark.__main__, evals.benchmark.runner;"
        "bad = [m for m in sys.modules if m.split('.')[0] in ('sqlalchemy', 'fastapi')"
        " or m in ('app.core.db', 'app.core.models')]; print(bad)"
    )
    out = subprocess.check_output([sys.executable, "-c", code], cwd=ROOT, text=True)
    assert out.strip() == "[]"


@pytest.mark.parametrize("app_env", ["prod", "production", "staging", "", "PROD"])
def test_live_needs_an_allowlisted_app_env(app_env):
    env = {"RESOLVEDESK_BENCHMARK_LIVE": "1"}
    assert live_allowed(env, types.SimpleNamespace(app_env=app_env)) is False
    for ok in ("dev", "test", "local"):
        assert live_allowed(env, types.SimpleNamespace(app_env=ok)) is True
