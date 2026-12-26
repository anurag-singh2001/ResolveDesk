"""S22.8: OpenRouter is a benchmark-only provider. The factory builds it only on the benchmark
candidates path; every app role refuses it. Free ":free" allowlist, missing key and non-free ids
become Not run reasons. No network: chat models are built, never invoked."""

import json

import httpx2
import openai
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.core import benchmark_results
from app.llm import providers
from app.llm.providers import (
    OPENROUTER_BASE_URL,
    BenchmarkOnlyProvider,
    LLMClient,
    MissingAPIKey,
    get_chat_model,
)
from evals.benchmark import __main__ as cli
from evals.benchmark import candidates, labels, runner

KEY = "or-test-key-not-real"
SHORTLIST = {
    "z-ai/glm-5.3:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "prime-intellect/intellect-4:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "liquid/lfm-3-1.7b:free",
}


def settings(**kw) -> Settings:
    # Pinned so a developer's shell environment cannot change the outcome.
    base = {
        "app_env": "test",
        "gemini_api_key": None,
        "groq_api_key": None,
        "openrouter_api_key": None,
        "openrouter_http_referer": None,
        "openrouter_app_title": None,
        "llm_cache": False,
        "llm_request_timeout_seconds": 9,
        "llm_prices_paise_per_million": {},
    }
    return Settings(_env_file=None, **(base | kw))


def as_role_provider(s: Settings, role: str = "main") -> Settings:
    """Bypass validation the way `model_copy` does, to prove the factory check still holds."""
    field = "llm_provider" if role == "main" else "llm_classifier_provider"
    return s.model_copy(update={field: "openrouter", "llm_fallback_provider": "openrouter"})


# --- factory ---------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_benchmark_factory_builds_openrouter_client(role):
    s = settings(
        openrouter_api_key=SecretStr(KEY),
        openrouter_http_referer="https://example.test",
        openrouter_app_title="ResolveDesk benchmark",
    )
    chat = get_chat_model(role, "openrouter", s, benchmark=True)

    assert chat.openai_api_base == OPENROUTER_BASE_URL == "https://openrouter.ai/api/v1"
    assert str(chat.root_client.base_url).rstrip("/") == OPENROUTER_BASE_URL
    assert chat.default_headers == {
        "HTTP-Referer": "https://example.test",
        "X-Title": "ResolveDesk benchmark",
    }
    assert chat.model_name == getattr(s, f"llm_{role}_model_openrouter")
    assert chat.model_name.endswith(":free")
    assert chat.request_timeout == 9 and chat.max_retries == 0
    assert KEY not in repr(chat)


def test_openai_account_ids_from_env_are_not_sent(monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-from-env")
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-legacy-env")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-from-env")
    chat = get_chat_model("main", "openrouter", settings(openrouter_api_key=SecretStr(KEY)),
                          benchmark=True)  # fmt: skip
    assert chat.openai_organization is None
    for client in (chat.root_client, chat.root_async_client):
        assert client.organization is None and client.project is None
        headers = client.default_headers
        # The SDK sends a header only when its value is a string (None becomes Omit).
        assert not isinstance(headers.get("OpenAI-Organization"), str)
        assert not isinstance(headers.get("OpenAI-Project"), str)
        assert "env" not in repr(headers)


def test_attribution_headers_are_optional():
    s = settings(openrouter_api_key=SecretStr(KEY))
    assert not get_chat_model("main", "openrouter", s, benchmark=True).default_headers


def test_missing_key_names_env_var():
    with pytest.raises(MissingAPIKey, match="OPENROUTER_API_KEY"):
        get_chat_model("main", "openrouter", settings(), benchmark=True)


# --- production refusal ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "field", ["llm_provider", "llm_classifier_provider", "llm_fallback_provider"]
)
@pytest.mark.parametrize("value", ["openrouter", "OpenRouter", " openrouter "])
def test_settings_refuse_openrouter_for_every_role(field, value):
    with pytest.raises(ValidationError, match="benchmark-only"):
        settings(**{field: value})


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_app_roles_refuse_openrouter_even_when_validation_is_bypassed(role):
    s = as_role_provider(settings(openrouter_api_key=SecretStr(KEY)), role)
    with pytest.raises(BenchmarkOnlyProvider, match="benchmark-only"):
        get_chat_model(role, "openrouter", s)
    with pytest.raises(BenchmarkOnlyProvider):
        get_chat_model(role, settings=s)  # the role's configured provider
    with pytest.raises(BenchmarkOnlyProvider):
        LLMClient.for_role(role, settings=s)  # what agent_runner and the graph call


def test_openrouter_as_fallback_only_is_refused_too():
    s = settings(gemini_api_key=SecretStr("g-test"), openrouter_api_key=SecretStr(KEY))
    s = s.model_copy(update={"llm_fallback_provider": "openrouter"})
    with pytest.raises(BenchmarkOnlyProvider):
        LLMClient.for_role("main", settings=s)


def test_refused_before_the_key_check():
    # A missing key must not turn a production misconfiguration into a soft warning.
    s = as_role_provider(settings())
    with pytest.raises(BenchmarkOnlyProvider):
        LLMClient.for_role("main", settings=s)


def test_prod_refuses_openrouter_even_on_the_benchmark_path():
    s = settings(openrouter_api_key=SecretStr(KEY)).model_copy(update={"app_env": "prod"})
    with pytest.raises(BenchmarkOnlyProvider):
        get_chat_model("main", "openrouter", s, benchmark=True)


# --- benchmark candidates ----------------------------------------------------------------------


@pytest.fixture
def stub_chat(monkeypatch):
    """Record how the factory is called; hand back a stub model that sends nothing."""
    calls = []

    def fake(role, provider=None, s=None, *, benchmark=False):
        calls.append((role, provider, benchmark))
        return FakeListChatModel(responses=["{}"])

    monkeypatch.setattr(providers, "get_chat_model", fake)
    return calls


def test_free_tier_allowlist_is_exactly_the_shortlist():
    allowed = candidates.FREE_TIER_MODELS["openrouter"]
    assert allowed == SHORTLIST
    assert all(m.endswith(":free") for m in allowed)
    # Spread over upstream vendors (id prefix), so one rate-limited upstream is not all of them.
    assert len({m.split("/", 1)[0] for m in allowed}) >= 5
    assert "openrouter" in candidates.LIVE_PROVIDERS
    assert {"stub", *candidates.LIVE_PROVIDERS} == benchmark_results.PROVIDERS


@pytest.mark.parametrize("role", ["main", "classifier"])
@pytest.mark.parametrize("model", sorted(SHORTLIST))
def test_allowlisted_free_model_may_run_on_the_benchmark_path(role, model, stub_chat):
    s = settings(openrouter_api_key=SecretStr(KEY))
    candidate, reason = candidates.resolve(s, role, "openrouter", model, env={})
    assert reason is None and candidate.provider == "openrouter" and candidate.model == model
    client = candidate.client(providers.RunBudget(8), task=None)
    assert [(t.provider, t.model) for t in client.targets] == [("openrouter", model)]
    assert stub_chat and all(c == (role, "openrouter", True) for c in stub_chat)


def test_candidate_client_uses_the_real_factory_without_network():
    s = settings(openrouter_api_key=SecretStr(KEY))
    candidate, reason = candidates.resolve(s, "main", "openrouter", "z-ai/glm-5.3:free", env={})
    assert reason is None
    (target,) = candidate.client(providers.RunBudget(8), task=None).targets
    assert target.chat.openai_api_base == OPENROUTER_BASE_URL


def test_missing_key_is_provider_not_configured():
    candidate, reason = candidates.resolve(settings(), "main", "openrouter", env={})
    assert reason == "provider_not_configured"
    assert candidate.model == "z-ai/glm-5.3:free"  # the settings default


@pytest.mark.parametrize(
    "model",
    [
        "z-ai/glm-5.3",  # the paid variant of a shortlisted model
        "openai/gpt-4o",
        "particle-ai/particle-1:free",  # free but not shortlisted
        "openrouter/free",  # router: not reproducible
        "z-ai/glm-5.3:free:extended",
    ],
)
def test_non_allowlisted_or_non_free_id_is_no_paid_budget(model, stub_chat):
    s = settings(openrouter_api_key=SecretStr(KEY))
    _, reason = candidates.resolve(s, "main", "openrouter", model, env={})
    assert reason == "no_paid_budget"
    assert stub_chat == []  # decided before any client is built


def test_priced_free_id_is_no_paid_budget(stub_chat):
    prices = {"openrouter/z-ai/glm-5.3:free": (0, 1)}
    s = settings(openrouter_api_key=SecretStr(KEY), llm_prices_paise_per_million=prices)
    assert candidates.resolve(s, "main", "openrouter", "z-ai/glm-5.3:free", env={})[1] == (
        "no_paid_budget"
    )


class OpenRouter429Chat(BaseChatModel):
    """Answers `ok` valid classifier replies, then raises the SDK's own 429 error, the same
    exception type ChatOpenAI raises for an OpenRouter rate limit. Sends nothing."""

    ok: int = 2
    calls: list = []

    @property
    def _llm_type(self) -> str:
        return "openrouter-429-stub"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls.append(1)
        if len(self.calls) > self.ok:
            request = httpx2.Request("POST", f"{OPENROUTER_BASE_URL}/chat/completions")
            response = httpx2.Response(429, request=request)
            raise openai.RateLimitError("rate limited", response=response, body=None)
        content = json.dumps({"category": "status_question", "confidence": 0.8,
                              "needs_info": ["which order"]})  # fmt: skip
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


def test_openrouter_429_gives_a_partial_run(monkeypatch):
    chat = OpenRouter429Chat(ok=2, calls=[])
    monkeypatch.setattr(providers, "get_chat_model", lambda *a, **kw: chat)
    s = settings(openrouter_api_key=SecretStr(KEY), llm_retry_attempts=1,
                 llm_retry_base_seconds=0)  # fmt: skip
    candidate, reason = candidates.resolve(
        s, "classifier", "openrouter", "google/gemma-4-26b-a4b-it:free", env={}
    )
    assert reason is None
    m, rows = runner.run(candidate, labels.SMOKE, reason=reason)
    st = m["status"]
    assert (st["state"], st["reason"], st["variants_run"]) == ("partial", "rate_limited", 2)
    assert m["config"]["provider"] == "openrouter"
    assert m["config"]["model"] == "google/gemma-4-26b-a4b-it:free"
    assert len(chat.calls) == 4  # 2 answered + the refused request and its one retry, then stop
    assert sum(r["outcome"] == "rate_limited" for r in rows) == 1


def test_cli_accepts_openrouter_provider(capsys, tmp_path):
    # Live stays disabled here (no RESOLVEDESK_BENCHMARK_LIVE), so nothing is sent; reaching
    # that check proves argparse accepted the provider choice.
    code = cli.main(
        ["run", str(tmp_path), "--live", "--provider", "openrouter"], env={}, settings=settings()
    )
    assert code == 2 and "live disabled" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["run", str(tmp_path), "--live", "--provider", "openai"], env={})
