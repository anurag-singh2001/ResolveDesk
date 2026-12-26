"""S22.2c: Gemini temperature and thinking level are settings, so the benchmark can measure them.

Defaults must reproduce the pre-S22.2c Gemini client exactly. Stub and fake chat models only:
no network, no database, no tenant (the knobs are provider settings, not tenant data).
"""

import json
from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.core import benchmark_results as br
from app.llm import providers
from app.llm.providers import gemini_sampling_kwargs, get_chat_model
from evals.benchmark import candidates, compare, manifest
from evals.benchmark.__main__ import main

LEVELS = ("minimal", "low", "medium", "high")


def settings(**kw) -> Settings:
    base = {
        "app_env": "test",
        "gemini_api_key": SecretStr("g-test"),
        "groq_api_key": SecretStr("q-test"),
        "llm_cache": False,
        "llm_prices_paise_per_million": {},
        "llm_request_timeout_seconds": 7,
    }
    return Settings(_env_file=None, **(base | kw))


@pytest.fixture
def recorded(monkeypatch):
    """Replace ChatGoogleGenerativeAI with a recorder of its constructor kwargs."""
    import langchain_google_genai

    calls: list[dict] = []

    def fake(**kwargs):
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", fake)
    return calls


# --- the Gemini client ------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["main", "classifier"])
def test_defaults_send_exactly_the_pre_s22_2c_kwargs(recorded, role):
    s = settings()
    assert (s.gemini_temperature, s.gemini_thinking_level) == (0.0, "default")
    get_chat_model(role, "gemini", s)
    assert recorded == [
        {
            "model": providers.model_name(role, "gemini", s),
            "google_api_key": "g-test",
            "temperature": 0.0,
            "max_retries": 0,
            "timeout": 7,
        }
    ]


def test_unset_temperature_is_omitted_not_sent_as_none(recorded):
    get_chat_model("main", "gemini", settings(gemini_temperature=None))
    assert "temperature" not in recorded[0] and "thinking_level" not in recorded[0]


def test_unset_temperature_lets_the_library_apply_its_gemini_3_default():
    # The real constructor makes no network call. Absent temperature -> library default (None).
    chat = get_chat_model("main", "gemini", settings(gemini_temperature=None))
    assert chat.temperature is None
    assert get_chat_model("main", "gemini", settings()).temperature == 0.0


@pytest.mark.parametrize("level", LEVELS)
def test_thinking_level_passes_through(recorded, level):
    get_chat_model("classifier", "gemini", settings(gemini_thinking_level=level))
    assert recorded[0]["thinking_level"] == level and recorded[0]["temperature"] == 0.0


@pytest.mark.parametrize("level", LEVELS)
def test_thinking_level_reaches_the_real_client(level):
    chat = get_chat_model("main", "gemini", settings(gemini_thinking_level=level))
    assert chat.reasoning_effort == level  # thinking_level is the library alias


def test_gemini_knobs_do_not_touch_groq_or_ollama():
    s = settings(gemini_temperature=None, gemini_thinking_level="low", llm_temperature=0.3)
    assert get_chat_model("main", "groq", s).temperature == 0.3
    assert get_chat_model("main", "ollama", s).temperature == 0.3


@pytest.mark.parametrize("raw", ["unset", "UNSET", "", "none"])
def test_env_unset_means_no_temperature(monkeypatch, raw):
    monkeypatch.setenv("GEMINI_TEMPERATURE", raw)
    s = Settings(_env_file=None, app_env="test")
    assert s.gemini_temperature is None and gemini_sampling_kwargs(s) == {}


@pytest.mark.parametrize("bad", [{"gemini_thinking_level": "extreme"}, {"gemini_temperature": 3}])
def test_invalid_knobs_are_refused(bad):
    with pytest.raises(ValidationError):
        settings(**bad)


# --- benchmark CLI and manifest -----------------------------------------------------------------


def run_cli(out: Path, *args: str, s: Settings | None = None, env=None) -> int:
    return main(["run", str(out), *args], env=env or {}, settings=s or settings())


def only_run(out: Path) -> dict:
    (folder,) = (out / "runs").iterdir()
    return compare.load_run(folder)


def test_stub_run_records_todays_defaults(tmp_path):
    assert run_cli(tmp_path, "--stub", "--variant-set", "smoke-v1") == 0
    c = only_run(tmp_path)["manifest"]["config"]
    assert (c["temperature"], c["thinking_level"]) == ("0.0", "default")


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--temperature", "unset", "--thinking-level", "minimal"], ("unset", "minimal")),
        (["--temperature", "1"], ("1.0", "default")),
        (["--thinking-level", "medium"], ("0.0", "medium")),
    ],
)
def test_stub_run_records_both_knobs_and_the_reader_accepts_them(tmp_path, args, expected):
    out = tmp_path / "out"
    assert run_cli(out, "--stub", "--variant-set", "smoke-v1", *args) == 0
    c = only_run(out)["manifest"]["config"]
    assert (c["temperature"], c["thinking_level"]) == expected
    runs, _, unreadable = br.load_all(out)
    assert unreadable == 0 and len(runs) == 1


def test_compare_refuses_runs_with_different_thinking_levels(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert run_cli(a, "--stub", "--variant-set", "smoke-v1", "--thinking-level", "low") == 0
    assert run_cli(b, "--stub", "--variant-set", "smoke-v1", "--thinking-level", "medium") == 0
    body = compare.compare(only_run(a), only_run(b))
    assert body["comparable"] is False
    assert body["refusal_reasons"] == ["config_mismatch:thinking_level"]


def test_compare_refuses_unset_against_zero_temperature(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert run_cli(a, "--stub", "--variant-set", "smoke-v1") == 0
    assert run_cli(b, "--stub", "--variant-set", "smoke-v1", "--temperature", "unset") == 0
    body = compare.compare(only_run(a), only_run(b))
    assert body["refusal_reasons"] == ["config_mismatch:temperature"]


class Replying(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "replying"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        content = json.dumps({"category": "status_question", "confidence": 0.8,
                              "needs_info": ["which order"]})  # fmt: skip
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


def test_live_gemini_run_builds_its_client_with_the_flags(tmp_path, monkeypatch):
    seen: list[Settings] = []
    chat = Replying()

    def fake_get_chat_model(role, provider=None, s=None, *, benchmark=False):
        seen.append(s)
        return chat

    monkeypatch.setattr(providers, "get_chat_model", fake_get_chat_model)
    argv = ["--live", "--role", "classifier", "--provider", "gemini", "--variant-set",
            "smoke-v1", "--temperature", "unset", "--thinking-level", "low"]  # fmt: skip
    env = {"RESOLVEDESK_BENCHMARK_LIVE": "1"}
    assert run_cli(tmp_path, *argv, env=env) == 0
    run_settings = seen[-1]
    assert run_settings.gemini_temperature is None and run_settings.gemini_thinking_level == "low"
    assert gemini_sampling_kwargs(run_settings) == {"thinking_level": "low"}
    c = only_run(tmp_path)["manifest"]["config"]
    assert (c["provider"], c["temperature"], c["thinking_level"]) == ("gemini", "unset", "low")


def test_knobs_are_refused_for_a_non_gemini_live_provider(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(providers, "get_chat_model", lambda *a, **k: Replying())
    argv = ["--live", "--role", "classifier", "--provider", "groq", "--thinking-level", "low"]
    assert run_cli(tmp_path, *argv, env={"RESOLVEDESK_BENCHMARK_LIVE": "1"}) == 2
    assert "Gemini only" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("bad", ["warm", "3", "-0.5", "0.12345"])
def test_bad_temperature_flag_stops_before_any_run(tmp_path, bad):
    assert run_cli(tmp_path, "--stub", "--temperature", bad) == 2
    assert not (tmp_path / "runs").exists()


def test_groq_run_records_llm_temperature_and_no_thinking_level():
    s = settings()
    cand, _ = candidates.resolve(s, "classifier", "groq", env={})
    assert candidates.sampling_config(cand) == {"temperature": "0.0", "thinking_level": "default"}
    cfg = manifest.config(cand, "smoke-v1")
    assert (cfg["temperature"], cfg["thinking_level"]) == ("0.0", "default")
