"""Direct-question and background-task diagnostics. In-memory rows only, no database.

The question route runs through the offline document-QA adapter, so the real scope,
policy and referral logic executes. Capture must never change the answer.
"""

import threading
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import BackgroundTasks, HTTPException, Response

from app.api import routes_case_questions as questions
from app.api import routes_cases as cases
from app.core import diagnostics
from app.core.models import Case
from evals.document_qa import adapter, fixtures

SHAPES = ("outlets", "brands")


def scenario(key, shape, audience="staff", language="en"):
    return next(
        s
        for s in fixtures.scenarios()
        if s.example.key == key
        and s.shape == shape
        and s.audience == audience
        and s.language == language
    )


def ask(s):
    """The observation, or the HTTP status of a denial that the adapter re-raises."""
    try:
        return adapter._ask(s, s.example.key.split("-", 1)[1])
    except HTTPException as exc:
        return exc.status_code


def traced(s):
    with diagnostics.capture() as collector:
        result = ask(s)
    return result, collector.events


def shape(events):
    return [(e.stage, e.result, e.reason, e.attempt, e.parent_id is None) for e in events]


def assert_linked(events):
    request = events[-1]
    assert request.stage == "request" and request.parent_id is None
    assert {e.trace_id for e in events} == {request.trace_id}
    assert all(e.parent_id == request.step_id for e in events[:-1])


def stages(events):
    return {e.stage for e in events}


@pytest.mark.parametrize("shape_", SHAPES)
@pytest.mark.parametrize("audience", ["staff", "customer"])
def test_status_question_has_access_but_no_policy_or_model(shape_, audience):
    s = scenario("02-verified", shape_, audience)
    result, events = traced(s)
    assert result == ask(s)
    assert result.disposition == "answered" and result.lookup == 0
    assert shape(events) == [("access", "ok", "none", 1, False), ("request", "ok", "none", 1, True)]
    assert_linked(events)
    assert not stages(events) & {"policy", "model", "provider", "cache"}


@pytest.mark.parametrize("shape_", SHAPES)
@pytest.mark.parametrize("audience", ["staff", "customer"])
def test_policy_question_records_actual_selection(shape_, audience):
    s = scenario("12-direct", shape_, audience)
    result, events = traced(s)
    assert result == ask(s)
    assert result.evidence is not None and result.lookup == 1
    assert shape(events) == [
        ("access", "ok", "none", 1, False),
        ("policy", "ok", "none", 1, False),
        ("request", "ok", "none", 1, True),
    ]
    assert_linked(events)
    policy = events[1]
    assert policy.elapsed_us is not None and policy.elapsed_us >= 0
    assert not stages(events) & {"model", "provider"}


@pytest.mark.parametrize("shape_", SHAPES)
def test_unsupported_policy_is_skipped_and_referred(shape_):
    s = scenario("10-unsupported", shape_)
    result, events = traced(s)
    assert result == ask(s)
    assert result.disposition == "needs_human" and result.referrals == 1
    assert shape(events) == [
        ("access", "ok", "none", 1, False),
        ("policy", "skipped", "unsupported", 1, False),
        ("referral", "ok", "review", 1, False),
        ("request", "pending", "review", 1, True),
    ]


@pytest.mark.parametrize("shape_", SHAPES)
def test_needs_human_status_refers_without_policy(shape_):
    s = scenario("02-timeout", shape_, "customer")
    result, events = traced(s)
    assert result == ask(s)
    assert result.requested and result.referrals == 1 and result.lookup == 0
    assert shape(events) == [
        ("access", "ok", "none", 1, False),
        ("referral", "ok", "review", 1, False),
        ("request", "pending", "review", 1, True),
    ]


@pytest.mark.parametrize("shape_", SHAPES)
@pytest.mark.parametrize("audience", ["staff", "customer"])
def test_unrelated_question_stops_before_policy(shape_, audience):
    s = scenario("03-unrelated", shape_, audience)
    result, events = traced(s)
    assert result == ask(s)
    assert result.disposition == "refused_out_of_scope" and result.lookup == 0
    assert shape(events) == [
        ("access", "ok", "none", 1, False),
        ("request", "skipped", "unrelated", 1, True),
    ]


DENIED = [("request", "denied", "denied", 1, True)]


@pytest.mark.parametrize("shape_", SHAPES)
@pytest.mark.parametrize("key", ["04-tenant", "04-scope", "04-absent", "05-retarget"])
def test_denied_question_is_one_unlinked_event(shape_, key):
    s = scenario(key, shape_)
    result, events = traced(s)
    assert result == ask(s) and result.disposition == "access_denied" and result.lookup == 0
    assert shape(events) == DENIED


@pytest.mark.parametrize("shape_", SHAPES)
def test_forbidden_and_absent_have_identical_shape(shape_, monkeypatch):
    absent = traced(scenario("04-absent", shape_))[1]

    def forbidden(*args):
        raise HTTPException(403, "forbidden")

    monkeypatch.setattr(questions, "visible_case", forbidden)
    status, events = traced(scenario("12-direct", shape_))
    assert status == 403
    assert shape(events) == shape(absent) == DENIED


def _withdrawing(monkeypatch):
    """Withdraw the caller's outlet right after the first case lookup succeeds."""

    class Rows(adapter._Rows):
        withdrawn = False

        def get(self, model, key):
            row = super().get(model, key)
            if model is Case and row is not None and not self.withdrawn:
                self.withdrawn = True
                self.ctx = replace(self.ctx, location_ids=frozenset({UUID(int=99)}))
            return row

    monkeypatch.setattr(adapter, "_Rows", Rows)


@pytest.mark.parametrize("shape_", SHAPES)
@pytest.mark.parametrize("audience", ["staff", "customer"])
@pytest.mark.parametrize("key", ["12-direct", "02-verified", "03-unrelated", "02-timeout"])
def test_withdrawn_role_is_denied_without_access_or_policy(shape_, audience, key, monkeypatch):
    _withdrawing(monkeypatch)
    s = scenario(key, shape_, audience)
    off = ask(s)
    result, events = traced(s)
    assert result == off and result.disposition == "access_denied"
    assert result.referrals == 0 and result.actions == 0
    assert shape(events) == DENIED


@pytest.mark.parametrize("s", fixtures.scenarios(), ids=lambda s: s.id)
def test_capture_never_changes_answers(s):
    off = adapter.observe(s)
    with diagnostics.capture() as collector:
        on = adapter.observe(s)
    assert on == off
    assert collector.dropped == 0
    assert not stages(collector.events) & {"model", "provider", "cache", "structure"}


def test_concurrent_requests_keep_their_own_events():
    gate = threading.Barrier(2)
    # The adapter patches module attributes, which is process-wide, so the asks take turns. Both
    # captures stay open the whole time, and that is what must not mix.
    turn = threading.Lock()
    seen = {}

    def run(name, key, shape_):
        s = scenario(key, shape_)
        with diagnostics.capture() as collector:
            gate.wait()
            for _ in range(5):
                with turn:
                    ask(s)
        seen[name] = collector.events

    threads = [
        threading.Thread(target=run, args=("status", "02-verified", "outlets")),
        threading.Thread(target=run, args=("denied", "04-absent", "brands")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert shape(seen["denied"]) == DENIED * 5
    assert (
        shape(seen["status"])
        == [
            ("access", "ok", "none", 1, False),
            ("request", "ok", "none", 1, True),
        ]
        * 5
    )
    assert not {e.trace_id for e in seen["status"]} & {e.trace_id for e in seen["denied"]}


# Background work scheduled by a request starts unlinked.


def test_detached_task_starts_without_request_parent():
    calls = []

    def task(value):
        diagnostics.mark("dispatch")
        calls.append(value)
        return value

    with diagnostics.capture() as collector, diagnostics.segment():
        assert cases.detached(task)("x") == "x"
        diagnostics.mark("access")
    dispatch, access, request = collector.events
    assert calls == ["x"]
    assert dispatch.stage == "dispatch" and dispatch.parent_id is None
    assert dispatch.trace_id != request.trace_id
    assert access.parent_id == request.step_id


def test_detached_task_without_capture_is_silent():
    assert cases.detached(lambda: diagnostics.enabled())() is False


@pytest.mark.parametrize("shape_", SHAPES)
def test_create_case_schedules_detached_agent_run(shape_, monkeypatch):
    tenant = UUID(int=1)
    ids = {"brand_ids": frozenset({UUID(int=4)})} if shape_ == "brands" else {}
    ctx = SimpleNamespace(
        role="customer", tenant_id=tenant, location_ids=frozenset({UUID(int=5)}), **ids
    )
    now = cases.datetime(2026, 12, 25, tzinfo=cases.UTC)
    case = SimpleNamespace(id=UUID(int=6), status="investigating", opened_at=now)
    runs = []

    def run_agents(engine, tenant_id, case_id, message):
        with diagnostics.workflow(tenant_id, case_id):
            diagnostics.mark("classify")
        runs.append((tenant_id, case_id))

    monkeypatch.setattr(cases, "get_settings", lambda: SimpleNamespace(engine_mode="agents"))
    monkeypatch.setattr(cases, "open_case", lambda *a, **k: (case, None))
    monkeypatch.setattr(cases, "datetime", SimpleNamespace(now=lambda tz: now))
    monkeypatch.setattr(cases, "_out", lambda *a: "out")
    monkeypatch.setattr(cases, "run_agents", run_agents)
    background = BackgroundTasks()
    db = SimpleNamespace(flush=lambda: None)
    body = cases.CaseIn(transaction_id=UUID(int=7), message="Late order", category=None)
    with diagnostics.capture() as collector, diagnostics.segment():
        assert cases.create_case(body, background, Response(), ctx, db, object()) == "out"
        for task in background.tasks:
            task.func(*task.args, **task.kwargs)
    classify, workflow, request = collector.events
    assert runs == [(tenant, case.id)]
    assert workflow.stage == "workflow" and workflow.parent_id is None
    assert workflow.trace_id != request.trace_id
    assert classify.parent_id == workflow.step_id
