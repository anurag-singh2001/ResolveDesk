import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
    status,
)
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import Engine, and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.decision_sources import SourceOut, decision_sources
from app.api.deps import (
    get_clock,
    get_db_engine,
    get_tenant_context,
    not_found,
    require_staff,
    tenant_db,
)
from app.api.routes_approvals import DecidedBy, StaffReview, decided_by, run_execution
from app.config import get_settings
from app.core import audit, diagnostics
from app.core.i18n import case_language, normalize
from app.core.models import (
    ActionProposal,
    Approval,
    AuditEvent,
    Case,
    Customer,
    Execution,
    Location,
    ProposalOffer,
    RefundOperation,
    Transaction,
    User,
    Verification,
)
from app.core.settings_resolver import tenant_pack
from app.core.tenancy import TenantContext, load_context
from app.engine import ai_rerun, staff_decisions
from app.engine.agent_runner import resume_info, run_agents
from app.engine.approvals import not_superseded
from app.engine.case_messages import customer_messages, staff_messages
from app.engine.case_status import case_status, no_proposal_status, proposal_status
from app.engine.case_timeline import case_timeline
from app.engine.cases import (
    AlreadySent,
    CaseNotFound,
    InvalidCategory,
    NotAwaitingInfo,
    SentMismatch,
    add_reply,
    find_sent,
    open_case,
)
from app.engine.dispatch import executable
from app.engine.offer_state import REASON_WAITING, is_open, queue_reasons
from app.engine.remedy_choice import (
    ChoiceClosed,
    InvalidChoice,
    customer_language,
    options_for_order,
    set_choice,
)
from app.engine.routing import (
    NEEDS_PERSON_STATUSES,
    REASON_LABELS,
    NotAllowed,
    NotAssignable,
    NotNeedingPerson,
    reason_code,
    reassign,
)
from app.engine.staff_actions import (
    CLOSE_REASONS,
    NOTE_MAX_LENGTH,
    CaseClosed,
    PayoutInFlight,
    ReplayMismatch,
    StaffActionError,
    available_templates,
    close_case,
    send_reply,
)
from app.rag.case_policy import select_case_policy

log = logging.getLogger(__name__)
router = APIRouter(tags=["cases"])


# Plain characters only: the key becomes part of the stored one.
SEND_KEY = r"^[A-Za-z0-9-]{8,64}$"


class CaseIn(BaseModel):
    transaction_id: uuid.UUID
    # Required in deterministic mode; optional in agents mode (the classifier decides).
    category: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    # One of the option codes offered for this order and category (S7.9); optional.
    remedy_choice: str | None = Field(default=None, max_length=32)
    # One per filled-in form: a second click or a retry with the same key is the same report.
    idempotency_key: str | None = Field(default=None, pattern=SEND_KEY)


class CustomerMessageOut(BaseModel):
    at: datetime
    text: str


class CaseOut(BaseModel):
    id: uuid.UUID
    transaction_id: uuid.UUID | None
    order_ref: str | None
    category: str | None
    stage: str
    message: str
    action: str | None = None
    amount_paise: int | None = None
    proposal_id: str | None = None
    created_at: datetime


class StaffMessageOut(BaseModel):
    at: datetime
    kind: str  # template | note
    template_id: str | None
    text: str
    sender_user_id: uuid.UUID | None


class CaseCustomerOut(BaseModel):
    ref: str
    name: str
    phone: str | None
    email: str | None


class PublicPolicyEvidence(BaseModel):
    state: Literal["available", "blocked"]
    title: str | None = None
    page: int | None = None
    excerpt: str | None = None


class StaffPolicyEvidence(PublicPolicyEvidence):
    staff_key: str
    staff_version: int


def _case_policy_evidence(
    db: Session,
    ctx: TenantContext,
    case: Case,
    proposal: ActionProposal | None,
    *,
    include_passage: bool = False,
) -> StaffPolicyEvidence | PublicPolicyEvidence | None:
    """Only after visible_case. Never substitute new evidence for a historical decision."""
    # Customer offers hide the proposal and amount from the status DTO, but
    # policy disclosure must still honor that proposal's original fingerprint.
    if proposal is None:
        proposal = db.scalar(
            select(ActionProposal)
            .where(ActionProposal.case_id == case.id, not_superseded())
            .order_by(ActionProposal.created_at.desc())
            .limit(1)
        )
    selected = select_case_policy(db, case, lock=True)
    stored = proposal.validation if proposal and isinstance(proposal.validation, dict) else {}
    bound = stored.get("case_policy_fingerprint", "")
    if selected.state == "none" and not bound:
        return None
    # A concurrent role or assignment change can invalidate the initial visibility check.
    if load_context(db, ctx.tenant_id, ctx.user_id) != ctx:
        raise not_found()
    visible_case(db, ctx, case.id)
    if selected.state == "blocked" or (proposal and bound != selected.fingerprint):
        return PublicPolicyEvidence(state="blocked")
    if ctx.is_staff and selected.staff_key and selected.staff_version and selected.staff_title:
        return StaffPolicyEvidence(
            state="available",
            title=selected.staff_title,
            page=selected.page,
            excerpt=selected.excerpt if include_passage else None,
            staff_key=selected.staff_key,
            staff_version=selected.staff_version,
        )
    if ctx.role == "customer" and selected.title and selected.page and selected.excerpt:
        return PublicPolicyEvidence(
            state="available", title=selected.title, page=selected.page, excerpt=selected.excerpt
        )
    return None


class CaseDetailOut(CaseOut):
    staff_review: StaffReview | None = None
    # Staff only: who decided the remedy on this page, and when (S25.9).
    decided: DecidedBy | None = None
    policy_evidence: StaffPolicyEvidence | PublicPolicyEvidence | None = None
    # The customer's own words, oldest first. Only on GET /cases/{id}, after visible_case
    # (the owning customer or staff who can see the order); list responses omit the field.
    customer_messages: list[CustomerMessageOut] = []
    # Staff only: the case escalated for an AI failure, so "Run the AI again" applies (S7.4).
    can_rerun_ai: bool = False
    # Staff only (empty for customers, who see these in the timeline): what staff sent, and the
    # close reason once closed (S7.6).
    staff_messages: list["StaffMessageOut"] = []
    closed: bool = False
    close_reason: str | None = None
    # S8.3: which rule set the remedy amount and which policy sections it cites, in the case's
    # language (customer) or English (staff). Fixed templates and our own policy table only.
    basis: list[str] = []
    sources: list[SourceOut] = []
    # Staff only, and only after visible_case: who to contact about this case. An erased
    # customer's redacted values come through as stored. Customers never receive this field.
    customer: CaseCustomerOut | None = None


def _out(db: Session, case: Case, now: datetime, order: Transaction | None = None) -> CaseOut:
    st = case_status(db, case, now)
    if order is None and case.transaction_id:
        order = db.get(Transaction, case.transaction_id)
    return CaseOut(
        id=case.id,
        transaction_id=case.transaction_id,
        order_ref=order.external_ref if order else None,
        created_at=case.opened_at,
        category=case.category,
        stage=st.stage,
        message=st.message,
        action=st.action,
        amount_paise=st.amount_paise,
        proposal_id=st.proposal_id,
    )


# Background tasks start without the request's diagnostic parent (public contract helper).
detached = diagnostics.detached


def visible_case(db: Session, ctx: TenantContext, case_id: uuid.UUID) -> Case:
    """The case if the caller may see it, else 404 (also for other tenants: RLS)."""
    case = db.get(Case, case_id)
    if case is None:
        raise not_found()
    if ctx.role == "customer":
        # A valid case owner is insufficient if a stale link points to someone else's order.
        ownership = select(Customer.user_id).where(Customer.id == case.customer_id)
        if case.transaction_id is not None:
            ownership = ownership.join(Transaction, Transaction.customer_id == Customer.id).where(
                Transaction.id == case.transaction_id
            )
        owner = db.scalar(ownership)
        if owner != ctx.user_id:
            raise not_found()
        return case
    if ctx.role == "hq_owner":
        return case
    if (
        case.transaction_id is None
        or db.scalar(
            select(Transaction.id).where(
                Transaction.id == case.transaction_id, ctx.visible_orders()
            )
        )
        is None
    ):
        raise not_found()
    return case


@router.post("/cases", status_code=status.HTTP_201_CREATED)
def create_case(
    body: CaseIn,
    background: BackgroundTasks,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    engine: Engine = Depends(get_db_engine),
) -> CaseOut:
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers open cases")
    agents = get_settings().engine_mode == "agents"
    if body.category is None and not agents:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "category is required")
    now = datetime.now(UTC)  # a write: real time, never the dev clock
    try:
        case, proposal_id = open_case(
            db,
            ctx,
            transaction_id=body.transaction_id,
            category=body.category,
            message=body.message,
            now=now,
            remedy_choice=body.remedy_choice,
            idempotency_key=body.idempotency_key,
        )
    except AlreadySent as repeat:  # stored and started already: only say where it is
        response.status_code = status.HTTP_200_OK
        return _out(db, repeat.case, datetime.now(UTC))
    except SentMismatch as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except CaseNotFound:
        raise not_found() from None
    except InvalidChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except InvalidCategory as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    db.flush()
    # A repeat report returns the open case: only a case opened by this call starts a paid run.
    if body.category is None and case.status == "investigating" and case.opened_at == now:
        background.add_task(detached(run_agents), engine, ctx.tenant_id, case.id, body.message)
    elif case.status == "awaiting_info":  # a reply on a case waiting for it: resume its thread
        background.add_task(detached(resume_info), engine, ctx.tenant_id, case.id, body.message)
    if proposal_id is not None:  # an auto-approved remedy must actually run
        proposal = db.get(ActionProposal, proposal_id)
        approved = db.scalar(select(Approval.id).where(Approval.proposal_id == proposal_id))
        if approved is not None and executable(proposal.action):
            background.add_task(detached(run_execution), engine, ctx, proposal_id, proposal.action)
    return _out(db, case, datetime.now(UTC))


class RemedyOptionOut(BaseModel):
    code: str
    kind: str
    title: str
    summary: str
    amount_paise: int
    approval: str  # instant | team
    timing: str


class RemedyOptionsOut(BaseModel):
    options: list[RemedyOptionOut]
    choice_required: bool  # False: zero or one option, so the customer has nothing to pick
    chosen: str | None = None  # what is saved on the case; None on an order, or before a choice


class RemedyChoiceIn(BaseModel):
    option: str = Field(min_length=1, max_length=32)


def _visible_order(db: Session, ctx: TenantContext, order_id: uuid.UUID) -> Transaction:
    """The order if the caller may see it (their own, for a customer), else 404."""
    order = db.scalar(select(Transaction).where(Transaction.id == order_id, ctx.visible_orders()))
    if order is None:
        raise not_found()
    return order


def _options_out(db: Session, ctx: TenantContext, order: Transaction, category: str, now: datetime):
    options = options_for_order(db, order, category, customer_language(db, ctx), now)
    return RemedyOptionsOut(options=options, choice_required=len(options) > 1)


@router.get("/orders/{order_id}/remedy-options")
def order_remedy_options(
    order_id: uuid.UUID,
    category: str = Query(min_length=1, max_length=64),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> RemedyOptionsOut:
    """What a customer may choose for this category on their own order. Another customer's or
    tenant's order is a 404; the amounts are computed here, never taken from the client."""
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers only")
    if category not in tenant_pack(db).issue_categories:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown category")
    return _options_out(db, ctx, _visible_order(db, ctx, order_id), category, now)


@router.get("/cases/{case_id}/remedy-options")
def case_remedy_options(
    case_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> RemedyOptionsOut:
    """The same options for a case that is still undecided; empty once a proposal exists."""
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers only")
    case = visible_case(db, ctx, case_id)
    has_proposal = db.scalar(select(ActionProposal.id).where(ActionProposal.case_id == case.id))
    if (
        case.status not in ("investigating", "awaiting_info")
        or has_proposal is not None
        or case.category is None
        or case.transaction_id is None
    ):
        return RemedyOptionsOut(options=[], choice_required=False)
    out = _options_out(db, ctx, _visible_order(db, ctx, case.transaction_id), case.category, now)
    if any(o.code == case.remedy_choice for o in out.options):
        out.chosen = case.remedy_choice
    return out


@router.put("/cases/{case_id}/remedy-choice")
def put_remedy_choice(
    case_id: uuid.UUID,
    body: RemedyChoiceIn,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> CaseOut:
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers only")
    case = visible_case(db, ctx, case_id)  # someone else's / another tenant's case: 404
    try:
        set_choice(db, ctx, case.id, body.option)
    except ChoiceClosed as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except InvalidChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return _out(db, case, datetime.now(UTC))


def _resume_after_reply(
    engine: Engine, tenant_id: uuid.UUID, case_id: uuid.UUID, message: str
) -> None:
    """Background task for a reply. The reply is already stored; if the graph did not pick
    it up, say so (the sweeper re-drives it or escalates the case)."""
    out = resume_info(engine, tenant_id, case_id, message)
    if out.get("outcome") == "skipped":
        log.warning(
            "reply on case %s did not resume the workflow (%s); the sweeper will retry",
            case_id,
            out.get("reason"),
        )


class ReplyIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, pattern=SEND_KEY)


class SentOut(BaseModel):
    case_id: uuid.UUID


@router.get("/customer/sent/{key}")
def customer_sent(
    response: Response,
    key: str = Path(pattern=SEND_KEY),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> SentOut:
    """Did the caller's own report or reply with this key arrive? The page asks after a lost
    answer. Someone else's key looks the same as one never used: 404."""
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers only")
    response.headers["Cache-Control"] = "private, no-store"
    found = find_sent(db, ctx, key)
    if found is None:
        raise not_found()
    return SentOut(case_id=visible_case(db, ctx, found[0].id).id)


@router.post("/cases/{case_id}/messages", status_code=status.HTTP_201_CREATED)
def add_case_message(
    case_id: uuid.UUID,
    body: ReplyIn,
    background: BackgroundTasks,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    engine: Engine = Depends(get_db_engine),
) -> CaseOut:
    """The customer answers a needs-info question on their own case; the case then continues."""
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers reply on their cases")
    case = visible_case(db, ctx, case_id)  # someone else's / another tenant's case: 404
    now = datetime.now(UTC)  # a write: real time, never the dev clock
    try:
        add_reply(db, ctx, case, body.message, now, body.idempotency_key)
    except AlreadySent as repeat:
        response.status_code = status.HTTP_200_OK
        return _out(db, repeat.case, now)
    except (NotAwaitingInfo, SentMismatch) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.flush()
    if get_settings().engine_mode == "agents":  # the graph re-reads the whole conversation
        background.add_task(
            detached(_resume_after_reply), engine, ctx.tenant_id, case.id, body.message
        )
    return _out(db, case, now)


class CustomerUpdate(BaseModel):
    update_id: uuid.UUID
    case_id: uuid.UUID
    transaction_id: uuid.UUID | None
    order_ref: str | None
    updated_at: datetime
    stage: str
    message: str
    action: str | None
    amount_paise: int | None
    awaiting_choice: bool


@router.get("/customer/updates")
def customer_updates(
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[CustomerUpdate]:
    """Latest customer-safe status per own case, newest update first."""
    if ctx.role != "customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers only")
    response.headers["Cache-Control"] = "private, no-store"
    # Keep the proposal, approval and latest provider verification in one database snapshot.
    latest = (
        select(ActionProposal.id)
        .where(ActionProposal.case_id == Case.id, not_superseded())
        .order_by(ActionProposal.created_at.desc(), ActionProposal.id)
        .correlate(Case)
        .limit(1)
        .scalar_subquery()
    )
    check = (
        select(Verification.id)
        .where(Verification.execution_id == Execution.id)
        .order_by(Verification.created_at.desc(), Verification.id)
        .correlate(Execution)
        .limit(1)
        .scalar_subquery()
    )
    selected_at = (
        select(ProposalOffer.chosen_at)
        .where(ProposalOffer.new_proposal_id == ActionProposal.id, ProposalOffer.case_id == Case.id)
        .correlate(Case, ActionProposal)
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(
            Case,
            Customer.preferred_language,
            Transaction.external_ref,
            ActionProposal,
            ProposalOffer,
            Approval,
            Execution,
            Verification,
            RefundOperation.status,
            selected_at,
        )
        .select_from(Case)
        .join(Customer, Customer.id == Case.customer_id)
        .outerjoin(
            Transaction,
            and_(Transaction.id == Case.transaction_id, Transaction.customer_id == Customer.id),
        )
        .where(
            Customer.user_id == ctx.user_id,
            or_(Case.transaction_id.is_(None), Transaction.id.is_not(None)),
        )
        .outerjoin(ActionProposal, ActionProposal.id == latest)
        .outerjoin(
            ProposalOffer,
            and_(ProposalOffer.proposal_id == ActionProposal.id, ProposalOffer.case_id == Case.id),
        )
        .outerjoin(Approval, Approval.proposal_id == ActionProposal.id)
        .outerjoin(Execution, Execution.proposal_id == ActionProposal.id)
        .outerjoin(Verification, Verification.id == check)
        .outerjoin(RefundOperation, RefundOperation.proposal_id == ActionProposal.id)
    )
    updates = []
    wall_clock = datetime.now(UTC)
    for (
        case,
        preferred,
        ref,
        proposal,
        offer,
        approval,
        execution,
        verification,
        ledger,
        chosen_at,
    ) in db.execute(query):
        lang = normalize(case.language or preferred)
        waiting = approval is None and offer is not None and is_open(offer, wall_clock)
        if proposal is None:
            state = no_proposal_status(db, case, lang)
        else:
            state = proposal_status(
                case,
                proposal,
                approval,
                execution,
                verification.status if verification else None,
                ledger,
                waiting,
                now,
                lang,
            )
        timestamps = [case.opened_at, case.updated_at]
        if proposal:
            timestamps.append(proposal.created_at)
        if offer:
            timestamps.append(offer.asked_at)
            if not offer.closed_reason and offer.expires_at <= wall_clock and not approval:
                timestamps.append(offer.expires_at)
        if approval:
            timestamps.append(approval.decided_at)
        if execution:
            timestamps.append(execution.updated_at)
        if verification:
            timestamps.append(verification.created_at)
        # Match the confirmed event shown in case history. Verification gates visibility,
        # but a later recheck must not change the time of the provider event.
        if state.stage == "confirmed" and execution and approval and proposal:
            timestamps = [
                case.opened_at,
                chosen_at or proposal.created_at,
                approval.decided_at,
                execution.updated_at,
            ]
        # A read receipt survives polling and language changes. Internal assignments do not
        # generate a new alert. A new proposal with the same amount still has its own identity.
        identity = (
            state.stage,
            state.proposal_id,
            offer.id if offer else None,
            waiting,
            case.close_reason,
            case.updated_at if proposal is None else None,
        )
        updates.append(
            CustomerUpdate(
                update_id=uuid.uuid5(case.id, str(identity)),
                case_id=case.id,
                transaction_id=case.transaction_id,
                order_ref=ref,
                updated_at=max(timestamps),
                stage=state.stage,
                message=state.message,
                action=state.action,
                amount_paise=state.amount_paise,
                awaiting_choice=waiting,
            )
        )
    return sorted(updates, key=lambda u: (u.updated_at, u.case_id), reverse=True)


@router.get("/cases")
def list_cases(
    limit: int = Query(50, ge=1, le=200),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[CaseOut]:
    """Customers: their own cases. hq_owner: all. Scoped staff: cases on orders in scope."""
    query = select(Case).order_by(Case.opened_at.desc(), Case.id).limit(limit)
    if ctx.role == "customer":
        own = select(Customer.id).where(Customer.user_id == ctx.user_id)
        linked = select(Transaction.id).where(Transaction.customer_id == Case.customer_id)
        query = query.where(
            Case.customer_id.in_(own),
            Case.transaction_id.is_(None) | Case.transaction_id.in_(linked),
        )
    elif ctx.role != "hq_owner":
        visible = select(Transaction.id).where(ctx.visible_orders())
        query = query.where(Case.transaction_id.in_(visible))
    cases = list(db.scalars(query))
    # One query for every order, instead of one per row: db.get() in _out then finds each in the
    # dict that is passed to _out. (Each query is a round trip to the remote database.)
    order_ids = {c.transaction_id for c in cases if c.transaction_id}
    orders = (
        {o.id: o for o in db.scalars(select(Transaction).where(Transaction.id.in_(order_ids)))}
        if order_ids
        else {}
    )
    return [_out(db, case, now, orders.get(case.transaction_id)) for case in cases]


class QueueItemOut(BaseModel):
    case_id: uuid.UUID
    order_ref: str | None
    location_name: str | None
    category: str | None
    status: str
    reason_kind: Literal["escalated", "awaiting_approval"]
    reason_code: str
    reason: str  # the fixed label for reason_code, never stored or customer text
    waiting_since: datetime
    waiting_seconds: int
    owner_user_id: uuid.UUID | None
    owner_name: str | None
    owned_by_me: bool
    language: str
    amount_paise: int | None = None
    proposal_id: uuid.UUID | None = None
    action: str | None = None
    risk: str | None = None


@router.get("/cases/queue")
def cases_to_handle(
    reason: Literal["escalated", "awaiting_approval"] | None = None,
    category: str | None = Query(None, max_length=64),
    owned_by_me: bool = False,
    limit: int = Query(100, ge=1, le=200),
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[QueueItemOut]:
    """Cases that need a person, in the caller's scope (manager: own outlets; franchisee:
    theirs; HQ: all), oldest wait first. Scope reuses the orders scope, so an out-of-scope or
    other-tenant case is simply absent."""
    wanted = (reason,) if reason else NEEDS_PERSON_STATUSES
    query = (
        select(Case, Transaction.external_ref, Location.name)
        .outerjoin(Transaction, Transaction.id == Case.transaction_id)
        .outerjoin(Location, Location.id == Transaction.location_id)
        .where(Case.status.in_(wanted))
    )
    if ctx.role != "hq_owner":
        query = query.where(and_(Transaction.id.is_not(None), ctx.visible_orders()))
    if category is not None:
        query = query.where(Case.category == category)
    if owned_by_me:
        query = query.where(Case.owner_user_id == ctx.user_id)
    rows = db.execute(query).all()
    ids = [c.id for c, _, _ in rows]
    escalated_at: dict[uuid.UUID, tuple[datetime, str, str, bool]] = {}
    for ev in db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.entity_id.in_(ids), AuditEvent.event.in_(("case.escalated", "case.escalate"))
        )
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
    ):
        escalated_at[ev.entity_id] = (
            ev.occurred_at,
            ev.event,
            str(ev.payload.get("reason") or ""),
            ev.event == "case.escalated" and ai_rerun.is_ai_failure(ev.payload),
        )
    approved_cases = set(
        db.scalars(
            select(ActionProposal.case_id)
            .join(Approval, Approval.proposal_id == ActionProposal.id)
            .where(ActionProposal.case_id.in_(ids))
        )
    )
    pending: dict[uuid.UUID, ActionProposal] = {}
    for proposal in db.scalars(
        select(ActionProposal)
        .outerjoin(Approval, Approval.proposal_id == ActionProposal.id)
        .where(ActionProposal.case_id.in_(ids), Approval.id.is_(None), not_superseded())
        .order_by(ActionProposal.created_at, ActionProposal.id)
    ):
        pending[proposal.case_id] = proposal
    # S8.10: a case whose customer is being asked is not in the queue yet; one that came back
    # (the customer chose, or ran out of time) says so.
    by_proposal = queue_reasons(db, [p.id for p in pending.values()], datetime.now(UTC))
    offer_reason = {case_id: by_proposal.get(p.id) for case_id, p in pending.items()}
    rows = [r for r in rows if offer_reason.get(r[0].id) != REASON_WAITING]
    owner_ids = {c.owner_user_id for c, _, _ in rows if c.owner_user_id}
    # An erased user's account is dead (DPDP): never show their name on a case.
    names = {
        uid: name if erased is None else "Former staff member"
        for uid, name, erased in db.execute(
            select(User.id, User.display_name, User.erased_at).where(User.id.in_(owner_ids))
        ).all()
    }
    langs = dict(
        db.execute(
            select(Customer.id, Customer.preferred_language).where(
                Customer.id.in_({c.customer_id for c, _, _ in rows})
            )
        ).all()
    )
    items = []
    for case, order_ref, location_name in rows:
        kind = "awaiting_approval" if case.status == "awaiting_approval" else "escalated"
        proposal = pending.get(case.id)
        if kind == "awaiting_approval":
            since = proposal.created_at if proposal else case.opened_at
            code = offer_reason.get(case.id) or reason_code(
                case.status, case.category, None, "", False
            )
        else:
            since, event, raw, ai_failed = escalated_at.get(
                case.id, (case.opened_at, None, "", False)
            )
            code = reason_code(
                case.status, case.category, event, raw, case.id in approved_cases, ai_failed
            )
        items.append(
            QueueItemOut(
                case_id=case.id,
                order_ref=order_ref,
                location_name=location_name,
                category=case.category,
                status=case.status,
                reason_kind=kind,
                reason_code=code,
                reason=REASON_LABELS[code],
                waiting_since=since,
                waiting_seconds=max(0, int((now - since).total_seconds())),
                owner_user_id=case.owner_user_id,
                owner_name=names.get(case.owner_user_id),
                owned_by_me=case.owner_user_id == ctx.user_id,
                language=langs.get(case.customer_id) or "en",
                amount_paise=proposal.amount_paise if proposal else None,
                proposal_id=proposal.id if proposal else None,
                action=proposal.action if proposal else None,
                risk=proposal.risk if proposal else None,
            )
        )
    items.sort(key=lambda i: (i.waiting_since, str(i.case_id)))
    return items[:limit]


class OwnerIn(BaseModel):
    user_id: uuid.UUID


class OwnerOut(BaseModel):
    case_id: uuid.UUID
    owner_user_id: uuid.UUID


@router.post("/cases/{case_id}/owner")
def set_case_owner(
    case_id: uuid.UUID,
    body: OwnerIn,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> OwnerOut:
    """Hand a case that needs a person to another staff member who can see its outlet.
    Franchisee owners (their outlets) and HQ only; a case out of scope is a 404 first.
    This changes who is responsible, never who may approve (approvals.decide)."""
    case = visible_case(db, ctx, case_id)
    try:
        reassign(db, ctx, case, body.user_id, datetime.now(UTC))
    except NotAllowed as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from None
    except NotNeedingPerson as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except NotAssignable as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return OwnerOut(case_id=case.id, owner_user_id=body.user_id)


CONTACT_VIEW_WINDOW = timedelta(hours=1)


def _audit_contact_view(db: Session, ctx: TenantContext, case: Case) -> None:
    """Who saw this customer's phone and email. One row per person, case and hour, because the
    page polls. The row names the case only, never the details themselves."""
    key = f"case-contact:{ctx.tenant_id}:{case.id}:{ctx.user_id}"
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    seen = db.scalar(
        select(func.count()).where(
            AuditEvent.event == "case.customer_details_viewed",
            AuditEvent.entity_id == case.id,
            AuditEvent.actor_id == str(ctx.user_id),
            AuditEvent.occurred_at >= func.now() - CONTACT_VIEW_WINDOW,
        )
    )
    if seen:
        return
    audit.record(
        db,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event="case.customer_details_viewed",
        entity_type="case",
        entity_id=case.id,
        payload={},
    )


@router.get("/cases/{case_id}")
def get_case(
    case_id: uuid.UUID,
    response: Response,
    # Staff screens that only need the status (the approval card) pass contact=false: the
    # customer block is then left out, so no contact view happens and none is audited.
    contact: bool = Query(True),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> CaseDetailOut:
    case = visible_case(db, ctx, case_id)
    response.headers["Cache-Control"] = "private, no-store"
    staff_msgs = (
        []
        if ctx.role == "customer"
        else [
            StaffMessageOut(
                at=m.sent_at,
                kind=m.kind or "template",
                template_id=m.template_id,
                text=m.body,
                sender_user_id=m.sender_user_id,
            )
            for m in staff_messages(db, case.id)
        ]
    )
    out = _out(db, case, now)
    # case_status just loaded this proposal into the session, so db.get answers from the
    # identity map (no second query).
    proposal = db.get(ActionProposal, uuid.UUID(out.proposal_id)) if out.proposal_id else None
    lang = case_language(db, case) if ctx.role == "customer" else "en"
    why = decision_sources(db, ctx, proposal, lang) if proposal is not None else None
    person = db.get(Customer, case.customer_id) if ctx.role != "customer" and contact else None
    if person is not None:
        _audit_contact_view(db, ctx, case)
    review = None
    if ctx.is_staff and proposal and out.stage == "awaiting_approval":
        reasons = queue_reasons(db, [proposal.id], datetime.now(UTC))
        owner = db.get(User, case.owner_user_id) if case.owner_user_id else None
        review = StaffReview(
            customer_chose=reasons.get(proposal.id) == "customer_chose",
            proposed_by_me=proposal.proposed_by == ctx.user_id,
            owner_name=owner.display_name if owner and owner.erased_at is None else None,
        )
    return CaseDetailOut(
        staff_review=review,
        decided=decided_by(db, ctx, proposal.id) if ctx.is_staff and proposal else None,
        **out.model_dump(),
        policy_evidence=_case_policy_evidence(db, ctx, case, proposal),
        basis=why.basis if why else [],
        sources=why.sources if why else [],
        customer_messages=[
            CustomerMessageOut(at=at, text=text) for at, text in customer_messages(db, case.id)
        ],
        can_rerun_ai=ctx.is_staff and ai_rerun.can_rerun(db, case),
        staff_messages=staff_msgs,
        closed=case.status == "closed",
        close_reason=case.close_reason,
        customer=(
            CaseCustomerOut(
                ref=person.external_ref, name=person.name, phone=person.phone, email=person.email
            )
            if person
            else None
        ),
    )


class TemplateOut(BaseModel):
    id: str
    label: str
    preview: str  # the text as the customer will read it, in the case language


class CloseReasonOut(BaseModel):
    id: str
    label: str


class ReplyTemplatesOut(BaseModel):
    language: str
    templates: list[TemplateOut]
    close_reasons: list[CloseReasonOut]
    note_max_length: int
    closed: bool


@router.get("/cases/{case_id}/reply-templates")
def reply_templates(
    case_id: uuid.UUID,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> ReplyTemplatesOut:
    """The replies staff may send on this case, previewed in the case language. A template
    that would state a fact the case does not have (a refund being processed) is absent."""
    case = visible_case(db, ctx, case_id)
    return ReplyTemplatesOut(
        language=case_language(db, case),
        templates=[
            TemplateOut(id=o.id, label=o.label, preview=o.preview)
            for o in available_templates(db, case, now)
        ],
        close_reasons=[CloseReasonOut(id=k, label=v) for k, v in CLOSE_REASONS.items()],
        note_max_length=NOTE_MAX_LENGTH,
        closed=case.status == "closed",
    )


class StaffReplyIn(BaseModel):
    template_id: str = Field(min_length=1, max_length=48)
    note: str | None = Field(default=None, max_length=1000)
    # One per form submit; a double click or retry with the same key stores one message.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)


class StaffReplyOut(BaseModel):
    sent: bool  # False: this submit was already stored


def _staff_error(exc: StaffActionError) -> HTTPException:
    if isinstance(exc, (CaseClosed, PayoutInFlight, ReplayMismatch)):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


@router.post("/cases/{case_id}/staff-reply")
def staff_reply(
    case_id: uuid.UUID,
    body: StaffReplyIn,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
    clock: datetime = Depends(get_clock),
) -> StaffReplyOut:
    case = visible_case(db, ctx, case_id)  # out of scope / other tenant: 404
    try:
        sent = send_reply(
            db,
            ctx,
            case,
            template_id=body.template_id,
            note=body.note,
            idempotency_key=body.idempotency_key,
            now=datetime.now(UTC),  # a write: real time, never the dev clock
            clock=clock,  # status checks use the same clock as the template list
        )
    except StaffActionError as exc:
        raise _staff_error(exc) from None
    return StaffReplyOut(sent=sent)


class CloseIn(BaseModel):
    reason: str = Field(min_length=1, max_length=24)


class CloseOut(BaseModel):
    case_id: uuid.UUID
    status: str
    close_reason: str


@router.post("/cases/{case_id}/close")
def close(
    case_id: uuid.UUID,
    body: CloseIn,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> CloseOut:
    """Close a case with a reason. 409 if already closed or a remedy is still undecided or
    unfinished (closing must not strand a payout)."""
    case = visible_case(db, ctx, case_id)
    try:
        close_case(db, ctx, case, reason=body.reason, now=datetime.now(UTC))
    except StaffActionError as exc:
        raise _staff_error(exc) from None
    return CloseOut(case_id=case.id, status=case.status, close_reason=body.reason)


class TimelineStepOut(BaseModel):
    at: datetime
    stage: str
    title: str
    text: str


@router.get("/cases/{case_id}/timeline")
def get_case_timeline(
    case_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[TimelineStepOut]:
    """Customer-safe steps, oldest first; same visibility as GET /cases/{id}."""
    case = visible_case(db, ctx, case_id)
    return [
        TimelineStepOut(at=s.at, stage=s.stage, title=s.title, text=s.text)
        for s in case_timeline(
            db,
            case,
            now,
            language="en" if ctx.role != "customer" else None,
            staff=ctx.role != "customer",
        )
    ]


class EventOut(BaseModel):
    occurred_at: datetime
    actor_type: str
    event: str
    payload: dict


@router.get("/cases/{case_id}/events")
def case_events(
    case_id: uuid.UUID,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> list[EventOut]:
    """Redacted timeline for staff (payloads were redacted when written)."""
    case = visible_case(db, ctx, case_id)
    proposal_ids = select(ActionProposal.id).where(ActionProposal.case_id == case.id)
    rows = db.scalars(
        select(AuditEvent)
        .where(or_(AuditEvent.entity_id == case.id, AuditEvent.entity_id.in_(proposal_ids)))
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
    )
    return [
        EventOut(
            occurred_at=r.occurred_at, actor_type=r.actor_type, event=r.event, payload=r.payload
        )
        for r in rows
    ]


class RerunOut(BaseModel):
    status: str  # "started" | "already_running"


@router.post("/cases/{case_id}/rerun-ai", status_code=status.HTTP_202_ACCEPTED)
def rerun_ai(
    case_id: uuid.UUID,
    background: BackgroundTasks,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
    engine: Engine = Depends(get_db_engine),
) -> RerunOut:
    """Staff re-run the AI on a case that escalated because the AI was unavailable. The case
    is claimed under a row lock (a double click starts one run); the run itself is a
    background task, after this request is done, so no model call happens in a transaction."""
    case = visible_case(db, ctx, case_id)  # out of scope / other tenant: 404
    outcome = ai_rerun.request_rerun(
        engine, ctx.tenant_id, case.id, trigger="staff", actor_id=ctx.user_id
    )
    if outcome == ai_rerun.NOT_ELIGIBLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "the case did not escalate for an AI failure")
    if outcome == ai_rerun.STARTED:
        background.add_task(
            detached(ai_rerun.run_requested), engine, ctx.tenant_id, case.id, "staff"
        )
    return RerunOut(status=outcome)


class StaffRemedyOptionOut(BaseModel):
    action: str
    min_paise: int
    max_paise: int


class StaffRemedyOptionsOut(BaseModel):
    categories: list[str]
    category: str | None
    options: list[StaffRemedyOptionOut]
    note: str | None


def _staff_case_needing_person(db: Session, ctx: TenantContext, case_id: uuid.UUID) -> Case:
    """Scope first (404 for out-of-scope and other-tenant cases), then 409 when the case is
    not waiting for a person. Customers never get here (require_staff: 403)."""
    case = visible_case(db, ctx, case_id)
    try:
        staff_decisions.require_person_needed(db, case)
    except staff_decisions.NotNeedingPerson as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    return case


@router.get("/cases/{case_id}/staff-remedy-options")
def get_remedy_options(
    case_id: uuid.UUID,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> StaffRemedyOptionsOut:
    """The category list and the remedies the vertical pack's rules allow for this case now,
    with the amount range in paise. Staff in scope only, on a case that needs a person."""
    case = _staff_case_needing_person(db, ctx, case_id)
    found = staff_decisions.remedy_options(db, case)
    return StaffRemedyOptionsOut(
        categories=found.categories,
        category=found.category,
        options=[StaffRemedyOptionOut(**vars(o)) for o in found.options],
        note=found.note,
    )


class CategoriseIn(BaseModel):
    category: str = Field(min_length=1, max_length=64)


@router.post("/cases/{case_id}/categorise")
def categorise_case(
    case_id: uuid.UUID,
    body: CategoriseIn,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> StaffRemedyOptionsOut:
    case = _staff_case_needing_person(db, ctx, case_id)
    try:
        case = staff_decisions.categorise(db, ctx, case, body.category, datetime.now(UTC))
    except staff_decisions.NotNeedingPerson as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except staff_decisions.InvalidChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return get_remedy_options(case_id, ctx, db)


class ProposeIn(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    amount_paise: StrictInt | None = None  # integer paise; a client value is only a proposal


class ProposedOut(BaseModel):
    proposal_id: uuid.UUID
    case_id: uuid.UUID
    action: str
    amount_paise: int | None
    created: bool
    status: Literal["awaiting_approval", "approved", "executed", "rejected", "expired"]
    needs_hq: bool


@router.post("/cases/{case_id}/propose")
def propose_remedy(
    case_id: uuid.UUID,
    body: ProposeIn,
    response: Response,
    ctx: TenantContext = Depends(require_staff),
    db: Session = Depends(tenant_db),
) -> ProposedOut:
    """Staff pick a remedy for a case that needs a person. It becomes an ordinary proposal
    (same checks, same approval, same executor as the AI's); nothing is paid here."""
    case = visible_case(db, ctx, case_id)  # 404 first; a repeat of an earlier request is fine
    try:
        out = staff_decisions.propose(
            db, ctx, case, action=body.action, amount_paise=body.amount_paise, now=datetime.now(UTC)
        )
    except staff_decisions.NotNeedingPerson as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except staff_decisions.InvalidChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    proposal = out.proposal  # a person proposed it, so it always waits for another person
    response.status_code = status.HTTP_201_CREATED if out.created else status.HTTP_200_OK
    return ProposedOut(
        proposal_id=proposal.id,
        case_id=case.id,
        action=proposal.action,
        amount_paise=proposal.amount_paise,
        created=out.created,
        status=out.state,
        needs_hq=bool(out.checks.get("needs_hq")),
    )
