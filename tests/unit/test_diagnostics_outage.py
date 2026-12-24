"""S19.1e: case handling is identical whatever state the diagnostics collector is in.

Each workflow runs once with diagnostics disabled (the baseline) and again under a
saturated, throwing, blocked or unavailable collector. The response, business writes,
approval and referral outcome, provider-call count and verification result must match the
baseline exactly. No database: rows, sessions and providers are in-memory fakes.
"""

import threading
import uuid
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.api import routes_approvals
from app.config import Settings
from app.connectors.base import RefundOutcome
from app.core import diagnostics
from app.engine import agent_runner, lifecycle
from app.engine.executor import ExecutionRefused
from app.engine.verifier import VerifyResult, compare
from app.llm.providers import LLMClient, RunBudget, Target
from evals.document_qa import adapter, fixtures

TIMEOUT = 10  # seconds; a blocked collector must never hold the caller this long
TID, PID, CID, RID = (uuid.uuid4() for _ in range(4))


# ---------------------------------------------------------------- collector states


def _returned(call):
    try:
        return ("returned", call())
    except Exception as exc:  # the same exception must surface in every state
        return ("raised", type(exc), str(exc))


def _boom(*args, **kwargs):
    raise RuntimeError("collector down")


class _Broken:
    def __getattribute__(self, name):
        raise RuntimeError("collector unavailable")


class _BrokenCollector(diagnostics.Collector):
    @property
    def closed(self):
        raise RuntimeError("collector unavailable")

    @closed.setter
    def closed(self, value):
        pass


@contextmanager
def _installed(obj):
    token = diagnostics._current.set(obj)
    try:
        yield
    finally:
        diagnostics._current.reset(token)


def _blocked(call):
    """Another thread holds the collector lock for the whole call. The caller must finish."""
    out = {}
    held, done = threading.Event(), threading.Event()

    def holder(collector):
        with collector._lock:
            held.set()
            done.wait(TIMEOUT)

    def worker():
        with diagnostics.capture() as collector:
            blocker = threading.Thread(target=holder, args=(collector,), daemon=True)
            blocker.start()
            held.wait(TIMEOUT)
            out["result"] = _returned(call)
            out["still_held"] = collector._lock.locked()
            done.set()
        blocker.join(TIMEOUT)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    assert done.wait(TIMEOUT), "the caller waited for a blocked collector"
    thread.join(TIMEOUT)
    assert out["still_held"], "the lock was released before the caller finished"
    return out["result"]


def run_in(mode, call, monkeypatch):
    if mode == "blocked":
        return _blocked(call)
    with monkeypatch.context() as m:
        if mode == "disabled":
            scope = nullcontext()
        elif mode == "full":
            scope = diagnostics.capture(0)
        elif mode == "throwing":
            m.setattr(diagnostics.Collector, "_append", _boom)
            m.setattr(diagnostics.Collector, "continuation", _boom)
            scope = diagnostics.capture()
        elif mode == "unavailable":
            scope = _installed(_Broken())
        elif mode == "broken":
            scope = _installed(_BrokenCollector())
        with scope:
            return _returned(call)


MODES = ("full", "throwing", "blocked", "unavailable", "broken")


def assert_same_as_disabled(workflow, monkeypatch):
    baseline = run_in("disabled", workflow, monkeypatch)
    for mode in MODES:
        assert run_in(mode, workflow, monkeypatch) == baseline, mode
    return baseline


# ---------------------------------------------------------------- direct questions

QA_KEYS = (
    "12-direct",  # policy answer
    "10-unsupported",  # referral
    "02-timeout",  # needs-human status
    "02-verified",  # verified payment status
    "03-unrelated",
    "04-absent",  # denial
    "04-scope",  # wrong outlet or brand
    "05-owner",  # wrong owner
)
QA = [s for s in fixtures.scenarios() if s.example.key in QA_KEYS and s.language == "en"]


@pytest.mark.parametrize("s", QA, ids=lambda s: s.id)
def test_direct_question_is_unchanged_by_collector_state(s, monkeypatch):
    # Observation holds the answer, writes (actions), referral rows and review flag.
    _, observation = assert_same_as_disabled(lambda: adapter.observe(s), monkeypatch)
    assert observation.disposition == s.example.disposition


def test_both_tenant_shapes_and_denials_are_covered():
    assert {s.shape for s in QA} == {"outlets", "brands"}
    assert {"04-scope", "05-owner", "04-absent"} <= {s.example.key for s in QA}


# ---------------------------------------------------------------- provider calls


class _RateLimit(Exception):
    status_code = 429


class _Down(Exception):
    pass


class _Chat:
    def __init__(self, *script):
        self.script = list(script)
        self.calls = 0

    def invoke(self, msgs):
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return AIMessage(
            content=step,
            usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10},
        )


class _Verdict(BaseModel):
    category: str


def _settings():
    return Settings(
        _env_file=None,
        app_env="test",
        llm_retry_attempts=1,
        llm_retry_base_seconds=0.0,
        llm_retry_max_seconds=0.0,
        llm_max_calls_per_run=8,
        llm_max_provider_requests_per_run=8,
    )


def _model(script, backup=None, structured=False):
    def workflow():
        primary, fallback = _Chat(*script), _Chat(*backup) if backup else None
        llm = LLMClient(
            Target("primary", "p-model", primary),
            Target("backup", "b-model", fallback) if fallback else None,
            budget=RunBudget(max_calls=8, max_provider_requests=8),
            settings=_settings(),
            sleep=lambda _: None,
        )
        msgs = [("human", "My order arrived late.")]
        outcome = _returned(
            (lambda: llm.invoke_structured(msgs, _Verdict))
            if structured
            else (lambda: llm.invoke(msgs).content)
        )
        usage = [
            {k: v for k, v in row.items() if k != "latency_ms"} for row in llm.budget.take_usage()
        ]
        calls = (primary.calls, fallback.calls if fallback else 0)
        return outcome, llm.budget.snapshot(), usage, calls

    return workflow


MODEL_PATHS = {
    "first try": _model(["hi"]),
    "rate limit then retry": _model([_RateLimit(), "ok"]),
    "fallback": _model([_Down()], ["from backup"]),
    "total failure": _model([_Down()], [_Down()]),
    "all rate limited": _model([_RateLimit(), _RateLimit()]),
    "structured repair": _model(["not json", '{"category": "late"}'], structured=True),
}


@pytest.mark.parametrize("name", MODEL_PATHS)
def test_provider_calls_are_unchanged_by_collector_state(name, monkeypatch):
    _, (outcome, budget, usage, calls) = assert_same_as_disabled(MODEL_PATHS[name], monkeypatch)
    assert budget["provider_requests"] == sum(calls)


# ---------------------------------------------------------------- approval and payment


class _Store:
    """In-memory rows behind a fake tenant_session; records every business effect."""

    def reset(self, action="refund", status="succeeded", case_status="resolved"):
        self.proposal = SimpleNamespace(action=action, case_id=CID)
        self.status = status
        self.case = SimpleNamespace(status=case_status)
        self.emitted = []
        self.sends = []
        self.verifies = []


STORE = _Store()


class _Session:
    def get(self, model, key):
        if model.__name__ == "Case":
            return STORE.case if key == CID else None
        return STORE.proposal if key == PID else None

    def scalar(self, statement):
        name = statement.column_descriptions[0]["name"]
        if name == "status":
            return STORE.status
        if name == "Case":
            return STORE.case
        return next((1 for e in STORE.emitted if e[0] == "case.verified"), None)


def _refund_verdict(execution_status, found):
    status, detail = compare(execution_status, "pay_A", 21000, found)
    return VerifyResult(status, execution_status, detail)


VERDICTS = {
    "paid": _refund_verdict("succeeded", RefundOutcome("succeeded", "pay_A", None, 21000)),
    "short": _refund_verdict("succeeded", RefundOutcome("succeeded", "pay_A", None, 20999)),
    "timeout": VerifyResult("pending", "unknown", "execution not finished"),
}


@pytest.fixture
def engine(monkeypatch):
    STORE.reset()

    def emit(session, tenant_id, event, entity_id, payload):
        STORE.emitted.append((event, entity_id, dict(payload)))

    def send(engine, ctx, proposal_id, now=None):
        STORE.sends.append(proposal_id)
        if STORE.refuse:
            raise ExecutionRefused(STORE.refuse)
        return SimpleNamespace(status=STORE.status)

    def verify_refund(engine, ctx, proposal_id):
        STORE.verifies.append(proposal_id)
        return VERDICTS[STORE.verdict]

    monkeypatch.setattr(lifecycle, "tenant_session", lambda *a: nullcontext(_Session()))
    monkeypatch.setattr(lifecycle.events, "emit", emit)
    monkeypatch.setattr(lifecycle.audit, "record", lambda *a, **k: STORE.emitted.append(k))
    monkeypatch.setattr(lifecycle, "verify_refund", verify_refund)
    for action in ("refund", "free_item_voucher"):
        monkeypatch.setitem(lifecycle.EXECUTORS, action, (send, send))
    STORE.refuse = None
    STORE.verdict = "paid"
    return STORE


def _effects(call, **state):
    def workflow():
        STORE.reset(**{k: v for k, v in state.items() if k not in ("refuse", "verdict")})
        STORE.refuse = state.get("refuse")
        STORE.verdict = state.get("verdict", "paid")
        outcome = _returned(call)
        return outcome, STORE.emitted, len(STORE.sends), len(STORE.verifies), STORE.case.status

    return workflow


PAYMENT_PATHS = {
    "refund verified": dict(),
    "refund one paise short": dict(verdict="short"),
    "refund send timed out": dict(status="unknown", verdict="timeout"),
    "approval rejected": dict(refuse="rejected"),
    "approval not committed": dict(refuse="no_approval"),
    "policy changed": dict(refuse="case_policy_changed", case_status="executing"),
    "voucher issued": dict(action="free_item_voucher"),
    "voucher failed": dict(action="free_item_voucher", status="failed"),
    "voucher timed out": dict(action="free_item_voucher", status="unknown"),
    "no executor": dict(action="callback"),
}


@pytest.mark.parametrize("name", PAYMENT_PATHS)
def test_execute_and_verify_is_unchanged_by_collector_state(name, engine, monkeypatch):
    workflow = _effects(lambda: lifecycle.execute_and_verify(None, TID, PID), **PAYMENT_PATHS[name])
    assert_same_as_disabled(workflow, monkeypatch)


@pytest.mark.parametrize("name", ["refund verified", "approval rejected", "voucher timed out"])
def test_resumed_reconcile_is_unchanged_by_collector_state(name, engine, monkeypatch):
    def resumed():
        with diagnostics.workflow(TID, RID, resume=True):
            return lifecycle.reconcile_and_verify(None, TID, PID)

    assert_same_as_disabled(_effects(resumed, **PAYMENT_PATHS[name]), monkeypatch)


def test_a_failing_provider_raises_the_same_error_in_every_state(engine, monkeypatch):
    def down(*a, **k):
        STORE.sends.append(PID)
        raise ConnectionError("provider down")

    monkeypatch.setitem(lifecycle.EXECUTORS, "refund", (down, down))
    _, (outcome, *_rest) = assert_same_as_disabled(
        _effects(lambda: lifecycle.execute_and_verify(None, TID, PID)), monkeypatch
    )
    assert outcome == ("raised", ConnectionError, "provider down")


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize("returned", ["executed", "escalated", None])
def test_route_fallback_runs_once_in_every_state(approved, returned, monkeypatch):
    calls = []

    def run(engine, tid, pid, action):
        calls.append(pid)
        if returned is None:
            raise RuntimeError("down")
        return returned

    monkeypatch.setattr(routes_approvals, "resume_after_decision", lambda *a: {"outcome": "x"})
    monkeypatch.setattr(routes_approvals, "executable", lambda action: True)
    monkeypatch.setattr(routes_approvals, "run_approved", run)
    ctx = SimpleNamespace(tenant_id=TID)

    def workflow():
        calls.clear()
        out = routes_approvals._after_decision(None, ctx, CID, PID, "refund", approved)
        return out, list(calls)

    assert_same_as_disabled(workflow, monkeypatch)


@pytest.mark.parametrize("outcome", ["resolved", "escalated", "processing", "pending"])
def test_agent_fallback_is_unchanged_by_collector_state(outcome, monkeypatch):
    calls = []
    monkeypatch.setattr(agent_runner, "resume_after_decision", lambda *a: {"outcome": "skipped"})

    def run(*a):
        calls.append(a)
        return outcome

    monkeypatch.setattr(lifecycle, "execute_and_verify", run)

    def workflow():
        calls.clear()
        return agent_runner.after_decision(None, TID, CID, PID, True), len(calls)

    assert_same_as_disabled(workflow, monkeypatch)


# ---------------------------------------------------------------- diagnostics-only fixes


def _seen(collector, stage):
    return [(e.result, e.reason) for e in collector.events if e.stage == stage]


VOUCHER = {
    "succeeded": ("resolved", ("ok", "none")),
    "failed": ("escalated", ("rejected", "escalated")),
    "unknown": ("processing", ("unknown", "timeout")),
    "processing": ("processing", ("pending", "processing")),
    "submitted": ("processing", ("pending", "processing")),
    None: ("processing", ("unknown", "missing")),
}


@pytest.mark.parametrize("status", list(VOUCHER))
def test_voucher_verification_never_claims_provider_verification(status, engine):
    outcome, observed = VOUCHER[status]
    STORE.reset(action="free_item_voucher", status=status)
    plain = lifecycle.verify_executed(None, TID, PID)
    plain_effects = list(STORE.emitted)
    STORE.reset(action="free_item_voucher", status=status)
    with diagnostics.capture() as c:
        traced = lifecycle.verify_executed(None, TID, PID)
    assert plain == traced == outcome
    assert STORE.emitted == plain_effects  # case.verified emitted exactly as before
    assert _seen(c, "verification") == [observed]
    assert all(r != "verified_success" for _, r in _seen(c, "verification"))


def test_refund_verification_still_reports_a_verified_success(engine):
    with diagnostics.capture() as c:
        assert lifecycle.verify_executed(None, TID, PID) == "resolved"
    assert _seen(c, "verification") == [("ok", "verified_success")]


def test_missing_proposal_is_still_absent_on_verify(engine):
    STORE.proposal = None
    with diagnostics.capture() as c:
        assert lifecycle.verify_executed(None, TID, PID) == "escalated"
    assert _seen(c, "verification") == [("rejected", "absent")]


@pytest.mark.parametrize("missing", ["proposal", "executor"])
def test_reconcile_with_nothing_to_run_waits_processing(missing, engine):
    if missing == "proposal":
        STORE.proposal = None
    else:
        STORE.proposal.action = "callback"
    assert lifecycle.reconcile_and_verify(None, TID, PID) == "processing"
    with diagnostics.capture() as c:
        assert lifecycle.reconcile_and_verify(None, TID, PID) == "processing"
    assert _seen(c, "reconcile") == [("wait", "processing")]
    assert STORE.sends == [] and STORE.emitted == []


def test_refused_reconcile_is_still_blocked(engine):
    STORE.refuse = "case_policy_changed"
    with diagnostics.capture() as c:
        assert lifecycle.reconcile_and_verify(None, TID, PID) == "processing"
    assert _seen(c, "reconcile") == [("rejected", "blocked")]
    assert STORE.emitted == []  # a reconcile refusal never escalates


@pytest.mark.parametrize("mode", ["full", "throwing"])
def test_the_faulty_collector_was_really_active(mode, engine, monkeypatch):
    # Guards the comparison above: the hooks ran and every observation was dropped.
    with monkeypatch.context() as m:
        if mode == "throwing":
            m.setattr(diagnostics.Collector, "_append", _boom)
        with diagnostics.capture(0 if mode == "full" else 256) as c:
            assert diagnostics.enabled()
            assert lifecycle.execute_and_verify(None, TID, PID) == "resolved"
    assert c.dropped == 2 and c.events == ()  # execution + verification
