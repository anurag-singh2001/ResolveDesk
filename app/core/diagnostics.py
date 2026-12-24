"""Opt-in, process-local diagnostics for synthetic tests only.

No environment toggle, network sink, background worker, or business-state writes.
Only the test coordinator may install a collector. Context is scoped to a task.
"""

import re
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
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
        self.dropped = 0
        self.closed = False

    @property
    def events(self):
        with self._lock:
            return tuple(self._events)

    def _append(self, event, key=None):
        if not self._lock.acquire(False):
            self.dropped += 1
            return
        try:
            if self.closed or len(self._events) >= self.capacity:
                self.dropped += 1
                return
            self._events.append(event)
            if key is not None and event.result == "wait":
                self._links[key] = (event.trace_id, event.step_id)
        finally:
            self._lock.release()

    def continuation(self, tenant_id, run_id):
        if not self._lock.acquire(False):
            return None
        try:
            return self._links.get((tenant_id, run_id))
        finally:
            self._lock.release()

    def bind(self, tenant_id, run_id, pair):
        """Trusted test setup only. No linkage enters from a request or checkpoint thread."""
        if not (
            isinstance(tenant_id, UUID)
            and isinstance(run_id, UUID)
            and len(pair) == 2
            and all(_opaque(i) for i in pair)
            and len(self._links) < self.capacity
            and not self.closed
        ):
            raise ValueError("Invalid synthetic continuation")
        self._links[(tenant_id, run_id)] = tuple(pair)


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
        collector.closed = True
        collector._links.clear()
        _parent.reset(parent)
        _current.reset(token)


def enabled():
    collector = _current.get()
    return collector is not None and not collector.closed


class _Step:
    __slots__ = ("result", "reason")

    def __init__(self):
        self.result = None
        self.reason = None

    def finish(self, result="ok", reason="none"):
        self.result = result
        self.reason = reason


class _Disabled:
    def __enter__(self):
        return self

    def finish(self, result="ok", reason="none"):
        pass

    def __exit__(self, *_):
        pass


_OFF = _Disabled()


def _emit(collector, ids, attempt, stage, result, reason, elapsed_us, key=None):
    try:
        collector._append(Event(*ids, attempt, stage, result, reason, elapsed_us), key)
    except Exception:
        collector.dropped += 1


def _ids(parent):
    return (parent[0] if parent else token_hex(16), token_hex(16), parent[1] if parent else None)


def mark(stage, result="ok", reason="none", attempt=1, *, elapsed_us=None):
    if enabled():
        collector = _current.get()
        try:
            _emit(collector, _ids(_parent.get()), attempt, stage, result, reason, elapsed_us)
        except Exception:
            collector.dropped += 1


@contextmanager
def _span(stage, attempt, *, fresh=False, key=None, resume=False):
    collector = _current.get()
    try:
        parent = None if fresh else _parent.get()
        if resume:
            parent = collector.continuation(*key)
        ids = _ids(parent)
        step = _Step()
        start = monotonic_ns()
        token = _parent.set(ids[:2])
    except Exception:
        collector.dropped += 1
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
        _parent.reset(token)
        if step.result is None:
            step.finish()
        with suppress(Exception):
            _emit(
                collector,
                ids,
                attempt,
                stage,
                step.result,
                step.reason,
                (monotonic_ns() - start) // 1000,
                key,
            )


def span(stage, attempt=1):
    return _span(stage, attempt) if enabled() else _OFF


def segment():
    return _span("request", 1, fresh=True) if enabled() else _OFF


def workflow(tenant_id, run_id, *, resume=False, attempt=1):
    if not enabled():
        return _OFF
    if not isinstance(tenant_id, UUID) or not isinstance(run_id, UUID):
        _current.get().dropped += 1
        return _OFF
    return _span("workflow", attempt, fresh=True, key=(tenant_id, run_id), resume=resume)
