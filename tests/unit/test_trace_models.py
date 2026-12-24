"""Model-call diagnostics with a stubbed chat.invoke: no network, no DB.

Each path (cache hit, retry, fallback, failure, repair) must be distinguishable, and the
budget counters must match exactly whether capture is on or off.
"""

import json
import threading
from contextlib import suppress

from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.config import Settings
from app.core import diagnostics
from app.llm.providers import (
    LLMClient,
    ProviderFailed,
    RateLimited,
    ResponseCache,
    RunBudget,
    StructuredOutputError,
    Target,
)

MSGS = [("human", "My order arrived late.")]


class Verdict(BaseModel):
    category: str


VALID = json.dumps({"category": "late_delivery"})


class RateLimit(Exception):
    status_code = 429


class ServerDown(Exception):
    pass


class Chat:
    """Stub chat model: plays a script of exceptions or reply texts."""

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


def settings():
    return Settings(
        _env_file=None,
        app_env="test",
        llm_retry_attempts=1,
        llm_retry_base_seconds=0.0,
        llm_retry_max_seconds=0.0,
        llm_max_calls_per_run=8,
        llm_max_provider_requests_per_run=8,
    )


def client(primary, fallback=None, cache=None):
    return LLMClient(
        Target("primary", "p-model", primary),
        Target("backup", "b-model", fallback) if fallback else None,
        budget=RunBudget(max_calls=8, max_provider_requests=8),
        settings=settings(),
        cache=cache,
        sleep=lambda _: None,
    )


def shape(events):
    return [(e.stage, e.result, e.reason, e.attempt) for e in events]


def run(build, call, capture):
    """Outcome, budget snapshot, usage rows (minus wall-clock latency) and events."""
    llm = build()
    events = ()
    try:
        if capture:
            with diagnostics.capture() as collector:
                try:
                    outcome = call(llm)
                finally:
                    events = collector.events
        else:
            outcome = call(llm)
    except Exception as exc:  # compare failures by type only
        outcome = type(exc)
    usage = [{k: v for k, v in row.items() if k != "latency_ms"} for row in llm.budget.take_usage()]
    if isinstance(outcome, AIMessage):
        outcome = outcome.content
    return outcome, llm.budget.snapshot(), usage, events


def compare(build, call):
    off = run(build, call, capture=False)
    on = run(build, call, capture=True)
    assert on[:3] == off[:3], "capture changed the result or the usage accounting"
    assert off[3] == ()
    return on


def plain(llm):
    return llm.invoke(MSGS)


def test_first_try_success():
    outcome, budget, _, events = compare(lambda: client(Chat("hi")), plain)
    assert outcome == "hi" and budget["provider_requests"] == 1
    assert shape(events) == [("provider", "ok", "none", 1), ("model", "ok", "none", 1)]
    provider, model = events
    assert provider.parent_id == model.step_id and provider.trace_id == model.trace_id


def test_cache_hit_has_no_provider_span(tmp_path):
    cache = ResponseCache(tmp_path)
    warm = client(Chat("cached"), cache=cache)
    assert warm.invoke(MSGS).content == "cached"
    outcome, budget, usage, events = compare(lambda: client(Chat(), cache=cache), plain)
    assert outcome == "cached" and budget["cache_hits"] == 1 and budget["provider_requests"] == 0
    assert usage == []
    assert shape(events) == [("cache", "ok", "hit", 1), ("model", "ok", "none", 1)]


def test_cache_miss_is_marked(tmp_path):
    with diagnostics.capture() as collector:
        client(Chat("fresh"), cache=ResponseCache(tmp_path)).invoke(MSGS)
    assert shape(collector.events) == [
        ("cache", "ok", "miss", 1),
        ("provider", "ok", "none", 1),
        ("model", "ok", "none", 1),
    ]


def test_rate_limit_retry_then_success():
    outcome, budget, usage, events = compare(lambda: client(Chat(RateLimit(), "ok")), plain)
    assert outcome == "ok" and budget["retries"] == 1 and budget["provider_requests"] == 2
    assert budget["input_tokens"] == 7 and usage[0]["calls"] == 2 and usage[0]["failures"] == 1
    assert shape(events) == [
        ("provider", "error", "rate_limit", 1),
        ("provider", "ok", "retry", 2),
        ("model", "ok", "none", 1),
    ]


def test_fallback_after_primary_failure():
    outcome, budget, usage, events = compare(
        lambda: client(Chat(ServerDown()), Chat("from backup")), plain
    )
    assert outcome == "from backup" and budget["fallbacks"] == 1
    assert [row["fallback"] for row in usage] == [False, True]
    assert shape(events) == [
        ("provider", "error", "model_failure", 1),
        ("provider", "skipped", "fallback", 1),
        ("provider", "ok", "none", 1),
        ("model", "ok", "none", 1),
    ]


def test_total_failure():
    outcome, budget, _, events = compare(
        lambda: client(Chat(ServerDown()), Chat(ServerDown())), plain
    )
    assert outcome is ProviderFailed and budget["provider_requests"] == 2
    assert shape(events)[-1] == ("model", "error", "model_failure", 1)
    assert ("provider", "skipped", "fallback", 1) in shape(events)


def test_all_rate_limited():
    outcome, budget, _, events = compare(lambda: client(Chat(RateLimit(), RateLimit())), plain)
    assert outcome is RateLimited and budget["retries"] == 1
    assert shape(events) == [
        ("provider", "error", "rate_limit", 1),
        ("provider", "error", "rate_limit", 2),
        ("model", "error", "rate_limit", 1),
    ]


def structured(llm):
    return llm.invoke_structured(MSGS, Verdict)


def test_structured_first_try():
    outcome, budget, _, events = compare(lambda: client(Chat(VALID)), structured)
    assert outcome == Verdict(category="late_delivery") and budget["repairs"] == 0
    assert shape(events)[-1] == ("structure", "ok", "none", 1)


def test_structured_repair_path():
    outcome, budget, _, events = compare(lambda: client(Chat("not json", VALID)), structured)
    assert outcome == Verdict(category="late_delivery")
    assert budget["repairs"] == 1 and budget["calls"] == 2
    assert shape(events) == [
        ("provider", "ok", "none", 1),
        ("model", "ok", "none", 1),
        ("structure", "error", "invalid_output", 1),
        ("provider", "ok", "none", 1),
        ("model", "ok", "none", 1),
        ("structure", "ok", "repair", 2),
    ]


def test_structured_repair_fails():
    outcome, budget, _, events = compare(lambda: client(Chat("bad", "worse")), structured)
    assert outcome is StructuredOutputError and budget["repairs"] == 1
    assert shape(events)[-1] == ("structure", "error", "invalid_output", 2)


def test_budget_exhaustion_is_marked():
    def twice(llm):
        llm.invoke(MSGS)
        return llm.invoke(MSGS)

    def build():
        llm = client(Chat("a", "b"))
        llm.budget = RunBudget(max_calls=1, max_provider_requests=8)
        return llm

    outcome, budget, _, events = compare(build, twice)
    assert outcome.__name__ == "BudgetExceeded" and budget["calls"] == 1
    assert shape(events)[-1] == ("model", "error", "budget", 1)


def test_concurrent_calls_keep_their_own_events():
    gate = threading.Barrier(2)
    seen = {}

    def work(name, chat):
        llm = client(chat)
        with diagnostics.capture() as collector:
            gate.wait()
            for _ in range(5):
                with suppress(ProviderFailed):
                    llm.invoke(MSGS)
        seen[name] = collector.events

    threads = [
        threading.Thread(target=work, args=("ok", Chat(*["fine"] * 5))),
        threading.Thread(target=work, args=("bad", Chat(*[ServerDown()] * 5))),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert shape(seen["ok"]) == [("provider", "ok", "none", 1), ("model", "ok", "none", 1)] * 5
    assert (
        shape(seen["bad"])
        == [
            ("provider", "error", "model_failure", 1),
            ("model", "error", "model_failure", 1),
        ]
        * 5
    )
    assert not {e.trace_id for e in seen["ok"]} & {e.trace_id for e in seen["bad"]}
