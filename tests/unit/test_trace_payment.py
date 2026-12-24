"""S19.1c: how approval, execution, payment and verification are observed (no database).

Only a matching verified success may be observed as verified_success. Every hook is
observation only: the value a step returns is the same with tracing on or off."""

import uuid

import pytest

from app.api import routes_approvals
from app.connectors.base import RefundOutcome
from app.core.diagnostics import Event, capture
from app.engine import agent_runner, graph, lifecycle
from app.engine.executor import PAYMENT_OBSERVED
from app.engine.verifier import VerifyResult, compare

AMOUNT = 21000
REF = "pay_ref_A"


def _verdict(execution_status, found, never_sent=False):
    """What the verifier would conclude, built with its own pure comparison."""
    status, detail = compare(execution_status, REF, AMOUNT, found, never_sent=never_sent)
    return VerifyResult(status, execution_status, detail)


CASES = {
    "provider rejected the refund": _verdict(
        "failed", RefundOutcome("failed", REF, "declined", AMOUNT)
    ),
    "provider failed what we recorded as paid": _verdict(
        "succeeded", RefundOutcome("failed", REF, "declined", AMOUNT)
    ),
    "missing readback after success": _verdict("succeeded", None),
    "missing readback after failure": _verdict("failed", None),
    "readback without an amount": _verdict(
        "succeeded", RefundOutcome("succeeded", REF, None, None)
    ),
    "send timed out": VerifyResult("pending", "unknown", "execution not finished"),
    "provider unavailable on readback": _verdict(
        "succeeded", RefundOutcome("unavailable", None, None, None)
    ),
    "wrong reference": _verdict("succeeded", RefundOutcome("succeeded", "pay_ref_B", None, AMOUNT)),
    "one paise short": _verdict("succeeded", RefundOutcome("succeeded", REF, None, AMOUNT - 1)),
    "nothing executed": VerifyResult("pending", None, "not executed"),
    "still processing": VerifyResult("pending", "processing", "execution not finished"),
    "matching success": _verdict("succeeded", RefundOutcome("succeeded", REF, None, AMOUNT)),
}


@pytest.mark.parametrize("name", CASES)
def test_only_a_matching_verified_success_is_observed_as_success(name):
    result, reason = lifecycle._observed(CASES[name])
    if name == "matching success":
        assert (result, reason) == ("ok", "verified_success")
    else:
        assert reason != "verified_success"


def test_one_paise_short_is_a_mismatch():
    assert lifecycle._observed(CASES["one paise short"]) == ("rejected", "mismatch")
    assert lifecycle._observed(CASES["wrong reference"]) == ("rejected", "mismatch")


def test_timeouts_and_outages_stay_unknown():
    assert lifecycle._observed(CASES["send timed out"]) == ("unknown", "timeout")
    assert lifecycle._observed(CASES["missing readback after failure"]) == ("unknown", "timeout")
    assert lifecycle._observed(CASES["provider unavailable on readback"]) == (
        "unknown",
        "unavailable",
    )


def test_a_confirmed_failure_is_verified_but_not_paid():
    assert lifecycle._observed(CASES["provider rejected the refund"]) == ("ok", "verified_failure")


def _valid(pair, stage="verification"):
    ids = (uuid.uuid4().hex, uuid.uuid4().hex, None)
    Event(*ids, 1, stage, *pair, None)  # raises on any word outside the vocabulary


@pytest.mark.parametrize(
    "stage,pairs",
    [
        ("verification", [lifecycle._observed(v) for v in CASES.values()]),
        ("execution", list(lifecycle.EXECUTION_OBSERVED.values())),
        (
            "fallback",
            list(lifecycle.OUTCOME_OBSERVED.values()) + [lifecycle.observed_outcome(None)],
        ),
        ("payment", list(PAYMENT_OBSERVED.values())),
    ],
)
def test_every_observation_uses_the_agreed_vocabulary(stage, pairs):
    for pair in pairs:
        _valid(pair, stage)


def test_execution_codes_map_as_agreed():
    assert lifecycle.EXECUTION_OBSERVED["executed"] == ("ok", "none")
    assert lifecycle.EXECUTION_OBSERVED["declined"] == ("rejected", "human")
    assert lifecycle.EXECUTION_OBSERVED["pending"] == ("wait", "approval")
    assert lifecycle.EXECUTION_OBSERVED["escalated"] == ("rejected", "blocked")
    assert PAYMENT_OBSERVED["succeeded"] == ("ok", "none")
    assert PAYMENT_OBSERVED["unknown"][1] == "timeout"  # never assumed paid


def _events(collector, stage):
    return [(e.result, e.reason) for e in collector.events if e.stage == stage]


TID, PID, CID = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


@pytest.mark.parametrize("code", list(lifecycle.EXECUTION_OBSERVED))
def test_execution_span_returns_the_same_code_traced_or_not(monkeypatch, code):
    monkeypatch.setattr(lifecycle, "_execute_approved", lambda *a: code)
    plain = lifecycle.execute_approved(None, TID, PID)
    with capture() as c:
        traced = lifecycle.execute_approved(None, TID, PID)
    assert plain == traced == code
    assert _events(c, "execution") == [lifecycle.EXECUTION_OBSERVED[code]]


@pytest.mark.parametrize("name", ["matching success", "one paise short", "send timed out"])
def test_verification_span_is_its_own_event(monkeypatch, name):
    outcome = {"matching success": "resolved", "one paise short": "escalated"}.get(
        name, "processing"
    )
    monkeypatch.setattr(lifecycle, "_verify_executed", lambda *a: (outcome, CASES[name]))
    plain = lifecycle.verify_executed(None, TID, PID)
    with capture() as c:
        traced = lifecycle.verify_executed(None, TID, PID)
    assert plain == traced == outcome
    assert _events(c, "verification") == [lifecycle._observed(CASES[name])]


@pytest.mark.parametrize(
    "returned,seen",
    [
        (("resolved", None), ("ok", "none")),
        (("processing", None), ("pending", "processing")),
        (("processing", lifecycle.RECONCILE_REFUSED), ("rejected", "blocked")),
        (("processing", lifecycle.RECONCILE_MISSING), ("wait", "processing")),
    ],
)
def test_reconcile_span_reports_the_outcome(monkeypatch, returned, seen):
    monkeypatch.setattr(lifecycle, "_reconcile_and_verify", lambda *a: returned)
    with capture() as c:
        assert lifecycle.reconcile_and_verify(None, TID, PID) == returned[0]
    assert _events(c, "reconcile") == [seen]


@pytest.mark.parametrize("outcome", ["resolved", "escalated", "processing", "pending"])
def test_the_fallback_finishes_with_the_actual_outcome(monkeypatch, outcome):
    monkeypatch.setattr(agent_runner, "resume_after_decision", lambda *a: {"outcome": "skipped"})
    monkeypatch.setattr(lifecycle, "execute_and_verify", lambda *a: outcome)
    with capture() as c:
        out = agent_runner.after_decision(None, TID, CID, PID, True)
    assert out == {"outcome": outcome}
    assert _events(c, "fallback") == [lifecycle.observed_outcome(outcome)]


def test_the_route_fallback_is_observed_once_and_runs_once(monkeypatch):
    calls = []
    monkeypatch.setattr(
        routes_approvals, "resume_after_decision", lambda *a: {"outcome": "skipped"}
    )
    monkeypatch.setattr(routes_approvals, "executable", lambda action: True)

    def run(engine, tid, pid, action):
        calls.append(pid)
        return "escalated"

    monkeypatch.setattr(routes_approvals, "run_approved", run)

    class Ctx:
        tenant_id = TID

    with capture() as c:
        routes_approvals._after_decision(None, Ctx, CID, PID, "refund", True)
    assert calls == [PID]
    assert _events(c, "fallback") == [("rejected", "escalated")]


def test_a_failed_route_fallback_is_a_gap_not_a_success(monkeypatch):
    def boom(*a):
        raise RuntimeError("down")

    monkeypatch.setattr(routes_approvals, "run_approved", boom)

    class Ctx:
        tenant_id = TID

    assert routes_approvals.run_execution(None, Ctx, PID, "refund") is None
    assert lifecycle.observed_outcome(None) == ("unknown", "gap")


def test_a_busy_claim_is_observed_as_a_skipped_workflow(monkeypatch):
    monkeypatch.setattr(graph, "_claim", lambda *a: None)
    deps = graph.Deps(None, None, None, None)
    with capture() as c:
        out = graph.run_case(deps, TID, CID, "msg", None)
    assert out["outcome"] == "skipped"
    assert _events(c, "workflow") == [("skipped", "busy")]


def test_nothing_is_collected_without_capture(monkeypatch):
    monkeypatch.setattr(lifecycle, "_execute_approved", lambda *a: "executed")
    with capture() as c:
        pass
    assert lifecycle.execute_approved(None, TID, PID) == "executed"
    assert c.events == ()


def test_unavailable_send_is_recorded_as_skipped_not_unknown():
    """The provider applied nothing, so the trace must not suggest an unknown payment."""
    from app.engine import executor

    assert executor.PAYMENT_OBSERVED["unavailable"] == ("skipped", "unavailable")
    assert executor.PAYMENT_OBSERVED["unknown"] == ("unknown", "timeout")
    assert executor.PAYMENT_OBSERVED["succeeded"] == ("ok", "none")
