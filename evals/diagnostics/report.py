"""Replay synthetic variants under an in-memory collector and explain each run.

Nothing is written to disk. Only opaque event fields, labels and the fixture's
variant id appear in the report; questions, answers and evidence never do.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.core import diagnostics
from app.core.diagnostics import Event
from evals.document_qa import adapter, fixtures

from . import model
from .model import Gap, StageRow, VariantReport

STAGE_ORDER = ("request", "access", "policy", "referral")


def _label(planned: bool, events: tuple[Event, ...]) -> str:
    # Looked up at call time so tests can inject a reference implementation.
    return model.label_stage(planned, events)


@dataclass(frozen=True, slots=True)
class Capture:
    events: tuple[Event, ...]
    dropped: int
    final_verified: str


def verified(observation) -> str:
    """Final outcome from application state. Only a verified success is confirmed."""
    status = getattr(observation, "status", None)
    if status is None or status == "unknown":
        return "Unknown"
    return "confirmed" if status == "succeeded" else "not confirmed"


def planned_stages(case: fixtures.Scenario) -> dict[str, bool]:
    """Which stages the fixture expects, independent of application output."""
    e = case.example
    return {
        "request": True,
        "access": e.disposition != fixtures.DENY,
        "policy": e.disposition != fixtures.DENY
        and (e.selected is not None or e.prompt in ("options", "policy")),
        "referral": e.disposition == fixtures.HELP,
    }


def split_runs(events: Iterable[Event]) -> tuple[tuple[Event, ...], ...]:
    """Group by trace id in first-seen order. Each group is one independent run."""
    runs: dict[str, list[Event]] = {}
    for event in events:
        runs.setdefault(event.trace_id, []).append(event)
    return tuple(tuple(run) for run in runs.values())


def _ordered(events: tuple[Event, ...]) -> list[Event]:
    # Parents close after their children; show the tree top-down, then by arrival.
    by_step = {e.step_id: e for e in events}

    def depth(event, seen=()):
        parent = by_step.get(event.parent_id)
        if parent is None or parent.step_id in seen:
            return 0
        return 1 + depth(parent, (*seen, event.step_id))

    index = {id(e): i for i, e in enumerate(events)}
    return sorted(events, key=lambda e: (depth(e), index[id(e)]))


def build(
    variant_id: str,
    events: tuple[Event, ...],
    final_verified: str,
    planned: Mapping[str, bool] | None = None,
    dropped: int = 0,
) -> VariantReport:
    """Explain one run. Events from different traces are never combined."""
    if len({e.trace_id for e in events}) > 1:
        raise ValueError("Events from unrelated runs")
    planned = dict(planned or {})
    by_stage: dict[str, list[Event]] = {}
    for event in _ordered(events):
        by_stage.setdefault(event.stage, []).append(event)
    names = list(by_stage)
    names += [s for s in STAGE_ORDER if s in planned and s not in by_stage]
    names += [s for s in planned if s not in names]

    rows, gaps = [], []
    steps = {e.step_id for e in events}
    for event in events:
        if (
            event.parent_id is not None
            and event.parent_id not in steps
            or event.stage == "resume"
            and event.reason == "gap"
        ):
            gaps.append(Gap("missing_link", event.stage))
    for name in names:
        group = tuple(by_stage.get(name, ()))
        label = _label(planned.get(name, bool(group)), group)
        timings = [e.elapsed_us for e in group]
        elapsed = None if not group or None in timings else sum(timings)
        if group and elapsed is None:
            gaps.append(Gap("missing_timing", name))
        if not group and label == "Unknown":
            gaps.append(Gap("lost_observation", name))
        rows.append(StageRow(name, label, max((e.attempt for e in group), default=0), elapsed))
    if dropped:
        gaps.append(Gap("lost_observation", "collector"))

    failed = [r.stage for r in rows if r.label == "Failed"]
    succeeded = [r.stage for r in rows if r.label in ("Ok", "Recovered")]
    return VariantReport(
        variant_id=variant_id,
        first_failure=failed[0] if failed else None,
        last_success=succeeded[-1] if succeeded else None,
        final_verified=final_verified,
        waits=tuple(r.stage for r in rows if r.label == "Wait"),
        gaps=tuple(dict.fromkeys(gaps)),
        stages=tuple(rows),
    )


def replay(cases: Iterable[fixtures.Scenario] | None = None) -> dict[str, Capture]:
    """Observe each synthetic variant under its own collector. Memory only."""
    captured: dict[str, Capture] = {}
    for case in fixtures.scenarios() if cases is None else cases:
        with diagnostics.capture() as collector:
            observation = adapter.observe(case)
        captured[case.id] = Capture(collector.events, collector.dropped, verified(observation))
    return captured


def explain(
    captured: Mapping[str, Capture], cases: Iterable[fixtures.Scenario] | None = None
) -> list[VariantReport]:
    plans = {c.id: planned_stages(c) for c in (fixtures.scenarios() if cases is None else cases)}
    reports = []
    for variant_id, capture in captured.items():
        runs = split_runs(capture.events) or ((),)
        for n, run in enumerate(runs, 1):
            last = n == len(runs)
            # Earlier runs of the same variant (e.g. a prior question before a resume)
            # are separate runs. The observation belongs only to the final one.
            label = variant_id if len(runs) == 1 else f"{variant_id} run {n}/{len(runs)}"
            reports.append(
                build(
                    label,
                    run,
                    capture.final_verified if last else "Unknown",
                    plans.get(variant_id) if last else None,
                    capture.dropped if last else 0,
                )
            )
    return reports


def render(reports: Iterable[VariantReport]) -> list[str]:
    lines = []
    for r in reports:
        gaps = ",".join(f"{g.kind}:{g.stage}" for g in r.gaps) or "-"
        lines.append(
            f"{r.variant_id} final={r.final_verified} first_failure={r.first_failure or '-'}"
            f" last_success={r.last_success or '-'} waits={','.join(r.waits) or '-'}"
            f" gaps={gaps}"
        )
        for s in r.stages:
            lines.append(f"  {s.stage:<10} {s.label:<9} attempts={s.attempts} elapsed={s.elapsed}")
    return lines
