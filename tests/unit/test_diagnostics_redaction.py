"""S19.1e: no request content reaches diagnostic events, the local report or logs.

Distinctive synthetic markers are injected into questions, policy passage text, headers,
identifiers, model replies and exception messages. They must reach the application (so
the check is meaningful) but never repr(collector.events), the rendered report or caplog.
"""

import json
import logging
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import Response
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.config import Settings
from app.core import diagnostics
from app.core.diagnostics import Event
from app.engine import lifecycle
from app.llm.providers import LLMClient, RunBudget, Target
from evals.diagnostics import model, report
from evals.diagnostics.__main__ import main
from evals.document_qa import adapter, fixtures


def M(n):
    return f"ZQX-MARKER-{n}"


# Identifiers cannot hold text, so they carry distinctive hex instead.
ID_MARKERS = {
    "tenant": uuid.UUID("7a9c0ffe-0000-4bad-8bad-0000000000a1"),
    "user": uuid.UUID("7a9c0ffe-0000-4bad-8bad-0000000000a2"),
    "case": uuid.UUID("7a9c0ffe-0000-4bad-8bad-0000000000a3"),
    "run": uuid.UUID("7a9c0ffe-0000-4bad-8bad-0000000000a4"),
}
FORBIDDEN = [
    "ZQX-MARKER",
    "7a9c0ffe",
    *(str(u) for u in ID_MARKERS.values()),
    *(u.hex for u in ID_MARKERS.values()),
]


def assert_clean(*texts):
    for text in texts:
        for marker in FORBIDDEN:
            assert marker not in text, marker


def assert_clean_logs(caplog):
    assert_clean(caplog.text, *(repr(r.args) + r.getMessage() for r in caplog.records))


def _reference(planned, events):
    """Reference labeller (the learner's label_stage may be unimplemented)."""
    if not events:
        return "Unknown" if planned else "N/A"
    final = events[-1].result
    if final in ("wait", "pending"):
        return "Wait"
    if final in ("error", "rejected", "denied"):
        return "Failed"
    return "Unknown" if final == "unknown" else "Ok"


# ---------------------------------------------------------------- direct questions

KEYS = ("12-direct", "10-unsupported", "02-timeout", "03-unrelated", "04-tenant")
KEYS += ("04-scope", "05-owner")  # wrong outlet or brand, wrong owner
SUBSET = tuple(
    s
    for s in fixtures.scenarios()
    if s.example.key in KEYS
    and s.language in ("en", "hi-Latn")
    and s.audience == "staff"
    or s.example.key == "05-owner"
)


@pytest.fixture(params=["question", "content"])
def marked(request, monkeypatch, caplog):
    """Markers in the question text, or in every PDF page, the headers and identifiers.

    The question route matches exact phrases, so a marked question is refused or denied
    before policy; the content run keeps the phrase so the passage path executes."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(fixtures, "scenarios", lambda: SUBSET)
    monkeypatch.setattr(model, "label_stage", _reference)
    if request.param == "question":
        questions = {k: tuple(f"{q} {M(1)}" for q in v) for k, v in fixtures.QUESTIONS.items()}
        monkeypatch.setattr(fixtures, "QUESTIONS", questions)
        return request.param
    plain_pages = fixtures.pages

    def pages(version):
        return [f"{p} {M(2)}" for p in plain_pages(version)]

    monkeypatch.setattr(fixtures, "pages", pages)
    monkeypatch.setattr(adapter, "pages", pages)
    monkeypatch.setattr(
        adapter, "Response", lambda: Response(headers={"X-Request-Id": M(3), "X-Debug": M(4)})
    )

    class Rows(adapter._Rows):
        def __init__(self, s):
            super().__init__(s)
            self.ctx = replace(self.ctx, tenant_id=ID_MARKERS["tenant"], user_id=ID_MARKERS["user"])
            self.case.id = ID_MARKERS["case"]

    monkeypatch.setattr(adapter, "_Rows", Rows)
    return request.param


def test_subset_covers_shapes_owner_and_outlet():
    assert {s.shape for s in SUBSET} == {"outlets", "brands"}
    assert {"04-scope", "05-owner", "04-tenant"} <= {s.example.key for s in SUBSET}


@pytest.mark.parametrize("s", SUBSET, ids=lambda s: s.id)
def test_question_markers_never_reach_events(s, marked, caplog):
    assert (M(1) in s.question) == (marked == "question")
    with diagnostics.capture() as collector:
        observation = adapter.observe(s)
    assert collector.events, "the request was observed"
    assert_clean(repr(collector.events), repr(collector.dropped))
    assert_clean_logs(caplog)
    if marked == "content" and s.example.key == "12-direct":
        # The passage marker did reach the application's own (staff) answer.
        assert any(M(2) in line for line in observation.details)


def test_rendered_report_has_no_markers(marked, caplog, capsys):
    captured = report.replay()
    text = "\n".join(report.render(report.explain(captured)))
    assert_clean(text, repr(captured))
    assert main([]) == 0
    out = capsys.readouterr()
    assert out.out.strip().endswith("runs")
    assert_clean(out.out, out.err)
    assert_clean_logs(caplog)


# ---------------------------------------------------------------- model replies and errors


class _Verdict(BaseModel):
    category: str


class _Failure(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status_code = status
        self.response = SimpleNamespace(headers={"x-request-id": M(5), "retry-after": "0"})


class _Chat:
    def __init__(self, *script):
        self.script = list(script)

    def invoke(self, msgs):
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return AIMessage(content=step, response_metadata={"id": M(6)})


def _client(primary, backup=None):
    settings = Settings(
        _env_file=None,
        app_env="test",
        llm_retry_attempts=1,
        llm_retry_base_seconds=0.0,
        llm_retry_max_seconds=0.0,
    )
    return LLMClient(
        Target("primary", "p-model", primary),
        Target("backup", "b-model", backup) if backup else None,
        budget=RunBudget(max_calls=8, max_provider_requests=8),
        settings=settings,
        sleep=lambda _: None,
    )


MESSAGES = [("system", f"Policy says {M(7)}"), ("human", f"Order {M(8)} was late")]
REPLY = json.dumps({"category": M(9)})


@pytest.mark.parametrize(
    "build,call",
    [
        (lambda: _client(_Chat(_Failure(M(10), 429), M(11))), "invoke"),
        (lambda: _client(_Chat(_Failure(M(12))), _Chat(M(13))), "invoke"),
        (lambda: _client(_Chat(_Failure(M(14))), _Chat(_Failure(M(15)))), "invoke"),
        (lambda: _client(_Chat(f"not json {M(16)}", REPLY)), "structured"),
        (lambda: _client(_Chat(f"bad {M(17)}", f"worse {M(18)}")), "structured"),
    ],
    ids=["retry", "fallback", "failure", "repair", "repair-fails"],
)
def test_model_content_never_reaches_events_or_logs(build, call, caplog):
    caplog.set_level(logging.DEBUG)
    llm = build()
    with diagnostics.capture() as collector:
        try:
            result = (
                llm.invoke_structured(MESSAGES, _Verdict) if call == "structured" else
                llm.invoke(MESSAGES)
            )  # fmt: skip
        except Exception as exc:  # the caller's own error may carry content; events may not
            result = exc
    assert collector.events
    assert "ZQX-MARKER" in repr(result) or isinstance(result, Exception)
    assert_clean(repr(collector.events))
    assert_clean_logs(caplog)


# ---------------------------------------------------------------- exceptions and malformed input


def test_exception_messages_never_reach_events(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    def fail(*a):
        raise RuntimeError(M(20))

    monkeypatch.setattr(lifecycle, "_execute_approved", fail)
    tenant, run = ID_MARKERS["tenant"], ID_MARKERS["run"]
    with diagnostics.capture() as collector:
        with (
            pytest.raises(RuntimeError, match=M(20)),
            diagnostics.workflow(tenant, run, resume=True),
        ):
            lifecycle.execute_approved(None, tenant, run)
        with (
            pytest.raises(ValueError, match=M(21)),
            diagnostics.segment(),
            diagnostics.span("model"),
        ):
            raise ValueError(M(21))
    assert [(e.stage, e.result) for e in collector.events][-2:] == [
        ("model", "error"),
        ("request", "error"),
    ]
    assert_clean(repr(collector.events))
    assert_clean_logs(caplog)


def test_malformed_events_are_dropped_without_keeping_the_value(caplog):
    caplog.set_level(logging.DEBUG)
    tenant, run = ID_MARKERS["tenant"], ID_MARKERS["run"]
    with diagnostics.capture() as collector:
        diagnostics.mark(M(30))
        diagnostics.mark("access", M(31))
        diagnostics.mark("access", "ok", M(32))
        diagnostics.mark("access", attempt=M(33))
        diagnostics.mark("access", elapsed_us=M(34))
        with diagnostics.span(M(35)) as step:
            step.finish(M(36), M(37))
        with diagnostics.workflow(M(38), run):
            pass
        with diagnostics.workflow(tenant, run) as step:
            step.finish("wait", M(39))
        collector._append(None, key=(tenant, run))
        errors = []
        for bad in (
            lambda: Event(M(40), "a" * 32, None, 1, "access", "ok", "none", None),
            lambda: Event("a" * 32, "b" * 32, None, 1, M(41), "ok", "none", None),
            lambda: collector.bind(tenant, run, (M(42), "a" * 32)),
            lambda: diagnostics.Collector(M(43)),
        ):
            with pytest.raises(ValueError) as info:
                bad()
            errors.append(str(info.value))
        links = repr(collector._links)
    assert collector.events == ()
    assert collector.dropped == 9
    assert_clean(repr(collector.events), links, *errors)
    assert_clean_logs(caplog)


@pytest.mark.parametrize("shape", ["outlets", "brands"])
def test_two_tenants_and_wrong_scope_keep_identifiers_out(shape, marked, caplog):
    other = uuid.UUID("7a9c0ffe-0000-4bad-8bad-0000000000b1")
    FORBIDDEN.append(str(other))
    try:
        cases = [s for s in SUBSET if s.shape == shape]
        with diagnostics.capture() as collector:
            for s in cases:
                adapter.observe(s)
            with diagnostics.workflow(other, ID_MARKERS["run"], resume=True):
                diagnostics.mark("access", "denied", "denied")
        assert_clean(repr(collector.events))
        assert_clean_logs(caplog)
    finally:
        FORBIDDEN.remove(str(other))
