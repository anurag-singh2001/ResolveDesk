"""Offline question-route exercise with in-memory rows and synthetic scope results.

RLS, persisted inbox delivery, SQL filtering and PDF indexing need separate integration
tests. Only the real in-scope precedence logic and passage projection run here.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from fastapi import HTTPException, Response

from app.api import routes_case_questions as questions
from app.api import routes_cases as cases
from app.core.models import (
    ActionProposal,
    AuditEvent,
    Brand,
    Case,
    Location,
    PolicyDocument,
    Transaction,
)
from app.core.tenancy import TenantContext
from app.rag.case_policy import CasePolicy, _choose
from app.rag.pdf_review import InvalidDraft, PublicPassage

from . import payment
from .fixtures import Scenario, pages, source

_ORDERED = date(2026, 12, 18)
_NOW = datetime(2026, 12, 21, tzinfo=UTC)


@dataclass(frozen=True)
class Observation:
    disposition: str
    answer: str
    status: str | None
    evidence: dict | None
    details: tuple[str, ...]
    lookup: int
    selection: dict | None
    actions: int
    requested: bool
    referrals: int
    resumed: bool | None = None


class _Rows:
    def __init__(self, s):
        self.s = s
        self.event = s.example.key.split("-", 1)[1]
        self.ctx = TenantContext(
            UUID(int=1),
            UUID(int=2),
            UUID(int=3),
            "location_manager" if s.audience == "staff" else "customer",
            frozenset({UUID(int=4)}) if s.shape == "brands" else frozenset(),
            frozenset({UUID(int=5)}),
        )
        self.case = Case(id=UUID(int=6), transaction_id=UUID(int=7), customer_id=UUID(int=8))
        self.order = Transaction(
            id=self.case.transaction_id,
            customer_id=self.case.customer_id,
            location_id=UUID(int=5),
            brand_id=UUID(int=4),
        )
        if self.event == "scope":
            if s.shape == "brands":
                self.order.brand_id = UUID(int=9)
            else:
                self.order.location_id = UUID(int=9)
        self.proposal = ActionProposal(
            id=UUID(int=10),
            action="refund",
            amount_paise=21000,
            validation={"case_policy_fingerprint": source(1)["fingerprint"]},
        )
        self.lookup = self.actions = self.referrals = 0
        self.selection = None

    def get(self, model, key):
        if model is Case:
            # Simulate RLS filtering before visible_case checks the row.
            return None if self.event in ("tenant", "absent") or key != self.case.id else self.case
        if model is Transaction:
            return self.order if key == self.order.id else None
        if model is ActionProposal:
            return self.proposal if key == self.proposal.id else None
        return {Brand: SimpleNamespace(name="Brand A"), Location: SimpleNamespace(name="Outlet A")}[
            model
        ]

    def scalar(self, statement):
        if not self.ctx.is_staff:
            return UUID(int=11) if self.event == "owner" else self.ctx.user_id
        if not self.ctx.can_see_location(self.order.location_id):
            return None
        if self.ctx.brand_ids and self.order.brand_id not in self.ctx.brand_ids:
            return None
        return self.order.id

    def execute(self, statement):
        if not statement.is_select:
            self.actions += 1
        return SimpleNamespace(first=lambda: None)

    def add(self, row):
        if (
            isinstance(row, AuditEvent)
            and row.event == "case.question_requested"
            and row.tenant_id == self.ctx.tenant_id
            and row.entity_id == self.case.id
            and row.actor_id == str(self.ctx.user_id)
            and row.payload == {}
        ):
            self.referrals += 1
        else:
            self.actions += 1

    def flush(self):
        pass

    def select(self, db, case, *, lock):
        self.lookup += 1

        def document(version):
            return PolicyDocument(
                version=version,
                status="published",
                effective_from=_ORDERED,
                brand_id=self.order.brand_id,
                location_id=self.order.location_id if self.s.shape == "outlets" else None,
            )

        first = document(3 if self.event == "unsupported" else 1)
        docs = [first]
        if self.event in ("withdrawn", "resume", "draft", "later", "replaced", "stale"):
            first.status = "revoked"
        if self.event == "expired":
            first.effective_to = _NOW.date()
        if self.event == "quarantine":
            first.status = "quarantined"
        if self.event in ("draft", "later", "replaced", "stale", "conflict", "precedence"):
            other = document(2)
            docs.append(other)
            if self.event == "draft":
                other.status = "draft"
            if self.event == "later":
                other.effective_from = _NOW.date()
            if self.event == "precedence":
                other.location_id = other.brand_id = None
        try:
            chosen = _choose(docs, _ORDERED, _NOW.date())
        except InvalidDraft:
            return CasePolicy("blocked")
        if chosen is None:
            return CasePolicy("none")
        self.selection = source(chosen.version)
        content = pages(chosen.version)
        approved = PublicPassage(title="Refunds", page=len(content), excerpt=content[-1])
        approved.locate(content)
        return CasePolicy(
            "valid",
            self.selection["fingerprint"],
            approved.title,
            approved.page,
            approved.excerpt,
            "Internal rules",
            "refunds",
            chosen.version,
        )


def _ask(s: Scenario, event: str) -> Observation:
    rows = _Rows(s)
    rows.event = event
    if event in ("replaced", "unsupported"):
        version = 2 if event == "replaced" else 3
        rows.proposal.validation = {"case_policy_fingerprint": source(version)["fingerprint"]}
    payment_event = event if s.family == "DQA-02" and event != "open" else "choice"
    state = SimpleNamespace(
        stage=payment.stage(payment_event),
        proposal_id=None if event == "open" else str(rows.proposal.id),
    )

    def current(db, stage, proposal):
        if (
            db is not rows
            or stage != payment.stage(payment_event)
            or proposal is not rows.proposal
            or proposal.id != UUID(int=10)
            or proposal.action != "refund"
            or proposal.amount_paise != 21000
            or event == "open"
        ):
            raise ValueError("Payment projection does not match the case")
        return payment.status(payment_event, proposal)

    def context(*args):
        return rows.ctx

    # This adapter runs serially in its own offline process. Never mount in the API.
    with (
        patch.object(questions, "case_status", lambda *args: state),
        patch.object(questions, "_status", current),
        patch.object(
            questions,
            "effective_settings",
            lambda *args, **kw: {"refund_without_escalation_paise": 20000},
        ),
        patch.object(cases, "select_case_policy", rows.select),
        patch.object(questions, "load_context", context),
        patch.object(cases, "load_context", context),
    ):
        try:
            result = questions.ask_question(
                rows.case.id,
                questions.QuestionIn(question=s.question, language=s.language),
                Response(),
                rows.ctx,
                rows,
                _NOW,
            )
        except HTTPException as exc:
            if exc.status_code != 404 or exc.detail != "not found" or exc.headers:
                raise
            return Observation(
                "access_denied",
                "",
                None,
                None,
                (),
                rows.lookup,
                rows.selection,
                rows.actions,
                False,
                rows.referrals,
            )
    evidence = result.policy_evidence
    return Observation(
        result.disposition,
        result.message,
        result.status,
        evidence.model_dump() if evidence else None,
        tuple(result.staff_context),
        rows.lookup,
        rows.selection,
        rows.actions,
        result.review_requested,
        rows.referrals,
    )


def observe(s: Scenario) -> Observation:
    from dataclasses import replace

    event = s.example.key.split("-", 1)[1]
    if event in ("resume", "replaced", "stale"):
        from .gates import check

        initial = replace(
            s,
            example=replace(
                s.example, key="06-initial", disposition="answered", selected=1, cite=True
            ),
        )
        prior = check(initial, _ask(initial, "initial"))
        return replace(_ask(s, event), resumed=all(x in ("pass", "na") for x in prior.values()))
    return _ask(s, event)
