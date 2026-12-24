"""Opt-in, process-local diagnostics for synthetic tests only.

No environment toggle, network sink, background worker, or business-state writes.
Only the test coordinator may install a collector. Context is scoped to a task.

Contract: no collector failure ever reaches a caller. A missing, closed or broken
collector degrades to the disabled behaviour (``enabled()`` is False and every
entry point returns ``_OFF`` or does nothing). Invalid fields are dropped and
counted; the rejected value is never kept.
"""

import re
from contextlib import contextmanager, suppress
from contextvars import Context, ContextVar, copy_context
from dataclasses import dataclass
from functools import wraps
from secrets import token_hex
from threading import Lock
from time import monotonic_ns
from uuid import UUID

_STAGES = frozenset(
    [
        "request",
        "workflow",
        "resume",
        "approval",
        "execution",
        "verification",
        "payment",
        "reconcile",
        "fallback",
        "embedding",
        "policy",
        "search",
        "classify",
        "investigate",
        "resolve",
        "propose",
        "ask",
        "escalate",
        "access",
        "referral",
        "model",
        "provider",
        "cache",
        "structure",
        "dispatch",
    ]
)
_RESULTS = frozenset(
    ["ok", "error", "wait", "skipped", "rejected", "unknown", "recovered", "denied", "pending"]
)
_REASONS = frozenset(
    [
        "none",
        "internal",
        "busy",
        "absent",
        "stale",
        "human",
        "rule",
        "rejected",
        "customer",
        "approval",
        "pending",
        "conflict",
        "missing",
        "blocked",
        "mismatch",
        "timeout",
        "unavailable",
        "verified_success",
        "verified_failure",
        "duplicate",
        "fallback",
        "declined",
        "escalated",
        "processing",
        "gap",
        "denied",
        "unrelated",
        "unsupported",
        "review",
        "model_failure",
        "rate_limit",
        "retry",
        "hit",
        "miss",
        "invalid_output",
        "repair",
        "budget",
    ]
)
_ID = re.compile("[0-9a-f]{32}")


def _opaque(value):
    return type(value) is str and bool(_ID.fullmatch(value)) and value != "0" * 32


@dataclass(frozen=True, slots=True)
class Event:
    trace_id: str
    step_id: str
    parent_id: str | None
    attempt: int
    stage: str
    result: str
    reason: str
    elapsed_us: int | None
    version: int = 1

    def __post_init__(self):
        if (
            type(self.version) is not int
            or self.version != 1
            or not _opaque(self.trace_id)
            or not _opaque(self.step_id)
            or self.parent_id is not None
            and not _opaque(self.parent_id)
            or self.parent_id == self.step_id
            or type(self.attempt) is not int
            or not 1 <= self.attempt <= 65535
            or type(self.stage) is not str
            or self.stage not in _STAGES
            or type(self.result) is not str
            or self.result not in _RESULTS
            or type(self.reason) is not str
            or self.reason not in _REASONS
            or self.elapsed_us is not None
            and (type(self.elapsed_us) is not int or not 0 <= self.elapsed_us < 2**63)
        ):
            raise ValueError("Invalid diagnostic fields")


class Collector:
    """Drop on contention or saturation. Reading and reporting are outside the caller."""

    def __init__(self, capacity=256):
        if type(capacity) is not int or not 0 <= capacity <= 4096:
            raise ValueError("Invalid diagnostic capacity")
        self.capacity = capacity
        self._events = []
        self._links = {}
        self._lock = Lock()
        # Separate lock so drops can be counted while _lock is held or contended.
        self._drop_lock = Lock()
        self._dropped = 0
        self.closed = False

    @property
    def events(self):
        with self._lock:
            return tuple(self._events)

    @property
    def dropped(self):
        with self._drop_lock:
            return self._dropped

    def _drop(self):
        with self._drop_lock:
            self._dropped += 1

    def _append(self, event, key=None):
        """Buffer a validated event (``None`` means rejected) and maintain its link.

        Only a buffered ``wait`` keeps a continuation for ``key``; any other outcome,
        including a rejected or dropped event, removes the stale link.
        """
        if not self._lock.acquire(False):
            self._drop()
            return
        try:
            if self.closed:
                self._drop()
                return
            stored = event is not None and len(self._events) < self.capacity
            if stored:
                self._events.append(event)
            else:
                self._drop()
            if key is None:
                return
            room = key in self._links or len(self._links) < self.capacity
            if stored and event.result == "wait" and room:
                self._links[key] = (event.trace_id, event.step_id)
                return
            self._links.pop(key, None)
        finally:
            self._lock.release()

    def continuation(self, tenant_id, run_id):
        """Return the stored ``(trace_id, step_id)`` or None.

        Never blocks: lock contention is "observation lost", so the caller still
        emits ``resume/unknown/gap`` exactly as for a missing link.
        """
        if not self._lock.acquire(False):
            return None
        try:
            if self.closed:
                return None
            return self._links.get((tenant_id, run_id))
        finally:
            self._lock.release()

    def bind(self, tenant_id, run_id, pair):
        """Trusted test setup only. No linkage enters from a request or checkpoint thread."""
        if not (
            isinstance(tenant_id, UUID)
            and isinstance(run_id, UUID)
            and type(pair) is tuple
            and len(pair) == 2
            and all(_opaque(i) for i in pair)
            and pair[0] != pair[1]
        ):
            raise ValueError("Invalid synthetic continuation")
        key = (tenant_id, run_id)
        with self._lock:
            if self.closed or (key not in self._links and len(self._links) >= self.capacity):
                raise ValueError("Invalid synthetic continuation")
            self._links[key] = pair

    def _close(self):
        with self._lock:
            self.closed = True
            self._links.clear()


_current: ContextVar[Collector | None] = ContextVar("diagnostic_capture", default=None)
_parent = ContextVar("diagnostic_parent", default=None)


@contextmanager
def capture(capacity=256):
    collector = Collector(capacity)
    token = _current.set(collector)
    parent = _parent.set(None)
    try:
        yield collector
    finally:
        collector._close()
        _parent.reset(parent)
        _current.reset(token)


def _active():
    """The usable collector, or None. Any failure reading it means disabled."""
    try:
        collector = _current.get()
        if isinstance(collector, Collector) and collector.closed is False:
            return collector
    except Exception:
        pass
    return None


def _drop(collector):
    with suppress(Exception):
        collector._drop()


def enabled():
    return _active() is not None


class _Step:
    __slots__ = ("result", "reason")

    def __init__(self):
        self.result = None
        self.reason = None

    def finish(self, result="ok", reason="none"):
        self.result = result
        self.reason = reason


class _Disabled:
    __slots__ = ()

    def __enter__(self):
        return self

    def finish(self, result="ok", reason="none"):
        pass

    def __exit__(self, *_):
        pass


_OFF = _Disabled()


def _emit(collector, ids, attempt, stage, result, reason, elapsed_us, key=None):
    try:
        event = Event(*ids, attempt, stage, result, reason, elapsed_us)
    except Exception:
        event = None
    try:
        collector._append(event, key)
    except Exception:
        _drop(collector)


def _ids(parent):
    return (parent[0] if parent else token_hex(16), token_hex(16), parent[1] if parent else None)


def mark(stage, result="ok", reason="none", attempt=1, *, elapsed_us=None):
    collector = _active()
    if collector is None:
        return
    try:
        _emit(collector, _ids(_parent.get()), attempt, stage, result, reason, elapsed_us)
    except Exception:
        _drop(collector)


@contextmanager
def _span(collector, stage, attempt, *, fresh=False, key=None, resume=False):
    try:
        parent = None if fresh else _parent.get()
        if resume:
            parent = collector.continuation(*key)
            if not (type(parent) is tuple and len(parent) == 2):
                parent = None
        ids = _ids(parent)
        step = _Step()
        start = monotonic_ns()
        token = _parent.set(ids[:2])
    except Exception:
        _drop(collector)
        yield _OFF
        return
    try:
        if resume and not parent:
            mark("resume", "unknown", "gap")
        yield step
    except BaseException:
        if step.result is None:
            step.finish("error", "internal")
        raise
    finally:
        with suppress(Exception):
            _parent.reset(token)
        if step.result is None:
            step.finish()
        try:
            elapsed = (monotonic_ns() - start) // 1000
            _emit(collector, ids, attempt, stage, step.result, step.reason, elapsed, key)
        except Exception:
            _drop(collector)


def span(stage, attempt=1):
    collector = _active()
    if collector is None:
        return _OFF
    try:
        return _span(collector, stage, attempt)
    except Exception:
        _drop(collector)
        return _OFF


def segment():
    collector = _active()
    if collector is None:
        return _OFF
    try:
        return _span(collector, "request", 1, fresh=True)
    except Exception:
        _drop(collector)
        return _OFF


def workflow(tenant_id, run_id, *, resume=False, attempt=1):
    collector = _active()
    if collector is None:
        return _OFF
    if not isinstance(tenant_id, UUID) or not isinstance(run_id, UUID):
        _drop(collector)
        return _OFF
    try:
        return _span(
            collector, "workflow", attempt, fresh=True, key=(tenant_id, run_id), resume=resume
        )
    except Exception:
        _drop(collector)
        return _OFF


def detached(fn):
    """Wrap ``fn`` so it runs with no diagnostic parent (for background tasks).

    Starlette copies the request context into background tasks; a detached task can
    only start a trace through segment() or workflow(), never link to a request step.
    ``fn`` runs in a copy of the current context, so the caller's parent is untouched
    afterwards. If the copy cannot be prepared, ``fn`` runs in an empty context
    (diagnostics disabled) rather than raising.
    """

    @wraps(fn)
    def run(*args, **kwargs):
        try:
            context = copy_context()
            context.run(_parent.set, None)
        except Exception:
            context = Context()
        return context.run(fn, *args, **kwargs)

    return run
