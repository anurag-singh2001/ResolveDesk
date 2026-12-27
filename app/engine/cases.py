"""Case lifecycle for the no-LLM path: open -> propose -> (auto)approve -> execute -> verify."""

import hashlib
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit, events
from app.core.language import observe as observe_language
from app.core.models import Case, Customer, Ticket, TicketMessage, Transaction, User
from app.core.settings_resolver import tenant_pack
from app.core.tenancy import TenantContext
from app.engine import lifecycle
from app.engine.remedy_choice import check_choice, record_choice
from app.engine.resolver import propose_for_case

OPEN_STATUSES = ("open", "investigating", "awaiting_info", "awaiting_approval", "executing")
MAX_CUSTOMER_MESSAGES = 50  # on one case through repeat reports


UNCLASSIFIED = "unknown"  # ticket category until the agent pipeline classifies the case


def lock_customer(session: Session, where, user_id: uuid.UUID) -> Customer:
    """Lock the customer row so a case write and an erasure of that customer
    (data_rights.run_erasure holds the row FOR UPDATE) serialize: either the erasure waits and
    then sees this case, or this write waits and then finds the account erased.

    FOR UPDATE, not FOR SHARE: approvals.auto_decide later takes the same row FOR UPDATE in
    the same transaction, and a share-then-exclusive upgrade deadlocks two concurrent cases of
    one customer. Lock order everywhere: case (if any) before customer, as the graph does."""
    customer = session.scalar(select(Customer).where(where).with_for_update())
    erased = session.scalar(select(User.erased_at).where(User.id == user_id))
    if customer is None or erased is not None:
        raise CaseNotFound("account not found")
    return customer


class CaseError(Exception):
    code = "case_error"


class CaseNotFound(CaseError):
    code = "not_found"


class InvalidCategory(CaseError):
    code = "invalid_category"


class NotAwaitingInfo(CaseError):
    code = "not_awaiting_info"


class AlreadySent(CaseError):
    """The same send again (a second click, or a retry after a lost answer): nothing is stored."""

    code = "already_sent"

    def __init__(self, case: Case):
        super().__init__("already sent")
        self.case = case


class SentMismatch(CaseError):
    code = "sent_mismatch"


def _send_prefix(user_id: uuid.UUID, key: str) -> str:
    return f"customer:{user_id}:{key}:"


def _send_key(user_id: uuid.UUID, key: str | None, *content: object) -> str | None:
    """What is stored on the message: the key bound to what was sent (as staff replies do)."""
    if key is None:
        return None
    digest = hashlib.sha256(repr(content).encode()).hexdigest()[:16]
    return _send_prefix(user_id, key) + digest


def find_sent(session: Session, ctx: TenantContext, key: str) -> tuple[Case, str] | None:
    """The case this customer's own send with `key` landed on, and the stored key. A report and a
    reply share one key space, so one lookup answers "did it arrive?" for both."""
    row = session.execute(
        select(Case, TicketMessage.idempotency_key)
        .join(Ticket, Ticket.case_id == Case.id)
        .join(TicketMessage, TicketMessage.ticket_id == Ticket.id)
        .where(
            TicketMessage.author == "customer",
            TicketMessage.idempotency_key.startswith(
                _send_prefix(ctx.user_id, key), autoescape=True
            ),
        )
        .limit(1)
    ).first()
    return (row[0], row[1]) if row is not None else None


def _refuse_repeat(session: Session, ctx: TenantContext, key: str | None, stored: str | None):
    """Call under the lock that serialises the send, so a repeat sees the first one."""
    if key is None or (found := find_sent(session, ctx, key)) is None:
        return
    if found[1] != stored:
        raise SentMismatch("this was already sent with different details")
    raise AlreadySent(found[0])


def open_case(
    session: Session,
    ctx: TenantContext,
    *,
    transaction_id: uuid.UUID,
    category: str | None,
    message: str,
    now: datetime,
    remedy_choice: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[Case, uuid.UUID | None]:
    """A customer opens a case on one of THEIR orders. Returns (case, proposal id or None).

    The order id comes from the request, so ownership is checked server-side through the
    caller's own customer record (hard rule 8): anything else looks like "not found".
    A repeat with the same idempotency_key raises AlreadySent with the first case, even if that
    case has closed since; without it, a late retry would open a second one.
    """
    if ctx.role != "customer":
        raise CaseNotFound("only customers open cases")
    if category is not None and category not in tenant_pack(session).issue_categories:
        raise InvalidCategory(f"unknown category {category!r}")
    # Lock the order row: two simultaneous reports can't both open a case for it.
    order = session.scalar(
        select(Transaction)
        .where(Transaction.id == transaction_id, ctx.visible_orders())
        .with_for_update()
    )
    if order is None:
        raise CaseNotFound("order not found")
    # Before the choice is checked: the first send may have used up the options.
    sent_key = _send_key(ctx.user_id, idempotency_key, order.id, category, message, remedy_choice)
    _refuse_repeat(session, ctx, idempotency_key, sent_key)
    if remedy_choice is not None:  # an option the rule offers for this order, else 422
        check_choice(session, order, category, remedy_choice)
    # Lock order everywhere: case (if any) before customer (approvals.decide, auto_decide,
    # add_reply and the graph do the same); the reverse order here could deadlock with them.
    # So find the open case without a lock, lock it, then lock the customer. The order row
    # lock above serialises every case opening on this order, so no other open case can
    # appear meanwhile; the found one may only have moved on, which is re-checked below.
    existing = None
    customer_id = session.scalar(select(Customer.id).where(Customer.user_id == ctx.user_id))
    if customer_id is not None:
        existing_id = session.scalar(
            select(Case.id).where(
                Case.customer_id == customer_id,
                Case.transaction_id == order.id,
                Case.status.in_(OPEN_STATUSES),
            )
        )
        if existing_id is not None:
            existing = session.scalar(
                select(Case)
                .where(Case.id == existing_id)
                .with_for_update()  # observe_language writes language/language_pending
                .execution_options(populate_existing=True)
            )
    customer = lock_customer(session, Customer.user_id == ctx.user_id, ctx.user_id)
    if existing is not None and (
        existing.status not in OPEN_STATUSES or existing.customer_id != customer.id
    ):
        existing = None  # closed while we waited for its lock: open a new case
    if existing is not None:  # a retry or a second report: same case, no new proposal
        ticket_id = session.scalar(select(Ticket.id).where(Ticket.case_id == existing.id))
        if ticket_id is not None:  # keep what the customer said, on the same thread
            observe_language(session, existing, message)
            held = session.scalar(
                select(func.count())
                .select_from(TicketMessage)
                .where(TicketMessage.ticket_id == ticket_id)
            )
            if held < MAX_CUSTOMER_MESSAGES:  # a loop of repeats can't grow the case for ever
                session.add(
                    TicketMessage(
                        tenant_id=ctx.tenant_id,
                        ticket_id=ticket_id,
                        author="customer",
                        body=message,
                        sent_at=now,
                        idempotency_key=sent_key,
                    )
                )
        return existing, None

    case = Case(
        id=uuid.uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=customer.id,
        transaction_id=order.id,
        category=category,
        status="investigating",
        channel="app",
        opened_at=now,
        remedy_choice=remedy_choice,
    )
    session.add(case)
    session.flush()
    if remedy_choice is not None:
        record_choice(session, ctx, case, remedy_choice)
    # Language from the first message. In agents mode (no category yet) the classifier's own
    # answer decides unless the text is plainly Devanagari; the form path has no model call.
    observe_language(session, case, message, allow_heuristic=category is not None)
    ticket = Ticket(
        id=uuid.uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=customer.id,
        transaction_id=order.id,
        case_id=case.id,
        category=category or UNCLASSIFIED,  # the classifier sets it (agents mode)
        status="open",
        channel="app",
        opened_at=now,
    )
    session.add(ticket)
    session.flush()
    session.add(
        TicketMessage(
            tenant_id=ctx.tenant_id,
            ticket_id=ticket.id,
            author="customer",
            body=message,
            sent_at=now,
            idempotency_key=sent_key,
        )
    )
    audit.record(
        session,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event="case.opened",
        entity_type="case",
        entity_id=case.id,
        payload={"category": category, "message": message},
    )
    events.emit(session, ctx.tenant_id, "case.opened", case.id, {"category": category})

    if category is None:  # free text: the agent pipeline classifies and proposes (graph)
        return case, None
    remedy, proposal_id = propose_for_case(session, ctx, case)
    if proposal_id is None:
        case.status = "escalated" if remedy.outcome == "escalate" else "resolved"
        if case.status == "escalated":
            events.emit(session, ctx.tenant_id, "case.escalated", case.id,
                        {"reason": remedy.reason[:200]})  # fmt: skip
    else:
        lifecycle.proposal_made(session, ctx.tenant_id, case, proposal_id, now)
    audit.record(
        session,
        ctx.tenant_id,
        actor_type="system",
        actor_id=None,
        event=f"case.{remedy.outcome}",
        entity_type="case",
        entity_id=case.id,
        payload={"reason": remedy.reason, "proposal_id": str(proposal_id or "")},
    )
    return case, proposal_id


def add_reply(
    session: Session,
    ctx: TenantContext,
    case: Case,
    message: str,
    now: datetime,
    idempotency_key: str | None = None,
) -> None:
    """The customer answers the question a case is waiting on: keep their words on the case's
    ticket (the graph re-reads the whole conversation when it resumes) and note it in the audit
    trail. The caller has already checked the case is theirs. The row lock makes the status check
    race-free; the graph's own resume claim makes a double submit continue the thread once.
    A repeat with the same idempotency_key raises AlreadySent, whatever the case's status is now."""
    # Case before customer: the graph's propose step locks in that order too.
    locked = session.scalar(select(Case).where(Case.id == case.id).with_for_update())
    try:
        lock_customer(session, Customer.id == case.customer_id, ctx.user_id)
    except CaseNotFound:
        raise NotAwaitingInfo("this account has been erased") from None
    sent_key = _send_key(ctx.user_id, idempotency_key, case.id, message)
    _refuse_repeat(session, ctx, idempotency_key, sent_key)
    if locked is None or locked.status != "awaiting_info":
        raise NotAwaitingInfo("this case is not waiting for more information")
    ticket_id = session.scalar(select(Ticket.id).where(Ticket.case_id == case.id))
    if ticket_id is None:
        raise NotAwaitingInfo("this case has no conversation to add to")
    observe_language(session, locked, message)
    session.add(
        TicketMessage(
            tenant_id=ctx.tenant_id,
            ticket_id=ticket_id,
            author="customer",
            body=message,
            sent_at=now,
            idempotency_key=sent_key,
        )
    )
    # No message text in the audit payload: the words live on the ticket only.
    audit.record(
        session,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event="case.info_added",
        entity_type="case",
        entity_id=case.id,
        payload={},
    )
