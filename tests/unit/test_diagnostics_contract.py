"""S19.1a diagnostics contract: validated fields, bounded buffer, never breaks a caller."""

import contextvars
import threading
import uuid

import pytest

from app.core import diagnostics as d

HEX_A = "a" * 32
HEX_B = "b" * 32
HEX_C = "c" * 32

GOOD = dict(
    trace_id=HEX_A,
    step_id=HEX_B,
    parent_id=None,
    attempt=1,
    stage="request",
    result="ok",
    reason="none",
    elapsed_us=0,
)


def _ids():
    return uuid.uuid4(), uuid.uuid4()


# --- disabled -------------------------------------------------------------


def test_disabled_collects_nothing_and_returns_off():
    assert d.enabled() is False
    assert d.span("model") is d._OFF
    assert d.segment() is d._OFF
    assert d.workflow(*_ids()) is d._OFF
    with d.span("model") as step:
        step.finish("error", "internal")
    assert d.mark("access") is None
    assert d._current.get() is None


def test_closed_collector_is_disabled():
    with d.capture() as c:
        pass
    token = d._current.set(c)
    try:
        assert d.enabled() is False
        assert d.span("model") is d._OFF
        d.mark("access")
        assert c.events == ()
    finally:
        d._current.reset(token)


# --- Event validation -----------------------------------------------------


def test_event_accepts_good_fields():
    event = d.Event(**GOOD)
    assert event.version == 1


@pytest.mark.parametrize(
    "override",
    [
        {"version": 2},
        {"version": True},
        {"attempt": True},
        {"elapsed_us": True},
        {"trace_id": "z" * 32},
        {"trace_id": "A" * 32},
        {"trace_id": "a" * 31},
        {"trace_id": "0" * 32},
        {"step_id": "0" * 32},
        {"step_id": 123},
        {"parent_id": "0" * 32},
        {"parent_id": "nothex"},
        {"parent_id": HEX_B},
        {"attempt": 0},
        {"attempt": 65536},
        {"attempt": 1.0},
        {"stage": "secret"},
        {"result": "maybe"},
        {"reason": "customer said hi"},
        {"elapsed_us": -1},
        {"elapsed_us": 1.5},
        {"elapsed_us": 2**63},
    ],
)
def test_event_rejects_bad_field(override):
    with pytest.raises(ValueError):
        d.Event(**{**GOOD, **override})


def test_event_rejects_extra_field():
    with pytest.raises(TypeError):
        d.Event(**GOOD, note="private")


# --- mark / rejected payload ----------------------------------------------

SECRET = "PRIVATE-MARKER-9f3"


def _all_state(collector):
    names = list(vars(collector)) if hasattr(collector, "__dict__") else []
    names += list(getattr(type(collector), "__slots__", ()))
    return repr([getattr(collector, n, None) for n in names])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"stage": SECRET},
        {"stage": "access", "result": SECRET},
        {"stage": "access", "reason": SECRET},
        {"stage": "access", "attempt": SECRET},
        {"stage": "access", "elapsed_us": SECRET},
    ],
)
def test_invalid_mark_counts_drop_and_keeps_no_payload(kwargs):
    with d.capture() as c:
        d.mark(**kwargs)
        assert c.events == ()
        assert c.dropped == 1
        assert SECRET not in _all_state(c)


def test_valid_mark_records_event():
    with d.capture() as c:
        d.mark("access", "ok", "none", elapsed_us=5)
    (event,) = c.events
    assert (event.stage, event.result, event.reason, event.elapsed_us) == (
        "access",
        "ok",
        "none",
        5,
    )
    assert event.parent_id is None


# --- capacity -------------------------------------------------------------


def test_capacity_zero_drops_everything():
    with d.capture(0) as c:
        d.mark("access")
        with d.span("model"):
            pass
    assert c.events == ()
    assert c.dropped == 2


def test_full_buffer_drops_and_counts():
    with d.capture(2) as c:
        for _ in range(5):
            d.mark("access")
    assert len(c.events) == 2
    assert c.dropped == 3


@pytest.mark.parametrize("capacity", [-1, 4097, 1.0, True, "10", None])
def test_out_of_range_capacity_raises(capacity):
    with pytest.raises(ValueError):
        d.Collector(capacity)


# --- linking --------------------------------------------------------------


def test_parent_child_linking():
    with d.capture() as c, d.span("model"):
        d.mark("cache", "ok", "hit")
        with d.span("provider", attempt=2):
            pass
    by_stage = {e.stage: e for e in c.events}
    model, cache, provider = by_stage["model"], by_stage["cache"], by_stage["provider"]
    assert model.parent_id is None
    assert cache.parent_id == model.step_id
    assert provider.parent_id == model.step_id
    assert provider.attempt == 2
    assert {e.trace_id for e in c.events} == {model.trace_id}
    assert len({e.step_id for e in c.events}) == 3


def test_segment_and_workflow_start_fresh_trace_inside_span():
    with d.capture() as c, d.span("model"):
        with d.segment():
            pass
        with d.workflow(*_ids()):
            pass
    by_stage = {e.stage: e for e in c.events}
    traces = {e.trace_id for e in c.events}
    assert len(traces) == 3
    assert by_stage["request"].parent_id is None
    assert by_stage["workflow"].parent_id is None


def test_span_exception_records_error_and_reraises():
    with d.capture() as c, pytest.raises(RuntimeError), d.span("model"):
        raise RuntimeError(SECRET)
    (event,) = c.events
    assert (event.result, event.reason) == ("error", "internal")
    assert SECRET not in repr(c.events)


def test_explicit_finish_is_kept():
    with d.capture() as c, d.span("model") as step:
        step.finish("skipped", "fallback")
    assert (c.events[0].result, c.events[0].reason) == ("skipped", "fallback")


def test_invalid_finish_drops():
    with d.capture() as c, d.span("model") as step:
        step.finish(SECRET)
    assert c.events == ()
    assert c.dropped == 1
    assert SECRET not in _all_state(c)


@pytest.mark.parametrize("bad", [("t", "r"), (str(uuid.uuid4()), uuid.uuid4()), (None, None)])
def test_workflow_with_non_uuid_drops(bad):
    with d.capture() as c:
        assert d.workflow(*bad) is d._OFF
    assert c.events == ()
    assert c.dropped == 1


# --- continuation ---------------------------------------------------------


def test_resume_without_link_emits_gap():
    with d.capture() as c, d.workflow(*_ids(), resume=True):
        pass
    gap = [e for e in c.events if e.stage == "resume"]
    assert [(e.result, e.reason) for e in gap] == [("unknown", "gap")]
    flow = next(e for e in c.events if e.stage == "workflow")
    assert flow.parent_id is None
    assert gap[0].parent_id == flow.step_id


def test_only_wait_stores_continuation_and_later_non_wait_removes_it():
    key = _ids()
    with d.capture() as c:
        with d.workflow(*key):
            pass
        assert c.continuation(*key) is None
        with d.workflow(*key) as step:
            step.finish("wait", "approval")
        waiting = c.events[-1]
        assert c.continuation(*key) == (waiting.trace_id, waiting.step_id)
        with d.workflow(*key, resume=True, attempt=2):
            pass
        resumed = c.events[-1]
        assert resumed.trace_id == waiting.trace_id
        assert resumed.parent_id == waiting.step_id
        assert resumed.step_id != waiting.step_id
        assert c.continuation(*key) is None
        with d.workflow(*key, resume=True, attempt=3):
            pass
        assert any(e.stage == "resume" and e.reason == "gap" for e in c.events)


@pytest.mark.parametrize("ending", ["error", "skipped", "raise"])
def test_non_wait_endings_remove_link(ending):
    key = _ids()
    with d.capture() as c:
        c.bind(*key, (HEX_A, HEX_B))
        try:
            with d.workflow(*key, resume=True) as step:
                if ending == "raise":
                    raise KeyError
                step.finish(ending, "internal")
        except KeyError:
            pass
        assert c.continuation(*key) is None


def test_continuation_contention_is_observation_lost():
    key = _ids()
    with d.capture() as c:
        c.bind(*key, (HEX_A, HEX_B))
        with c._lock:
            assert c.continuation(*key) is None


# --- bind -----------------------------------------------------------------


def test_bind_accepts_trusted_pair():
    key = _ids()
    with d.capture() as c:
        c.bind(*key, (HEX_A, HEX_B))
        with d.workflow(*key, resume=True):
            pass
    (event,) = c.events
    assert (event.trace_id, event.parent_id) == (HEX_A, HEX_B)


@pytest.mark.parametrize(
    "tenant, run, pair",
    [
        ("t", uuid.uuid4(), (HEX_A, HEX_B)),
        (uuid.uuid4(), str(uuid.uuid4()), (HEX_A, HEX_B)),
        (uuid.uuid4(), uuid.uuid4(), [HEX_A, HEX_B]),
        (uuid.uuid4(), uuid.uuid4(), HEX_A + HEX_B),
        (uuid.uuid4(), uuid.uuid4(), (HEX_A,)),
        (uuid.uuid4(), uuid.uuid4(), (HEX_A, HEX_B, HEX_C)),
        (uuid.uuid4(), uuid.uuid4(), (HEX_A, "0" * 32)),
        (uuid.uuid4(), uuid.uuid4(), (HEX_A, "XYZ")),
        (uuid.uuid4(), uuid.uuid4(), (HEX_A, HEX_A)),
    ],
)
def test_bind_rejects_invalid(tenant, run, pair):
    with d.capture() as c:
        with pytest.raises(ValueError):
            c.bind(tenant, run, pair)
        assert c._links == {}


def test_bind_rejects_closed_and_full():
    with d.capture(1) as c:
        c.bind(*_ids(), (HEX_A, HEX_B))
        with pytest.raises(ValueError):
            c.bind(*_ids(), (HEX_A, HEX_C))
    with pytest.raises(ValueError):
        c.bind(*_ids(), (HEX_A, HEX_B))
    assert c._links == {}


# --- threads and context --------------------------------------------------


def test_thread_isolation():
    barrier = threading.Barrier(2, timeout=10)
    seen = {}

    def worker(name):
        with d.capture() as c:
            barrier.wait()
            d.mark("access" if name == "a" else "policy")
            barrier.wait()
            seen[name] = c.events

    threads = [threading.Thread(target=worker, args=(n,)) for n in "ab"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [e.stage for e in seen["a"]] == ["access"]
    assert [e.stage for e in seen["b"]] == ["policy"]


def test_plain_new_thread_is_disabled_and_copy_context_inherits():
    result = {}
    with d.capture() as c, d.span("model"):
        t = threading.Thread(target=lambda: result.update(plain=d.enabled()))
        t.start()
        t.join()
        ctx = contextvars.copy_context()

        def task():
            result["copied"] = d.enabled()
            d.mark("cache", "ok", "hit")

        t = threading.Thread(target=ctx.run, args=(task,))
        t.start()
        t.join()
    assert result == {"plain": False, "copied": True}
    model = next(e for e in c.events if e.stage == "model")
    cache = next(e for e in c.events if e.stage == "cache")
    assert cache.parent_id == model.step_id


def test_capture_exit_closes_clears_and_restores_nested():
    with d.capture() as outer, d.span("model"):
        with d.capture() as inner:
            assert d._current.get() is inner
            assert d._parent.get() is None
            inner.bind(*_ids(), (HEX_A, HEX_B))
            d.mark("access")
        assert inner.closed is True
        assert inner._links == {}
        assert d._current.get() is outer
        assert d._parent.get() is not None
        d.mark("cache", "ok", "hit")
    assert outer.closed is True
    assert d._current.get() is None
    assert d._parent.get() is None
    assert [e.stage for e in inner.events] == ["access"]
    assert sorted(e.stage for e in outer.events) == ["cache", "model"]


def test_concurrent_drop_counting_is_exact():
    threads_n, per = 8, 500
    with d.capture(0) as c:
        barrier = threading.Barrier(threads_n, timeout=10)

        def worker():
            barrier.wait()
            for _ in range(per):
                d.mark("access")

        threads = [
            threading.Thread(target=contextvars.copy_context().run, args=(worker,))
            for _ in range(threads_n)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert c.dropped == threads_n * per


# --- broken collector fallback --------------------------------------------


class _BrokenClosed(d.Collector):
    @property
    def closed(self):
        raise RuntimeError("broken")

    @closed.setter
    def closed(self, value):
        pass


class _BrokenAppend(d.Collector):
    def _append(self, event, key=None):
        raise RuntimeError("broken")

    def continuation(self, tenant_id, run_id):
        raise RuntimeError("broken")


class _BrokenEverything(d.Collector):
    def _append(self, event, key=None):
        raise RuntimeError("broken")

    def _drop(self):
        raise RuntimeError("broken")

    def continuation(self, tenant_id, run_id):
        raise RuntimeError("broken")


def _exercise_all():
    d.enabled()
    d.mark("access")
    d.mark(SECRET)
    with d.span("model") as step:
        step.finish("ok")
    with d.segment():
        pass
    with d.workflow(*_ids(), resume=True):
        pass
    with d.workflow("x", "y"):
        pass
    with pytest.raises(ValueError, match="caller"), d.span("model"):
        raise ValueError("caller")


@pytest.mark.parametrize(
    "factory",
    [
        lambda: object(),
        lambda: "not a collector",
        lambda: _BrokenClosed(),
        lambda: _BrokenAppend(),
        lambda: _BrokenEverything(),
    ],
)
def test_broken_collector_never_raises_to_caller(factory):
    token = d._current.set(factory())
    try:
        _exercise_all()
    finally:
        d._current.reset(token)


@pytest.mark.parametrize("factory", [object, _BrokenClosed])
def test_unusable_collector_reads_as_disabled(factory):
    token = d._current.set(factory())
    try:
        assert d.enabled() is False
        assert d.span("model") is d._OFF
        assert d.workflow(*_ids()) is d._OFF
    finally:
        d._current.reset(token)


def test_broken_append_counts_drops():
    collector = _BrokenAppend()
    token = d._current.set(collector)
    try:
        d.mark("access")
        with d.span("model"):
            pass
    finally:
        d._current.reset(token)
    assert collector.dropped == 2


# --- detached -------------------------------------------------------------


def test_detached_clears_parent_inside_and_restores_after():
    seen = {}

    def task(value, *, flag):
        seen["parent"] = d._parent.get()
        seen["args"] = (value, flag)
        d.mark("access")
        return "done"

    with d.capture() as c, d.span("model"):
        before = d._parent.get()
        assert d.detached(task)(1, flag=True) == "done"
        assert d._parent.get() == before
    assert seen == {"parent": None, "args": (1, True)}
    access = next(e for e in c.events if e.stage == "access")
    model = next(e for e in c.events if e.stage == "model")
    assert access.parent_id is None
    assert access.trace_id != model.trace_id


def test_detached_works_when_disabled_and_propagates_task_errors():
    assert d.detached(lambda: d.enabled())() is False

    def boom():
        raise LookupError("task")

    with pytest.raises(LookupError, match="task"):
        d.detached(boom)()


def test_detached_with_broken_collector_never_raises_from_diagnostics():
    token = d._current.set(_BrokenEverything())
    try:
        assert d.detached(_exercise_all)() is None
    finally:
        d._current.reset(token)
