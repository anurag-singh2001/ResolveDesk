# ruff: noqa: F811 (pytest fixtures imported from test_agent_graph)
"""S19.1c: approval, resume and payment verification are observed across attempts without
changing a decision. The application state (cases, executions, verifications, provider
operations) is read from the database and the mock provider, never from the trace. For every
tenant (scripted LLMs; no tenant is named)."""

import sys
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

import app.engine.graph as graph
from app.api import routes_approvals
from app.core.db import tenant_session
from app.core.diagnostics import capture
from app.core.models import Approval, Case, Execution, User, Verification, WorkflowRun
from app.core.tenancy import load_context
from app.engine import agent_runner
from app.engine.approvals import AlreadyDecided, Forbidden, NotEligible, NotFound, decide
from app.engine.executor import refund_key
from app.engine.switch import alternatives, switch_remedy
from mocks.registry import get_mock, merchant_id_for, reset_mocks
from tests.integration.test_agent_graph import (  # noqa: F401 (fixtures)
    EMBEDDER,
    NOW,
    FakeBudget,
    FakeLLM,
    _classify,
    _refund,
    case,
    policies_loaded,
)

STAFF = ("hq_owner", "franchisee_owner", "location_manager")


@pytest.fixture(autouse=True)
def clean_mocks():
    reset_mocks()
    yield
    reset_mocks()


@pytest.fixture(autouse=True)
def fresh_now(monkeypatch):
    now = datetime.now(UTC)  # approvals expire; NOW is fixed at import time
    monkeypatch.setattr(sys.modules[__name__], "NOW", now)
    monkeypatch.setattr("tests.integration.test_agent_graph.NOW", now)


def _ctx(app_engine, tid, email):
    with tenant_session(tid, app_engine) as s:
        return load_context(s, tid, s.scalar(select(User.id).where(User.email == email)))


@pytest.fixture
def staff(app_engine, policies_loaded, tenant, case):
    cfg = policies_loaded[tenant.name]
    return [_ctx(app_engine, case["tid"], u.email) for u in cfg.users if u.role in STAFF]


def _deps(app_engine):
    return graph.Deps(app_engine, None, None, EMBEDDER, now=NOW)


def _paused_refund(app_engine, case):
    clf = FakeLLM({"Classification": [_classify()]})
    res = FakeLLM({"ResolutionDraft": [_refund(case)]})
    deps = graph.Deps(app_engine, clf, res, EMBEDDER, now=NOW)
    out = graph.run_case(deps, case["tid"], case["case_id"], "One item was missing.",
                         FakeBudget([clf, res]))  # fmt: skip
    assert out["outcome"] == "proposed" and out["paused"], out.get("reason")
    return uuid.UUID(out["proposal_id"]), uuid.UUID(out["run_id"])


def _approve_by_someone(app_engine, case, staff, pid, exclude=()):
    """The first authorized staff member (not in `exclude`) who may approve this proposal."""
    for ctx in sorted(staff, key=lambda c: c.role == "hq_owner"):  # scoped reviewers first
        if ctx.user_id in exclude:
            continue
        try:
            with tenant_session(case["tid"], app_engine) as s:
                decide(s, ctx, pid, "approved", NOW)
            return ctx
        except (NotFound, Forbidden, NotEligible):
            continue
    pytest.skip("no other authorized approver for this proposal")


def _ops(case):
    return get_mock("payment").operations(merchant_id_for(case["tid"]))


def _db(app_engine, case, pid):
    with tenant_session(case["tid"], app_engine) as s:
        execution = s.scalar(select(Execution).where(Execution.proposal_id == pid))
        return {
            "status": s.get(Case, case["case_id"]).status,
            "key": execution.idempotency_key if execution else None,
            "execution": execution.status if execution else None,
            "verifications": list(
                s.scalars(
                    select(Verification.status).where(Verification.execution_id == execution.id)
                )
            )
            if execution
            else [],  # fmt: skip
            "approver": s.scalar(select(Approval.decided_by).where(Approval.proposal_id == pid)),
        }


def _seen(collector, stage):
    return [e for e in collector.events if e.stage == stage]


def test_a_restart_and_another_approver_continue_one_trace(app_engine, case, staff):
    with capture() as first:
        pid, run_id = _paused_refund(app_engine, case)
    waits = [e for e in _seen(first, "workflow") if e.result == "wait"]
    assert [(e.result, e.reason) for e in waits] == [("wait", "approval")]
    assert not _seen(first, "execution") and not _seen(first, "payment")
    paused = waits[0]

    # Restart: nothing is shared with the first worker except the trusted test binding.
    approver = _approve_by_someone(app_engine, case, staff, pid)
    with capture() as second:
        second.bind(case["tid"], run_id, (paused.trace_id, paused.step_id))
        out = agent_runner.after_decision(app_engine, case["tid"], case["case_id"], pid, True)
    assert out["outcome"] == "resolved"

    resumed = _seen(second, "workflow")
    assert len(resumed) == 1
    assert resumed[0].trace_id == paused.trace_id and resumed[0].parent_id == paused.step_id
    assert resumed[0].result != "wait"  # active processing, not the human wait
    first_ids = {e.step_id for e in first.events}
    assert all(e.step_id not in first_ids for e in second.events)  # fresh step per attempt
    assert len({e.step_id for e in second.events}) == len(second.events)
    assert not [e for e in _seen(second, "resume") if e.reason == "gap"]
    assert [(e.result, e.reason) for e in _seen(second, "approval")] == [("ok", "none")]
    assert [e.result for e in _seen(second, "payment")] == ["ok"]
    assert [(e.result, e.reason) for e in _seen(second, "verification")] == [
        ("ok", "verified_success")
    ]

    db = _db(app_engine, case, pid)  # the application state, independently of the trace
    assert (db["status"], db["execution"], db["verifications"]) == (
        "resolved", "succeeded", ["verified"])  # fmt: skip
    assert db["approver"] == approver.user_id and db["key"] == refund_key(pid)
    assert len(_ops(case)) == 1


def test_a_switched_remedy_inherits_no_approval(app_engine, case, staff):
    hq = next((c for c in staff if c.role == "hq_owner"), None)
    if hq is None:
        pytest.skip("no hq_owner in this tenant")
    with capture() as first:
        pid, run_id = _paused_refund(app_engine, case)
    paused = next(e for e in _seen(first, "workflow") if e.result == "wait")
    with tenant_session(case["tid"], app_engine) as s:
        try:
            _, options = alternatives(s, hq, pid)
        except (AlreadyDecided, NotEligible):
            options = []
        choice = next((o for o in options if o.min_paise > 0), None)
        if choice is None:
            pytest.skip("no alternative remedy for this proposal")
        switched = switch_remedy(s, hq, pid, action=choice.action, amount_paise=choice.min_paise,
                                 approve=False, note="customer prefers another remedy",
                                 now=NOW)  # fmt: skip
        new = switched.proposal.id
        assert switched.approval is None
    with capture() as second:
        second.bind(case["tid"], run_id, (paused.trace_id, paused.step_id))
        out = agent_runner.resume_after_decision(app_engine, case["tid"], case["case_id"], new)
    assert out["paused"]
    assert not [e for e in _seen(second, "approval") if e.result == "ok"]
    assert not _seen(second, "execution") and not _seen(second, "payment")
    assert [(e.result, e.reason) for e in _seen(second, "workflow")] == [("wait", "approval")]
    for proposal in (pid, new):  # independently: nothing approved or executed
        db = _db(app_engine, case, proposal)
        assert db["approver"] is None and db["execution"] is None
    assert _ops(case) == []


def test_busy_and_duplicate_resumes_pay_once_with_one_key(app_engine, case, staff):
    pid, run_id = _paused_refund(app_engine, case)
    with tenant_session(case["tid"], app_engine) as s:  # another worker holds the run
        s.get(WorkflowRun, run_id).status = "running"
    _approve_by_someone(app_engine, case, staff, pid)
    hq = staff[0]

    with capture() as c:
        busy = graph.run_case(_deps(app_engine), case["tid"], case["case_id"], "again", None)
        out = agent_runner.after_decision(app_engine, case["tid"], case["case_id"], pid, True)
        key_after_first = _db(app_engine, case, pid)["key"]
        routes_approvals._after_decision(app_engine, hq, case["case_id"], pid, "refund", True)
    assert busy["outcome"] == "skipped" and out["outcome"] == "resolved"

    assert [(e.result, e.reason) for e in _seen(c, "workflow")] == [("skipped", "busy")]
    assert [(e.result, e.reason) for e in _seen(c, "resume")] == [("skipped", "busy")] * 2
    assert len(_seen(c, "fallback")) == 2
    payments = [(e.result, e.reason) for e in _seen(c, "payment")]
    assert payments.count(("ok", "none")) == 1  # one send
    assert ("skipped", "duplicate") in payments  # the second pass never sends
    verifications = _seen(c, "verification")
    assert verifications and verifications[0].result == "ok"
    assert {e.reason for e in verifications} == {"verified_success"}

    db = _db(app_engine, case, pid)
    assert len(_ops(case)) == 1
    assert db["key"] == key_after_first == refund_key(pid)
    assert (db["status"], db["execution"], db["verifications"]) == (
        "resolved", "succeeded", ["verified"])  # fmt: skip
