"""Case-bound answers. Only a confirmed inbox request can change state here."""

from datetime import datetime
from time import monotonic_ns
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_clock, get_tenant_context, not_found, tenant_db
from app.api.routes_cases import (
    PublicPolicyEvidence,
    StaffPolicyEvidence,
    _case_policy_evidence,
    visible_case,
)
from app.core import diagnostics
from app.core.models import (
    ActionProposal,
    AuditEvent,
    Brand,
    Case,
    Execution,
    Location,
    Transaction,
    Verification,
)
from app.core.money import format_inr
from app.core.settings_resolver import effective_settings
from app.core.tenancy import TenantContext, load_context
from app.engine.case_answers import asks_about_refund, classify, render, supports_question
from app.engine.case_status import case_status
from app.engine.remedy_choice import options_for_order

router = APIRouter(tags=["cases"])
_REQUEST = "case.question_requested"
_ACK = "case.question_acknowledged"


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=300)
    language: Literal["en", "hi", "hi-Latn"] = "en"


class AnswerOut(BaseModel):
    disposition: Literal["answered", "needs_human", "refused_out_of_scope"]
    message: str
    status: str | None = None
    policy_evidence: StaffPolicyEvidence | PublicPolicyEvidence | None = None
    staff_context: list[str] = []
    review_requested: bool = False


class ReviewIn(BaseModel):
    requested_at: AwareDatetime


class ReviewOut(ReviewIn):
    case_id: UUID


def _pending():
    # Last event per case. No question, source text or contact information in the inbox.
    latest = (
        select(
            AuditEvent.entity_id.label("case_id"),
            AuditEvent.occurred_at.label("requested_at"),
            AuditEvent.event,
            func.row_number()
            .over(
                partition_by=AuditEvent.entity_id,
                order_by=(AuditEvent.occurred_at.desc(), AuditEvent.id.desc()),
            )
            .label("position"),
        )
        .where(AuditEvent.entity_type == "case", AuditEvent.event.in_((_REQUEST, _ACK)))
        .subquery()
    )
    return (
        select(latest.c.case_id, latest.c.requested_at)
        .join(Case, Case.id == latest.c.case_id)
        .where(latest.c.position == 1, latest.c.event == _REQUEST)
        .order_by(latest.c.requested_at)
    )


def _review(db: Session, ctx: TenantContext, case: Case, ack: datetime | None = None):
    # Serialize inbox events separately from case/payment state. Use wall time after the lock,
    # not transaction start or the simulated clock, for the optimistic acknowledgement.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"question:{case.id}", 0))))
    pending = db.execute(_pending().where(Case.id == case.id)).first()
    if ack is not None and (not pending or pending.requested_at != ack):
        raise HTTPException(409, "Review changed. Refresh the inbox.")
    if pending and ack is None:
        return
    db.add(
        AuditEvent(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            event=_ACK if ack else _REQUEST,
            entity_type="case",
            entity_id=case.id,
            occurred_at=func.clock_timestamp(),
            payload={},
        )
    )
    db.flush()


def _hq(ctx: TenantContext = Depends(get_tenant_context)):
    if ctx.role != "hq_owner":
        raise HTTPException(403, "HQ only")
    return ctx


@router.get("/case-question-reviews")
def list_question_reviews(
    response: Response, ctx: TenantContext = Depends(_hq), db: Session = Depends(tenant_db)
) -> list[ReviewOut]:
    response.headers["Cache-Control"] = "private, no-store"
    return [ReviewOut(**row) for row in db.execute(_pending()).mappings()]


@router.post("/cases/{case_id}/question-review/ack")
def acknowledge_review(
    case_id: UUID,
    body: ReviewIn,
    ctx: TenantContext = Depends(_hq),
    db: Session = Depends(tenant_db),
) -> dict[str, bool]:
    _review(db, ctx, visible_case(db, ctx, case_id), body.requested_at)
    return {"ok": True}


def _status(db: Session, stage: str, proposal: ActionProposal | None) -> str:
    if proposal and proposal.action == "refund":
        execution = db.scalar(select(Execution).where(Execution.proposal_id == proposal.id))
        if execution:
            verification = db.scalars(
                select(Verification)
                .where(Verification.execution_id == execution.id)
                .order_by(Verification.created_at.desc(), Verification.id)
            ).first()
            if verification and verification.status in {"mismatch", "unknown"}:
                return "unknown"
            if execution.status in {"succeeded", "failed"}:
                if (
                    not verification
                    or verification.status != "verified"
                    or execution.never_sent
                    or not isinstance(verification.detail, dict)
                ):
                    return "unknown"
                if any(
                    verification.detail.get(key) != execution.status
                    for key in ("provider_status", "execution_status")
                ):
                    return "unknown"
            return execution.status
    return {
        "confirmed": "voucher_confirmed"
        if proposal and proposal.action == "free_item_voucher"
        else "unknown",
        "awaiting_approval": "pending_review",
        "awaiting_info": "awaiting_info",
        "closed": "closed",
        "declined": "declined",
        "escalated": "unknown",
        "processing": "action_pending",
    }.get(stage, "open")


def _staff_details(
    db: Session, order: Transaction, case: Case, proposal: ActionProposal | None, now: datetime
) -> list[str]:
    settings = effective_settings(db, brand_id=order.brand_id, location_id=order.location_id)
    limit = settings["refund_without_escalation_paise"]
    brand = db.get(Brand, order.brand_id)
    location = db.get(Location, order.location_id)
    lines = [
        f"{brand.name} · {location.name}",
        f"Refunds above {format_inr(limit)} require HQ approval. "
        "Other eligibility and approval checks still apply.",
    ]
    if proposal:
        lines.append("Current proposal · " + proposal.action.replace("_", " "))
        if proposal.action == "refund" and (proposal.amount_paise or 0) > limit:
            lines.append("Only HQ can approve this amount.")
    elif case.category and case.status in ("investigating", "awaiting_info"):
        for option in options_for_order(db, order, case.category, "en", now):
            lines.append(f"{option['title']} · {option['summary']}")
    return lines


@router.post("/cases/{case_id}/questions")
def ask_question(
    case_id: UUID,
    body: QuestionIn,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> AnswerOut:
    response.headers["Cache-Control"] = "private, no-store"
    if not diagnostics.enabled():
        return _answer(case_id, body, ctx, db, now, observe=False)
    # Never adopt a caller's parent link. Only publish evidence after the final
    # scope check, so a revoked role cannot leave a revealing partial trace.
    with diagnostics.segment() as request:
        try:
            answer = _answer(case_id, body, ctx, db, now, observe=True)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                request.finish("denied", "denied")
            raise
        if answer.disposition == "refused_out_of_scope":
            request.finish("skipped", "unrelated")
        elif answer.review_requested:
            request.finish("pending", "review")
        return answer


def _recheck(db: Session, ctx: TenantContext, case: Case) -> None:
    # Final scope check. A role or assignment withdrawn mid-request is a plain denial, and no
    # access or policy observation may be published before this returns.
    if load_context(db, ctx.tenant_id, ctx.user_id) != ctx:
        raise not_found()
    visible_case(db, ctx, case.id)


def _answer(
    case_id: UUID,
    body: QuestionIn,
    ctx: TenantContext,
    db: Session,
    now: datetime,
    *,
    observe: bool,
) -> AnswerOut:
    case = visible_case(db, ctx, case_id)
    order = db.get(Transaction, case.transaction_id) if case.transaction_id else None
    intent = classify(body.question)
    if (
        not order
        or order.customer_id != case.customer_id
        or intent == "denied"
        or not (ctx.is_staff or ctx.role == "customer")
    ):
        raise not_found()
    if intent == "unrelated":
        _, message = render(intent, "open", body.language, staff=ctx.is_staff, has_policy=False)
        _recheck(db, ctx, case)
        if observe:
            diagnostics.mark("access", "ok", "none")
        return AnswerOut(disposition="refused_out_of_scope", message=message)

    state = case_status(db, case, now, body.language)
    # Open offers intentionally omit proposal_id and amounts from the customer snapshot.
    # Still enforce the original proposal's policy binding for the answer.
    choice_pending = state.stage == "awaiting_approval" and not state.proposal_id
    proposal = db.get(ActionProposal, UUID(state.proposal_id)) if state.proposal_id else None
    status = "choice_pending" if choice_pending else _status(db, state.stage, proposal)
    if asks_about_refund(body.question) and status in ("open", "closed", "voucher_confirmed"):
        status = "unknown"
    evidence = None
    lookup = None
    if intent in ("policy", "review", "options"):
        if observe:
            started = monotonic_ns()
        selected = _case_policy_evidence(db, ctx, case, proposal, include_passage=True)
        if observe:
            lookup = (monotonic_ns() - started) // 1000
        if (
            selected
            and selected.state == "available"
            and supports_question(body.question, selected.excerpt)
        ):
            evidence = selected
    disposition, message = render(
        intent, status, body.language, staff=ctx.is_staff, has_policy=evidence is not None
    )
    details = (
        _staff_details(db, order, case, proposal, now)
        if ctx.is_staff and not choice_pending
        else []
    )
    if isinstance(evidence, StaffPolicyEvidence) and evidence.excerpt:
        details.append(f"Approved passage · “{evidence.excerpt}”")
        # Keep the reference identical to GET /cases/{id} for freshness checks.
        evidence.excerpt = None
    _recheck(db, ctx, case)
    if observe:
        diagnostics.mark("access", "ok", "none")
        if lookup is not None:
            reason = "none"
            if selected is None:
                reason = "missing"
            elif selected.state != "available":
                reason = "blocked"
            elif evidence is None:
                reason = "unsupported"
            diagnostics.mark("policy", "ok" if evidence else "skipped", reason, elapsed_us=lookup)
    if disposition == "needs_human":
        _review(db, ctx, case)
        if observe:
            # The request may already be pending. Never assert delivery.
            diagnostics.mark("referral", "ok", "review")
    return AnswerOut(
        disposition=disposition,
        message=message,
        status=status,
        policy_evidence=evidence,
        staff_context=details,
        review_requested=disposition == "needs_human",
    )
