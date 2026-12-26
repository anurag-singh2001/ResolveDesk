"""S22.2a: every provider request has a wall-clock timeout, and a timeout is a provider failure
(fallback, then ProviderFailed -> ai_unavailable). Fake chat models only: no network, no DB."""

import json
import time

import httpx
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.llm.providers import (
    LLMClient,
    ProviderFailed,
    RunBudget,
    Target,
    get_chat_model,
    is_rate_limit,
)

VALID = json.dumps({"answer": "ok"})
MSGS = [("human", "Where is my order?")]


class Answer(BaseModel):
    answer: str


class TimingOut(BaseChatModel):
    """Waits briefly, then raises the given timeout, as an SDK does when its limit expires."""

    exc: Exception
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "timing-out"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        time.sleep(0.01)
        raise self.exc


class Replying(BaseChatModel):
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "replying"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        msg = AIMessage(
            content=VALID,
            usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


TIMEOUTS = [
    TimeoutError("timed out"),
    httpx.ReadTimeout("The read operation timed out"),
    httpx.ConnectTimeout("timed out"),
]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        gemini_api_key="x",
        groq_api_key="x",
        llm_retry_attempts=2,
        llm_request_timeout_seconds=7,
    )


def _client(settings, primary, fallback):
    sleeps: list[float] = []
    c = LLMClient(
        Target("p", "p-model", primary),
        Target("f", "f-model", fallback),
        budget=RunBudget.from_settings(settings),
        settings=settings,
        sleep=sleeps.append,
    )
    return c, sleeps


def test_default_timeout_is_bounded():
    assert Settings(_env_file=None, app_env="test").llm_request_timeout_seconds == 60
    for bad in (0, -1, 301):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, app_env="test", llm_request_timeout_seconds=bad)


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_every_provider_client_gets_the_timeout(settings, role):
    # Constructors make no network call.
    assert get_chat_model(role, "gemini", settings).timeout == 7
    assert get_chat_model(role, "groq", settings).request_timeout == 7
    ollama = get_chat_model(role, "ollama", settings)
    assert ollama.client_kwargs["timeout"] == 7
    # langchain-ollama 1.1.0 / ollama 0.6.3 (uv.lock) pass client_kwargs to the httpx client.
    assert ollama._client._client.timeout == httpx.Timeout(7)


def test_timeout_does_not_change_temperature_default(settings):
    # S22.2a leaves the Gemini temperature/thinking defaults to the owner (S22.2c knobs).
    assert get_chat_model("main", "gemini", settings).temperature == settings.gemini_temperature


@pytest.mark.parametrize("exc", TIMEOUTS, ids=lambda e: type(e).__name__)
def test_a_timeout_is_not_a_rate_limit(exc):
    assert not is_rate_limit(exc)


@pytest.mark.parametrize("exc", TIMEOUTS, ids=lambda e: type(e).__name__)
def test_primary_timeout_falls_back_without_retries(settings, exc):
    primary, fallback = TimingOut(exc=exc), Replying()
    c, sleeps = _client(settings, primary, fallback)

    assert c.invoke_structured(MSGS, Answer).answer == "ok"
    assert primary.calls == 1 and fallback.calls == 1 and sleeps == []
    b = c.budget
    # Budget accounting is unchanged: one logical call, two provider requests, one fallback,
    # tokens from the reply only.
    assert (b.calls, b.provider_requests, b.retries, b.fallbacks) == (1, 2, 0, 1)
    assert (b.input_tokens, b.output_tokens) == (10, 5)
    usage = {u["provider"]: u for u in b.take_usage()}
    assert usage["p"]["error_class"] == type(exc).__name__ and usage["p"]["failures"] == 1
    assert usage["f"]["fallback"] is True and usage["f"]["failures"] == 0


def test_both_providers_timing_out_raise_provider_failed(settings):
    from app.engine.graph import AI_UNAVAILABLE, TRANSIENT_LLM_ERRORS

    c, sleeps = _client(
        settings,
        TimingOut(exc=httpx.ReadTimeout("secret-request-id timed out")),
        TimingOut(exc=TimeoutError("timed out")),
    )
    with pytest.raises(ProviderFailed) as err:
        c.invoke(MSGS)
    assert str(err.value) == "p:ReadTimeout, f:TimeoutError"  # class names only
    assert sleeps == [] and c.budget.provider_requests == 2 and c.budget.calls == 1
    # _guarded escalates a ProviderFailed with the same ai_unavailable code as before.
    assert "ProviderFailed" in TRANSIENT_LLM_ERRORS and AI_UNAVAILABLE == "ai_unavailable"


def test_both_timing_out_escalate_through_guarded_with_ai_unavailable(settings, monkeypatch):
    """The real escalation path: _guarded around an LLMClient call where both providers time
    out. DB helpers are replaced by recorders; no database."""
    from app.engine import graph

    finished: list[dict] = []
    monkeypatch.setattr(graph, "_has_execution", lambda deps, base: False)
    monkeypatch.setattr(
        graph, "_finish",
        lambda deps, state, status, reason, code="", **kw: finished.append(
            {"status": status, "reason": reason, "code": code}
        ),
    )  # fmt: skip
    c, _ = _client(
        settings, TimingOut(exc=httpx.ReadTimeout("x")), TimingOut(exc=TimeoutError("x"))
    )
    base = {"run_id": "r", "case_id": "c", "tenant_id": "t"}

    final, pending = graph._guarded(None, base, lambda: c.invoke(MSGS))

    assert pending is False and final["outcome"] == "escalated"
    assert finished == [
        {"status": "escalated", "reason": "LLM: ProviderFailed", "code": "ai_unavailable"}
    ]


class Script(BaseChatModel):
    """Raises the scripted errors in order, then replies."""

    errors: list[Exception] = []
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "script"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        msg = AIMessage(
            content=VALID,
            usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


class Status429(Exception):
    status_code = 429


def test_usage_is_counted_once_per_request_across_retry_timeout_and_fallback(settings):
    # Primary: a 429 (retried), then a timeout (not retried) -> fallback replies.
    primary = Script(errors=[Status429("slow down"), TimeoutError("timed out")])
    fallback = Script()
    c, sleeps = _client(settings, primary, fallback)

    assert c.invoke_structured(MSGS, Answer).answer == "ok"
    b = c.budget
    assert (primary.calls, fallback.calls, len(sleeps)) == (2, 1, 1)
    assert (b.calls, b.provider_requests, b.retries, b.fallbacks) == (1, 3, 1, 1)
    assert (b.input_tokens, b.output_tokens) == (10, 5)  # the one reply, counted once
    usage = {u["provider"]: u for u in b.take_usage()}
    assert (usage["p"]["calls"], usage["p"]["failures"]) == (2, 2)
    assert (usage["f"]["calls"], usage["f"]["failures"]) == (1, 0)
    assert sum(u["calls"] for u in usage.values()) == b.provider_requests


# Worst case wall time of ONE logical call (documented bound). A timeout is never retried;
# only 429s are, and a 429 may itself arrive just before the timeout. So per provider:
# (retries + 1) requests of at most `timeout` each, plus the backoff sleeps between them
# (each capped at llm_retry_max_seconds); times the number of providers (primary + fallback).
PROVIDERS = 2


def worst_case_seconds(s: Settings) -> float:
    backoff = sum(
        min(s.llm_retry_base_seconds * 2**a, s.llm_retry_max_seconds)
        for a in range(s.llm_retry_attempts)
    )
    per_provider = s.llm_request_timeout_seconds * (s.llm_retry_attempts + 1) + backoff
    return per_provider * PROVIDERS


def _field_max(name: str) -> float:
    meta = Settings.model_fields[name].metadata
    return next(m.le for m in meta if getattr(m, "le", None) is not None)


def test_worst_case_bound_at_the_config_maxima():
    maxima = Settings(
        _env_file=None,
        app_env="test",
        llm_request_timeout_seconds=_field_max("llm_request_timeout_seconds"),
        llm_retry_attempts=_field_max("llm_retry_attempts"),
        llm_retry_base_seconds=1000,  # any base: each sleep is capped by the max below
        llm_retry_max_seconds=_field_max("llm_retry_max_seconds"),
    )
    assert (maxima.llm_request_timeout_seconds, maxima.llm_retry_attempts) == (300, 3)
    assert maxima.llm_retry_max_seconds == 60
    # 2 x (300 s x 4 + 3 x 60 s) = 2760 s (46 min) per logical call at the maxima.
    assert worst_case_seconds(maxima) == 2760
    defaults = Settings(_env_file=None, app_env="test")
    # 2 x (60 s x 4 + 1 + 2 + 4) = 494 s at the defaults.
    assert worst_case_seconds(defaults) == 494
    for over in (
        {"llm_retry_attempts": 4},
        {"llm_retry_max_seconds": 61},
        {"llm_request_timeout_seconds": 301},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, app_env="test", **over)


def test_client_never_sends_more_requests_or_sleeps_than_the_bound_assumes():
    s = Settings(
        _env_file=None, app_env="test", llm_retry_attempts=3, llm_retry_base_seconds=1000,
        llm_retry_max_seconds=60, llm_max_provider_requests_per_run=24,
    )  # fmt: skip
    primary = Script(errors=[Status429("rate limit")] * 10)
    fallback = Script(errors=[Status429("rate limit")] * 10)
    c, sleeps = _client(s, primary, fallback)

    with pytest.raises(Exception, match="rate limited"):
        c.invoke(MSGS)
    n = s.llm_retry_attempts + 1
    assert (primary.calls, fallback.calls) == (n, n)
    assert c.budget.provider_requests == n * PROVIDERS
    assert len(sleeps) == s.llm_retry_attempts * PROVIDERS
    assert all(x <= s.llm_retry_max_seconds for x in sleeps)
