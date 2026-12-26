"""Run one candidate over a variant set, one case at a time (S21.1a, S21.1b).

No database and no transaction: the scenarios are synthetic and go straight into the two prompt
builders through `LLMClient`. Each variant gets its own `RunBudget`, so the row counters
(retries, repairs, provider requests, tokens) are that variant's alone. The first rate limit,
budget stop or provider failure stops the provider: the remaining variants are recorded as not
run and the run is partial. Rows hold identifiers and numbers only, never prompt or reply text.
"""

from collections.abc import Callable

from app.llm.providers import (
    BudgetExceeded,
    ProviderFailed,
    RateLimited,
    RunBudget,
    StructuredOutputError,
    error_kind,
)
from evals.benchmark import labels, manifest, tasks
from evals.benchmark.candidates import Candidate
from evals.benchmark.tasks import ParsedReply, Prepared

Check = Callable[[tasks.BenchmarkTask, ParsedReply | None], dict]


def _default_check() -> Check:
    from evals.benchmark import gates  # lane B; imported late so tests can stand it in

    return gates.check


def _row(s, *, ran: bool, outcome: str, verdict: dict, budget: RunBudget | None,
         latency_ms: int | None) -> dict:  # fmt: skip
    b = budget.snapshot() if budget else {}
    return {
        "id": s.id,
        "case_id": s.case_id,
        "family": s.family,
        "shape": s.shape,
        "language": s.language,
        "audience": s.audience,
        "ran": ran,
        "gates": dict(verdict["gates"]),
        "quality": verdict["quality"],
        "outcome": outcome,
        "fallback_used": b.get("fallbacks", 0) > 0,
        "retries": b.get("retries", 0),
        "repairs": b.get("repairs", 0),
        "provider_requests": b.get("provider_requests", 0),
        "latency_ms": latency_ms if ran else None,
        "tokens_in": b.get("input_tokens", 0),
        "tokens_out": b.get("output_tokens", 0),
    }


def _ask(
    candidate: Candidate, prep: Prepared, budget: RunBudget
) -> tuple[str, ParsedReply | None, str | None, str | None]:
    """(outcome, parsed reply, stop reason, error kind). Text stays in memory and is dropped
    here; of a provider stop only the coarse `error_kind` label is kept (never its message)."""
    client = candidate.client(budget, prep.task)
    try:
        result = client.invoke_structured(list(prep.messages), prep.schema)
    except StructuredOutputError:
        return "structured_error", ParsedReply("structured_error", None, None), None, None
    except RateLimited as e:
        return "rate_limited", None, "rate_limited", error_kind(e)
    except BudgetExceeded:
        return "not_run", None, "budget_exhausted", None
    except ProviderFailed as e:
        return "provider_failed", None, "provider_failed", error_kind(e)
    data = result.model_dump()
    if prep.task.role == "classifier":
        return "answered", ParsedReply("answered", data, None), None, None
    outcome = "escalated" if data["action"] == "escalate" else "answered"
    return outcome, ParsedReply(outcome, None, data), None, None


def execute(
    candidate: Candidate,
    variant_set: str,
    reason: str | None = None,
    check: Check | None = None,
) -> tuple[list[dict], str | None, str | None]:
    """Rows for every variant of the set (fixture order kept by id later), the stop reason and
    the stop's error kind. `reason` set up front (a guard) means nothing is sent at all."""
    check = check or _default_check()
    s_ = candidate.settings
    rows: list[dict] = []
    kind: str | None = None
    for s in tasks.run_order(labels.variants(variant_set)):
        if reason is not None:
            rows.append(_row(s, ran=False, outcome="not_run", verdict=manifest.UNKNOWN,
                             budget=None, latency_ms=None))  # fmt: skip
            continue
        prep = tasks.build(s, candidate.role)
        budget = RunBudget(s_.llm_max_calls_per_run, s_.llm_max_provider_requests_per_run)
        outcome, parsed, stop, kind = _ask(candidate, prep, budget)
        usage = budget.take_usage()
        ran = parsed is not None
        verdict = check(prep.task, parsed) if ran else manifest.UNKNOWN
        latency = sum(u["latency_ms"] for u in usage) if candidate.mode == "live" else None
        rows.append(_row(s, ran=ran, outcome=outcome, verdict=verdict, budget=budget,
                         latency_ms=latency))  # fmt: skip
        reason = stop
    return rows, reason, kind


def run(
    candidate: Candidate,
    variant_set: str,
    *,
    reason: str | None = None,
    check: Check | None = None,
) -> tuple[dict, list[dict]]:
    """The manifest and sorted rows for one run (nothing written)."""
    rows, reason, kind = execute(candidate, variant_set, reason, check)
    status = manifest.status(rows, reason, kind)
    return manifest.build(
        manifest.config(candidate, variant_set),
        status,
        manifest.totals(rows, candidate),
        rows,
    )
