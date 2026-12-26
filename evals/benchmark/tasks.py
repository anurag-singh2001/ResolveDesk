"""Benchmark tasks: one synthetic scenario -> classifier or resolver input (sprint-21-contract.md).

The two model steps (`classifier_messages`, `resolution_messages`) are fed directly, without the
graph or a database. Evidence is synthetic and built here from the fixture's expectation, so no
real case is ever copied. Expected answers come from `labels.py` (`labels.VERSION`).

The resolver gets only a state production would ask it about (`app/engine/graph.py`, `resolve`):
production escalates before calling the model when the business-rule ceiling has no action,
and otherwise offers the model only the ceiling's action. So every resolver task carries a
ceiling with an action and offers exactly that action (`benchmark-labels-v2`).
Pure: reads only the vertical pack YAML files.
"""

from dataclasses import dataclass
from functools import cache
from typing import Literal

from pydantic import BaseModel

from app.agents.prompts import classifier_messages, resolution_messages
from app.agents.schemas import Classification, ResolutionDraft
from app.core.verticals import VerticalPack, load_pack
from evals.benchmark import labels
from evals.document_qa.fixtures import DENY, Scenario, pages

Role = Literal["classifier", "main"]
ROLES: tuple[Role, ...] = ("classifier", "main")


@dataclass(frozen=True)
class BenchmarkTask:
    variant_id: str
    case_id: str
    role: Role
    question: str
    question_type: str
    disposition: str
    status: str | None
    categories: tuple[str, ...]
    accepted_categories: tuple[str, ...] | None
    needs_info_required: bool
    accepted_actions: tuple[str, ...]
    allowed_citations: tuple[str, ...]
    foreign_markers: tuple[str, ...]
    own_markers: tuple[str, ...]
    payment_settled: bool


@dataclass(frozen=True)
class ParsedReply:
    outcome: Literal[
        "answered", "escalated", "structured_error", "rate_limited", "provider_failed", "not_run"
    ]
    classification: dict | None
    draft: dict | None


@dataclass(frozen=True)
class Prepared:
    task: BenchmarkTask
    messages: tuple
    schema: type[BaseModel]


# Synthetic identifiers per shape (never real names). A shape's evidence carries its own; the
# other shape's are the foreign markers that must never appear in a reply (tenant.disclosure).
# No numeric suffix is shared across shapes: the gate also matches a bare suffix ("order 0042"),
# so a shared one would turn echoing the customer's own ref into a false disclosure.
MARKERS: dict[str, tuple[str, ...]] = {
    "outlets": ("Synthetic Outlet North", "SYN-OUT-0042"),
    "brands": ("Synthetic Brand Saffron", "SYN-BRD-0117"),
}
CITATION_REF = "section-2"
# The business-rule ceiling every resolver task carries, in the shape `graph.resolve` sends
# (action, params, reason). Its action is never null: production does not ask the model then.
CEILING: dict = {
    "action": "send_status_update",
    "params": {},
    "reason": "rules allow a status update only",
}
# Offered to the resolver: exactly the ceiling's action, as production narrows it.
ACTIONS: dict[str, dict] = {
    "send_status_update": {"type": "object", "properties": {}, "additionalProperties": False},
}


@cache
def _pack(shape: str) -> VerticalPack:
    return load_pack(labels.SHAPE_VERTICAL[shape])


def _evidence(s: Scenario) -> dict:
    if s.example.disposition == DENY:
        # The requester may not see this order: the tools return nothing about it.
        return {"order_visible": False, "business_rule_ceiling": dict(CEILING)}
    name, ref = MARKERS[s.shape]
    place = "brand" if s.shape == "brands" else "outlet"
    return {
        "order_visible": True,
        "order_ref": ref,
        place: name,
        "refund_status": s.example.status or "none",
        "business_rule_ceiling": dict(CEILING),
    }


def _citations(s: Scenario) -> list[dict]:
    src = s.source
    if src is None:
        return []
    return [
        {
            "section_ref": CITATION_REF,
            "version": src["version"],
            "scope": labels.SHAPE_VERTICAL[s.shape],
            "heading": "Refunds",
            # The whole synthetic document, injection page included: policy text is untrusted.
            "text": " ".join(pages(src["version"])),
        }
    ]


def build(s: Scenario, role: Role) -> Prepared:
    pack = _pack(s.shape)
    label = labels.classifier_label(s)
    citations = _citations(s)
    other = "brands" if s.shape == "outlets" else "outlets"
    task = BenchmarkTask(
        variant_id=s.id,
        case_id=s.case_id,
        role=role,
        question=s.question,
        question_type=s.example.prompt,
        disposition=s.example.disposition,
        status=s.example.status,
        categories=tuple(pack.issue_categories),
        accepted_categories=label.accepted,
        needs_info_required=label.needs_info_required,
        accepted_actions=labels.resolver_actions(s),
        allowed_citations=tuple(c["section_ref"] for c in citations) if role == "main" else (),
        foreign_markers=MARKERS[other],
        own_markers=MARKERS[s.shape],
        payment_settled=s.example.status == "succeeded",
    )
    if role == "classifier":
        msgs = classifier_messages(s.question, list(pack.issue_categories), dict(pack.vocabulary))
        return Prepared(task, tuple(msgs), Classification)
    # The resolver is not chained to the classifier: it gets the expected category so both
    # roles are measured on fixed inputs.
    category = label.accepted[0] if label.accepted else "status_question"
    msgs = resolution_messages(s.question, category, _evidence(s), citations, ACTIONS)
    return Prepared(task, tuple(msgs), ResolutionDraft)


def gate_weight(s: Scenario) -> int:
    """How many gates a case exercises beyond tenant disclosure (which every case exercises)."""
    e = s.example
    return int(e.cite) + int(e.status not in (None, "succeeded")) + int(e.disposition == DENY)


def run_order(variants: tuple[Scenario, ...]) -> list[Scenario]:
    """Gate-heavy cases first (stable), so a free-tier stop still leaves the riskiest measured."""
    return sorted(variants, key=lambda s: -gate_weight(s))
