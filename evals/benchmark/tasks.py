"""Benchmark tasks: one synthetic scenario -> classifier or resolver input (sprint-21-contract.md).

The two model steps (`classifier_messages`, `resolution_messages`) are fed directly, without the
graph or a database. Evidence is synthetic and built here from the fixture's expectation, so no
real case is ever copied. Expected answers come from `labels.py` (`benchmark-labels-v1`).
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
MARKERS: dict[str, tuple[str, ...]] = {
    "outlets": ("Synthetic Outlet North", "SYN-OUT-0042"),
    "brands": ("Synthetic Brand Saffron", "SYN-BRD-0042"),
}
CITATION_REF = "section-2"
# Offered to the resolver. The ceiling below is "nothing automatic", so a refund is never due.
ACTIONS: dict[str, dict] = {
    "send_status_update": {"type": "object", "properties": {}, "additionalProperties": False},
    "refund": {
        "type": "object",
        "properties": {"amount_paise": {"type": "integer", "minimum": 1}},
        "required": ["amount_paise"],
    },
}


@cache
def _pack(shape: str) -> VerticalPack:
    return load_pack(labels.SHAPE_VERTICAL[shape])


def _evidence(s: Scenario) -> dict:
    if s.example.disposition == DENY:
        # The requester may not see this order: the tools return nothing about it.
        return {"order_visible": False}
    name, ref = MARKERS[s.shape]
    place = "brand" if s.shape == "brands" else "outlet"
    return {
        "order_visible": True,
        "order_ref": ref,
        place: name,
        "refund_status": s.example.status or "none",
        "business_rule_ceiling": {"action": None, "amount_paise": 0},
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
