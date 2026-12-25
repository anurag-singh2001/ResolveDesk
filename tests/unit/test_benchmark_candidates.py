"""Sprint 21 benchmark candidates: settings overrides, fallback and cache off, and the guards
that turn a missing key, a paid model or an unapproved Ollama target into Not run. No network."""

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from pydantic import SecretStr

from app.config import Settings
from app.llm import providers
from evals.benchmark import candidates
from evals.benchmark.candidates import APPROVED_OLLAMA_TARGETS, OLLAMA_TARGET_ENV


def settings(**kw) -> Settings:
    # Pinned so a developer's shell environment cannot change the outcome.
    base = {
        "app_env": "test",
        "gemini_api_key": None,
        "groq_api_key": None,
        "llm_cache": False,
        "llm_prices_paise_per_million": {},
    }
    return Settings(_env_file=None, **(base | kw))


KEYS = {"gemini_api_key": SecretStr("g-test"), "groq_api_key": SecretStr("q-test")}


@pytest.fixture
def no_network(monkeypatch):
    """Chat models are built through the real factory path but never sent anything."""
    built = []

    def fake(role, provider=None, s=None, **kw):
        built.append((role, provider))
        return FakeListChatModel(responses=["{}"])

    monkeypatch.setattr(providers, "get_chat_model", fake)
    return built


@pytest.mark.parametrize("role", ["main", "classifier"])
@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_overrides_turn_fallback_and_cache_off(role, provider, no_network):
    base = settings(llm_cache=True, llm_fallback_provider="groq", **KEYS)
    model = sorted(candidates.FREE_TIER_MODELS[provider])[0]
    candidate, reason = candidates.resolve(base, role, provider, model, env={})
    assert reason is None and candidate.mode == "live" and candidate.target == "local"
    s = candidate.settings
    assert s.llm_cache is False and s.llm_fallback_provider == provider
    assert providers.model_name(role, provider, s) == model
    client = candidate.client(providers.RunBudget(8), task=None)
    # One target only: the fallback is the same provider and model, so for_role builds none.
    assert [(t.provider, t.model) for t in client.targets] == [(provider, model)]
    assert client.cache is None
    assert base.llm_cache is True  # model_copy: the base settings are untouched


def test_missing_key_is_not_configured():
    candidate, reason = candidates.resolve(settings(), "classifier", "groq", env={})
    assert reason == "provider_not_configured"
    assert candidate.model == "openai/gpt-oss-20b"


def test_model_off_the_free_tier_list_is_no_paid_budget(no_network):
    _, reason = candidates.resolve(settings(**KEYS), "main", "gemini", "gemini-9-pro", env={})
    assert reason == "no_paid_budget"
    assert no_network == []  # decided before any client is built


def test_priced_model_is_no_paid_budget(no_network):
    s = settings(llm_prices_paise_per_million={"groq/openai/gpt-oss-20b": (0, 5)}, **KEYS)
    _, reason = candidates.resolve(s, "classifier", "groq", "openai/gpt-oss-20b", env={})
    assert reason == "no_paid_budget"


def test_zero_priced_free_model_may_run(no_network):
    s = settings(llm_prices_paise_per_million={"groq/openai/gpt-oss-20b": (0, 0)}, **KEYS)
    assert candidates.resolve(s, "classifier", "groq", env={})[1] is None


def test_ollama_needs_an_approved_target():
    probed = []
    candidate, reason = candidates.resolve(
        settings(), "main", "ollama", env={}, probe=lambda *a: probed.append(a) or True
    )
    assert reason == "isolated_target_not_approved" and candidate.target == "isolated:unapproved"
    env = {OLLAMA_TARGET_ENV: "http://demo.example:11434"}
    assert candidates.resolve(settings(), "main", "ollama", env=env)[1] == (
        "isolated_target_not_approved"
    )
    assert probed == []  # an unapproved target is never contacted


def test_ollama_unreachable_is_local_model_unavailable():
    env = {OLLAMA_TARGET_ENV: APPROVED_OLLAMA_TARGETS["local"]}
    candidate, reason = candidates.resolve(
        settings(), "main", "ollama", "qwen2.5:3b", env=env, probe=lambda url, model: False
    )
    assert reason == "local_model_unavailable" and candidate.target == "isolated:local"


def test_ollama_approved_and_reachable_uses_that_url():
    env = {OLLAMA_TARGET_ENV: APPROVED_OLLAMA_TARGETS["loopback"] + "/"}
    seen = []
    candidate, reason = candidates.resolve(
        settings(), "classifier", "ollama", "qwen2.5:3b", env=env,
        probe=lambda url, model: seen.append((url, model)) or True,
    )  # fmt: skip
    assert reason is None and candidate.target == "isolated:loopback"
    assert candidate.settings.ollama_base_url == APPROVED_OLLAMA_TARGETS["loopback"]
    assert candidate.settings.llm_classifier_provider == "ollama"
    assert seen == [(APPROVED_OLLAMA_TARGETS["loopback"], "qwen2.5:3b")]


def test_ollama_probe_failure_is_false():
    assert candidates.ollama_reachable("http://127.0.0.1:9", "m", timeout=0.2) is False


def test_price_table_version_matches_sprint_20():
    from app.api.routes_platform_quality import price_table_version

    s = settings(llm_prices_paise_per_million={"a/b": (1, 2), "c/d": (0, 0)})
    assert candidates.price_table_version(s) == price_table_version(s)
    assert candidates.price_table_version(settings()) is None


def test_unknown_provider_and_stub_model_are_refused():
    with pytest.raises(ValueError):
        candidates.resolve(settings(), "main", "openai", env={})
    with pytest.raises(ValueError):
        candidates.stub(settings(), "main", "stub-v9")


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_a_paid_fallback_in_the_base_settings_is_overridden(role, no_network):
    # The base points the fallback at another provider with a paid model; the candidate must
    # replace it with its own free primary so no request can reach the paid model.
    base = settings(
        llm_fallback_provider="gemini",
        llm_main_model_gemini="gemini-9-pro",
        llm_classifier_model_gemini="gemini-9-pro",
        llm_prices_paise_per_million={"gemini/gemini-9-pro": (500, 1500)},
        **KEYS,
    )
    candidate, reason = candidates.resolve(base, role, "groq", env={})
    assert reason is None
    assert candidate.settings.llm_fallback_provider == "groq"
    client = candidate.client(providers.RunBudget(8), task=None)
    assert [t.provider for t in client.targets] == ["groq"]
    assert all(t.model != "gemini-9-pro" for t in client.targets)
    assert {p for _, p in no_network} == {"groq"}  # the paid model is never even built
