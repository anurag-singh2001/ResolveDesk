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
    assert get_chat_model(role, "ollama", settings).client_kwargs["timeout"] == 7


def test_timeout_does_not_change_temperature_default(settings):
    # S22.2a leaves the Gemini temperature/thinking defaults to the owner.
    assert get_chat_model("main", "gemini", settings).temperature == settings.llm_temperature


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
