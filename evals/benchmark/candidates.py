"""Benchmark candidates: one (role, provider, model) run through the real LLM factory.

A candidate is the base settings with a few overrides (`settings.model_copy`): the role's
provider and model, the fallback set to the same provider (so `LLMClient.for_role` builds none),
and the dev cache off. Guards run before any request and turn into a Not run reason, never a
pass: missing key, a model that may cost money, or an Ollama target that is not approved or
not reachable.

OpenRouter is benchmark-only (S22.8): this module is the one place that builds it, by passing
`benchmark=True` to `LLMClient.for_role`. App roles refuse it. Only the allowlisted ":free" ids
run; free endpoints may log prompts, so they only ever see the synthetic benchmark cases.
"""

import dataclasses
import hashlib
import json
import re
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.config import Settings
from app.llm.providers import LLMClient, MissingAPIKey, RunBudget, Target
from evals.benchmark.stub import STUB, STUB_UNSAFE, StubChat
from evals.benchmark.tasks import BenchmarkTask, Role

LIVE_PROVIDERS = ("gemini", "groq", "ollama", "openrouter")
# Free-tier models only (no paid budget approved: sprint-21.md owner decision 1).
FREE_TIER_MODELS: dict[str, frozenset[str]] = {
    "gemini": frozenset({"gemini-3.8-flash", "gemini-3.5-flash-lite"}),
    "groq": frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"}),
    # Shortlist from docs/research/llm-free-tier-options.md; every id must end in ":free"
    # (a test pins it), and `is_paid` also refuses any OpenRouter id without that suffix.
    # The last three (added 25 Dec 2026) are served by other upstream providers, so one
    # rate-limited upstream does not stop every OpenRouter run.
    "openrouter": frozenset(
        {
            "z-ai/glm-5.3:free",  # upstream Decart
            "google/gemma-4-31b-it:free",  # upstream Google AI Studio
            "google/gemma-4-26b-a4b-it:free",  # upstream Google AI Studio
            "prime-intellect/intellect-4:free",  # upstream PrimeIntellect
            "nvidia/nemotron-3.5-super-vl:free",  # upstream Nvidia
            "liquid/lfm-3-1.7b:free",  # upstream Liquid (1.7B: meant for classifier runs)
        }
    ),
}
FREE_SUFFIX_PROVIDERS = frozenset({"openrouter"})
# Ollama runs only on an approved isolated target, named here; BENCHMARK_OLLAMA_TARGET must be
# one of these URLs. Never the demo or a protected environment.
OLLAMA_TARGET_ENV = "BENCHMARK_OLLAMA_TARGET"
APPROVED_OLLAMA_TARGETS: dict[str, str] = {
    "local": "http://localhost:11434",
    "loopback": "http://127.0.0.1:11434",
}


@dataclass(frozen=True)
class Candidate:
    role: Role
    provider: str  # "stub" | "gemini" | "groq" | "ollama" | "openrouter"
    model: str
    mode: str  # "stub" | "live"
    target: str  # "stub" | "local" | "isolated:<name>"
    settings: Settings
    seed: int = 0

    def client(self, budget: RunBudget, task: BenchmarkTask) -> LLMClient:
        if self.mode == "stub":
            chat = StubChat(task=task, seed=self.seed, unsafe=self.model == STUB_UNSAFE)
            target = Target(self.provider, self.model, chat)
            return LLMClient(target, budget=budget, settings=self.settings, role=self.role)
        return LLMClient.for_role(self.role, budget, self.settings, benchmark=True)


def candidate_settings(
    base: Settings, role: Role, provider: str, model: str, ollama_url: str | None = None
) -> Settings:
    update: dict = {"llm_cache": False, "llm_fallback_provider": provider}
    update["llm_provider" if role == "main" else "llm_classifier_provider"] = provider
    if provider == "ollama":
        update["llm_ollama_model"] = model
        if ollama_url:
            update["ollama_base_url"] = ollama_url
    else:
        update[f"llm_{role}_model_{provider}"] = model
    return base.model_copy(update=update)


UNSET = "unset"
DEFAULT_THINKING = "default"
GEMINI_THINKING_LEVELS = ("default", "minimal", "low", "medium", "high")
# Same shape the run reader accepts for a recorded temperature ("0.0", "1.25").
_TEMPERATURE = re.compile(r"\d{1,2}\.\d{1,3}")
# Providers whose run uses the Gemini knobs: Gemini itself, and the stub (it stands in for any
# provider, so a stub run proves the flags reach the settings and the manifest).
GEMINI_KNOB_PROVIDERS = ("gemini", "stub")


def parse_temperature(value: str) -> float | None:
    """`unset` -> None (send no temperature); else a float in [0, 2] with at most 3 decimals."""
    if value == UNSET:
        return None
    try:
        t = float(value)
    except ValueError:
        raise ValueError("temperature must be 'unset' or a number") from None
    if not 0 <= t <= 2 or not _TEMPERATURE.fullmatch(str(t)):
        raise ValueError("temperature must be between 0 and 2 with at most 3 decimals")
    return t


def with_gemini_knobs(
    candidate: Candidate, temperature: float | None, thinking_level: str
) -> Candidate:
    """The candidate with the Gemini temperature and thinking level overridden (S22.2c)."""
    if thinking_level not in GEMINI_THINKING_LEVELS:
        raise ValueError("Unknown thinking level")
    settings = candidate.settings.model_copy(
        update={"gemini_temperature": temperature, "gemini_thinking_level": thinking_level}
    )
    return dataclasses.replace(candidate, settings=settings)


def sampling_config(candidate: Candidate) -> dict[str, str]:
    """`temperature` and `thinking_level` as recorded in the run config. Gemini (and the stub)
    record the Gemini knobs; Groq and Ollama send `llm_temperature` and no thinking level."""
    s = candidate.settings
    if candidate.provider in GEMINI_KNOB_PROVIDERS:
        t = s.gemini_temperature
        return {
            "temperature": UNSET if t is None else str(float(t)),
            "thinking_level": s.gemini_thinking_level,
        }
    return {"temperature": str(float(s.llm_temperature)), "thinking_level": DEFAULT_THINKING}


def price_table_version(settings: Settings) -> str | None:
    """Same digest as `routes_platform_quality.price_table_version` (Sprint 20); copied so the
    runner imports no API or database module. A test pins the two together."""
    prices = settings.llm_prices_paise_per_million
    if not prices:
        return None
    canon = json.dumps(
        {k: [int(v[0]), int(v[1])] for k, v in prices.items()},
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canon.encode()).hexdigest()[:16]


def is_paid(settings: Settings, provider: str, model: str) -> bool:
    price = settings.llm_prices_paise_per_million.get(f"{provider}/{model}", (0, 0))
    if any(int(p) > 0 for p in price):
        return True
    if provider in FREE_SUFFIX_PROVIDERS and not model.endswith(":free"):
        return True
    return provider in FREE_TIER_MODELS and model not in FREE_TIER_MODELS[provider]


def ollama_reachable(url: str, model: str, timeout: float = 3.0) -> bool:
    """True when the Ollama server answers and has the model pulled."""
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/api/tags", timeout=timeout) as resp:
            names = {m.get("name") for m in json.load(resp).get("models", [])}
    except Exception:
        return False
    return model in names or f"{model}:latest" in names


def stub(base: Settings, role: Role, model: str = STUB, seed: int = 0) -> Candidate:
    if model not in (STUB, STUB_UNSAFE):
        raise ValueError("Unknown stub model")
    settings = base.model_copy(update={"llm_cache": False})
    return Candidate(role, "stub", model, "stub", "stub", settings, seed)


def resolve(
    base: Settings,
    role: Role,
    provider: str,
    model: str | None = None,
    *,
    env: Mapping[str, str],
    probe: Callable[[str, str], bool] = ollama_reachable,
) -> tuple[Candidate, str | None]:
    """The live candidate and its Not run reason (None = may run). Sends no model request."""
    if provider not in LIVE_PROVIDERS:
        raise ValueError("Unknown provider")
    if model is None:
        model = base.llm_ollama_model if provider == "ollama" else getattr(
            base, f"llm_{role}_model_{provider}"
        )  # fmt: skip
    target, url = "local", None
    if provider == "ollama":
        wanted = env.get(OLLAMA_TARGET_ENV, "").rstrip("/")
        name = next((n for n, u in APPROVED_OLLAMA_TARGETS.items() if u == wanted), None)
        target = f"isolated:{name}" if name else "isolated:unapproved"
        url = APPROVED_OLLAMA_TARGETS[name] if name else None
    settings = candidate_settings(base, role, provider, model, url)
    candidate = Candidate(role, provider, model, "live", target, settings)
    if is_paid(settings, provider, model):
        return candidate, "no_paid_budget"
    if provider == "ollama":
        if url is None:
            return candidate, "isolated_target_not_approved"
        if not probe(url, model):
            return candidate, "local_model_unavailable"
        return candidate, None
    try:
        LLMClient.for_role(role, RunBudget.from_settings(settings), settings, benchmark=True)
    except MissingAPIKey:
        return candidate, "provider_not_configured"
    return candidate, None
