"""Report rows for one synthetic variant. Values are labels, never business data."""

from dataclasses import dataclass
from typing import Literal

from app.core.diagnostics import Event

LABELS = ("Ok", "Failed", "Recovered", "Wait", "Unknown", "N/A")
GAP_KINDS = ("missing_link", "missing_timing", "lost_observation")
VERIFIED = ("confirmed", "not confirmed", "Unknown")


@dataclass(frozen=True, slots=True)
class StageRow:
    stage: str
    label: str
    attempts: int
    # None means no timing was observed. Display it as "Unknown", never as 0.
    elapsed_us: int | None

    def __post_init__(self):
        if self.label not in LABELS or self.attempts < 0:
            raise ValueError("Invalid stage row")

    @property
    def elapsed(self) -> str:
        return "Unknown" if self.elapsed_us is None else f"{self.elapsed_us}us"


@dataclass(frozen=True, slots=True)
class Gap:
    kind: Literal["missing_link", "missing_timing", "lost_observation"]
    stage: str

    def __post_init__(self):
        if self.kind not in GAP_KINDS:
            raise ValueError("Invalid gap kind")


@dataclass(frozen=True, slots=True)
class VariantReport:
    variant_id: str
    first_failure: str | None
    last_success: str | None
    # Read from the adapter observation (application state), never from trace events.
    final_verified: Literal["confirmed", "not confirmed", "Unknown"]
    waits: tuple[str, ...]
    gaps: tuple[Gap, ...]
    stages: tuple[StageRow, ...] = ()

    def __post_init__(self):
        if self.final_verified not in VERIFIED:
            raise ValueError("Invalid verified outcome")


def label_stage(planned: bool, events: tuple[Event, ...]) -> str:
    """Return one display label for a single stage of a single synthetic run.

    ``planned`` says whether the fixture expects this stage to run at all.
    ``events`` are every diagnostic event recorded for this stage, in the order
    the collector received them. Each event has an ``attempt`` (1, 2, ...) and a
    ``result`` (ok, error, wait, skipped, rejected, unknown, recovered, denied,
    pending).

    Rules, checked in this order:

    1. If the events carry more than one ``trace_id``, raise ``ValueError``.
       Two trace ids mean two unrelated runs; never combine them.
    2. No events and not planned -> ``"N/A"`` (the step was intentionally unused).
    3. No events but planned -> ``"Unknown"`` (the observation is missing; do not
       guess that it passed or failed).
    4. Look at the final event (highest ``attempt``; ties keep collector order):
       - result ``wait`` or ``pending`` -> ``"Wait"`` (pending human review is a
         wait, not a failure).
       - result ``error``, ``rejected`` or ``denied`` -> ``"Failed"``.
       - result ``unknown`` -> ``"Unknown"``.
       - result ``recovered`` -> ``"Recovered"``.
       - result ``ok`` or ``skipped`` and an earlier event was ``error`` or
         ``unknown`` (for example a timeout on attempt 1 and success on
         attempt 2) -> ``"Recovered"``, so the earlier timeout stays visible.
       - otherwise -> ``"Ok"``.

    ``elapsed_us`` never affects the label. A missing timing is reported as a
    separate gap, not as a failure and not as zero.

    Returns one of ``Ok``, ``Failed``, ``Recovered``, ``Wait``, ``Unknown``, ``N/A``.
    """
    # LEARNER: implement me (S19.1d learning task)
    raise NotImplementedError
