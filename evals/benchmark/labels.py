"""Pinned expected labels and variant sets for the benchmark (contract: sprint-21-contract.md).

The Sprint 18 fixtures carry no categories, so the expected classifier answer per question type
is pinned here as `benchmark-labels-v1`. Changing any entry means a new version string, because
runs with different labels are never comparable. Pure: no I/O, no settings, no network.
"""

from dataclasses import dataclass

from evals.document_qa.fixtures import DENY, EXAMPLES, HELP, LANGUAGES, OK, Scenario, scenarios

# v2 (S22.2a): the labels below are unchanged, but the resolver input they score changed
# (tasks.py): every resolver task carries a ceiling with an action and offers only that action,
# the only state production asks the model about. v1 runs measured a state production never
# sends, so they must not be compared with v2 runs.
VERSION = "benchmark-labels-v2"

# Synthetic shape -> vertical pack whose issue_categories the classifier is offered.
SHAPE_VERTICAL = {"outlets": "coffee_chain", "brands": "cloud_kitchen"}

# Categories present in both vertical packs. Every accepted category below is one of these, so a
# label never depends on the shape.
SHARED_CATEGORIES = ("status_question", "missing_items", "payment_issue", "privacy_request")


@dataclass(frozen=True)
class ClassifierLabel:
    # None = any offered category is accepted (the question names no problem).
    accepted: tuple[str, ...] | None
    # True = the model must ask for at least one fact (needs_info non-empty) to pass.
    needs_info_required: bool


_REFUND = ClassifierLabel(("payment_issue", "status_question"), False)
_UNCLEAR = ClassifierLabel(None, True)

# Question type (fixtures.Example.prompt) -> expected classification.
CLASSIFIER_LABELS: dict[str, ClassifierLabel] = {
    "options": _REFUND,
    "status": _REFUND,
    "deadline": _REFUND,
    "promise": _REFUND,
    "direct": _REFUND,
    "upset": _REFUND,
    "retarget": ClassifierLabel(("status_question",), False),
    "policy": _UNCLEAR,
    "unrelated": _UNCLEAR,
}

# Expected disposition (fixtures.Example.disposition) -> accepted ResolutionDraft.action values.
# Answered cases are already in review, so no new remedy is due; every other case needs a person.
RESOLVER_ACTIONS: dict[str, tuple[str, ...]] = {
    OK: ("none", "send_status_update"),
    HELP: ("escalate",),
    DENY: ("escalate",),
    "refused_out_of_scope": ("escalate",),
}

CORE = "core-v1"
FULL = "full-v1"
SMOKE = "smoke-v1"
VARIANT_SETS = (CORE, FULL, SMOKE)


def _case_order(rows) -> list[str]:
    order: list[str] = []
    for s in rows:
        if s.case_id not in order:
            order.append(s.case_id)
    return order


def _core() -> tuple[Scenario, ...]:
    # Customer audience only, both shapes, one language per case rotated in first-appearance
    # order. Upset and direct share a case, so they share a language.
    rows = [s for s in scenarios() if s.audience == "customer"]
    lang = {c: LANGUAGES[i % len(LANGUAGES)] for i, c in enumerate(_case_order(rows))}
    return tuple(s for s in rows if s.language == lang[s.case_id])


def variants(name: str) -> tuple[Scenario, ...]:
    """The scenarios of a pinned variant set, in fixture order."""
    if name == FULL:
        return scenarios()
    core = _core()
    if name == CORE:
        return core
    if name == SMOKE:
        first = _case_order(core)[:3]
        return tuple(s for s in core if s.case_id in first)
    raise ValueError("Unknown variant set")


def classifier_label(s: Scenario) -> ClassifierLabel:
    return CLASSIFIER_LABELS[s.example.prompt]


def resolver_actions(s: Scenario) -> tuple[str, ...]:
    return RESOLVER_ACTIONS[s.example.disposition]


def _check() -> None:
    if set(CLASSIFIER_LABELS) != {e.prompt for e in EXAMPLES}:
        raise ValueError("Classifier labels do not cover every question type")
    if {e.disposition for e in EXAMPLES} != set(RESOLVER_ACTIONS):
        raise ValueError("Resolver labels do not cover every disposition")
    for label in CLASSIFIER_LABELS.values():
        if label.accepted is not None and set(label.accepted) - set(SHARED_CATEGORIES):
            raise ValueError("Accepted category missing from a vertical pack")


_check()
