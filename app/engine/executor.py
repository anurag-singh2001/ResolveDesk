"""Safe refund execution: PROJECT.md section 10, steps 1-5.

1. Load the proposal and its approval; refuse unless usable (approved, not expired, hash
   intact, bound to this proposal).
2. Short transaction: lock the order row (SELECT ... FOR UPDATE), re-check eligibility and
   the refundable balance, insert the execution and the `reserved` ledger row under the stable
   key `P-<proposal_id>:refund:1`, commit.
3. Call the payment connector with that key, outside any transaction.
4. Persist the outcome in a second short transaction. A timeout is `unknown`: never assumed.
5. Re-running (retry, crash recovery, a second worker) never mints a new key: it reconciles
   by key first and only re-sends with the same key if the provider has no record of it.

The database backs all of this up: one execution and one reservation per proposal, an
execution must reference an approved approval of the same proposal, and a reservation must
match its proposal's amount and order.
"""

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.actions.base import get_action
from app.connectors.base import RefundOutcome, connector_for
from app.core import audit
from app.core.db import tenant_session
from app.core.diagnostics import mark, span
from app.core.models import (
    ActionProposal,
    Approval,
    DomainEvent,
    Execution,
    Payment,
    RefundOperation,
)
from app.core.tenancy import TenantContext
from app.engine.approvals import Usability, check_usable
from app.engine.eligibility import CAPTURED_STATUSES, order_facts

TERMINAL = ("succeeded", "failed")
# Writes only move forward: a slower worker's stale answer can't overwrite a newer state.
# new execution status -> statuses it may replace
EXEC_FORWARD = {
    "submitted": (),
    "unknown": ("submitted",),
    "processing": ("submitted", "unknown"),
    "succeeded": ("submitted", "unknown", "processing"),
    "failed": ("submitted", "unknown", "processing"),
}
LEDGER_FORWARD = {
    "reserved": (),
    "submitted": ("reserved",),
    "unknown": ("reserved", "submitted"),
    "pending_reconciliation": ("reserved", "submitted", "unknown"),
    # A late provider success must be recorded even after quarantine: the money moved.
    "succeeded": ("reserved", "submitted", "unknown", "pending_reconciliation"),
    "failed": ("reserved", "submitted", "unknown", "pending_reconciliation"),
}
# provider outcome -> (execution status, ledger status)
STATUS_MAP = {
    "succeeded": ("succeeded", "succeeded"),
    "failed": ("failed", "failed"),
    "processing": ("processing", "submitted"),
    "unknown": ("unknown", "unknown"),
    "unavailable": ("submitted", "reserved"),  # nothing applied; same-key retry is safe
}
# Diagnostics only (S19.1c): how a provider answer to one send is observed.
PAYMENT_OBSERVED = {
    "succeeded": ("ok", "none"),
    "failed": ("rejected", "rejected"),
    "processing": ("pending", "processing"),
    "unknown": ("unknown", "timeout"),
    "unavailable": ("skipped", "unavailable"),  # nothing applied; a same-key retry is safe
}


class ExecutionRefused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class RefundResult:
    """Only provider-confirmed states. `unknown` means: we don't know yet (hard rule 7)."""

    status: str  # submitted | processing | succeeded | failed | unknown
    idempotency_key: str
    provider_reference: str | None = None


def refund_key(proposal_id: uuid.UUID) -> str:
    return f"P-{proposal_id}:refund:1"


@dataclass(frozen=True)
class _Job:
    key: str
    payment_reference: str
    amount_paise: int
    settings: dict
    fresh: bool  # reserved just now (no provider call made yet)


def execute_refund(
    engine: Engine,
    ctx: TenantContext,
    proposal_id: uuid.UUID,
    now: datetime | None = None,
    unavailable_retries: int = 2,
) -> RefundResult:
    reserve_at = now or datetime.now(UTC)
    for attempt in range(2):
        try:
            job = _reserve(engine, ctx, proposal_id, reserve_at)
            break
        except ExecutionRefused as exc:
            if not exc.reason.startswith(FINAL_REFUSALS) or attempt:
                raise
            if _record_refusal(engine, ctx, proposal_id, exc.reason):
                raise
            # The balance came back between the refusal and the lock: try to reserve again.
    if isinstance(job, RefundResult):  # already finished earlier
        mark("payment", "skipped", "duplicate")
        return job
    connector = connector_for(job.settings, "payment")
    # Steps 3-5. No DB transaction is open from here on (hard rule 5).
    if not job.fresh:
        # Resuming: money may already be in flight. Ask the provider by key before anything.
        found = connector.find_refund(ctx, job.key)
        if found is not None and found.status == "unavailable":
            mark("payment", "unknown", "unavailable")
            return _current(engine, ctx, proposal_id)  # can't tell yet: reconcile later
        if found is not None:  # the provider already holds this key: no second send
            mark("payment", "skipped", "duplicate")
            return _persist(engine, ctx, proposal_id, job.key, found)
    # Check again after reservation, after a provider lookup, and after every backoff. The
    # short authorization transaction ends before the external write, even for the first send.
    for attempt in range(max(0, unavailable_retries) + 1):
        if attempt:
            time.sleep(0.2 * attempt)
        usable = dispatch_permission(engine, ctx, proposal_id, now)
        if usable.reason == "already_sent":
            mark("payment", "skipped", "duplicate")
            return _current(engine, ctx, proposal_id)
        if not usable.ok:
            # A concurrent worker may have sent this key already. Keep the balance held.
            mark("payment", "rejected", "blocked")
            _quarantine(engine, ctx, proposal_id, usable.reason)
            raise ExecutionRefused(usable.reason)
        with span("payment", attempt + 1) as sent:
            outcome = connector.refund(ctx, job.key, job.payment_reference, job.amount_paise)
            sent.finish(*PAYMENT_OBSERVED.get(outcome.status, ("unknown", "gap")))
        if outcome.status != "unavailable":
            break
    return _persist(engine, ctx, proposal_id, job.key, outcome)


def reconcile_refund(engine: Engine, ctx: TenantContext, proposal_id: uuid.UUID) -> RefundResult:
    """For executions left `unknown`/`submitted`/`processing`: ask the provider by key."""
    current = _current(engine, ctx, proposal_id)
    if current.status in TERMINAL:
        return current
    return execute_refund(engine, ctx, proposal_id)


RESERVE_RACE_CONSTRAINTS = {
    "uq_executions_one_per_proposal",
    "uq_refund_operations_one_per_proposal",
    "uq_executions_key",
    "uq_refund_operations_key",
}


def _reserve(engine, ctx, proposal_id, now) -> "_Job | RefundResult":
    try:
        return _reserve_once(engine, ctx, proposal_id, now)
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint not in RESERVE_RACE_CONSTRAINTS:
            raise
        # Another worker reserved this proposal first (the order lock should prevent it):
        # resume theirs instead of creating a second one.
        return _reserve_once(engine, ctx, proposal_id, now)


# Refusals of a usable approval that re-running won't fix (the order can't take the refund).
# Raised before anything is reserved or sent, so nothing is held and no key reached the provider.
FINAL_REFUSALS = ("not_eligible", "no_captured_payment")


def _record_refusal(engine, ctx, proposal_id, reason: str) -> bool:
    """An approved refund the executor refuses must not vanish into a log line: record a
    `failed` execution (never sent; no ledger row, so nothing is held) so the customer is told
    it needs the team and staff see why.

    Serialised like a reservation: under the same order lock, re-check that the refund still
    can't be reserved. Returns False (nothing recorded) when it can again, e.g. a competing
    refund failed and freed the balance, so the caller retries the reservation. Returns True
    when the refusal stands: recorded now, or another worker already owns the execution (it
    reserved, or recorded the same refusal) and theirs stands."""
    with tenant_session(ctx.tenant_id, engine) as s:
        proposal = s.get(ActionProposal, proposal_id)
        approval = s.scalar(select(Approval).where(Approval.proposal_id == proposal_id))
        if proposal is None or approval is None or approval.decision != "approved":
            return True
        order_id = uuid.UUID(proposal.params["transaction_id"])
        try:
            order, facts = order_facts(s, order_id, lock=True, exclude_proposal=proposal.id)
        except LookupError:
            order = None
        if s.scalar(select(Execution.id).where(Execution.proposal_id == proposal_id)):
            return True
        if order is not None:
            action = get_action("refund")()
            inp = action.Input.model_validate_json(json.dumps(proposal.params))
            fits = action.validate(ctx, inp, facts).ok
            has_payment = s.scalar(
                select(Payment.id)
                .where(Payment.transaction_id == order.id, Payment.status.in_(CAPTURED_STATUSES))
                .limit(1)
            )
            if fits and has_payment is not None:
                return False
        nested = s.begin_nested()
        try:
            s.add(
                Execution(
                    tenant_id=ctx.tenant_id,
                    proposal_id=proposal_id,
                    approval_id=approval.id,
                    idempotency_key=refund_key(proposal_id),
                    status="failed",
                    error=f"refused: {reason}",
                    never_sent=True,
                )
            )
            s.flush()
        except IntegrityError as exc:
            nested.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in RESERVE_RACE_CONSTRAINTS:
                return True
            raise
        nested.commit()
        audit.record(
            s,
            ctx.tenant_id,
            actor_type="system",
            actor_id=None,
            event="refund.refused",
            entity_type="proposal",
            entity_id=proposal_id,
            payload={"reason": reason, "sent": False},
        )
        s.add(
            DomainEvent(
                tenant_id=ctx.tenant_id,
                event="refund.failed",
                entity_id=proposal_id,
                payload={"idempotency_key": refund_key(proposal_id), "sent": False},
            )
        )
        return True


def _current(engine, ctx, proposal_id) -> RefundResult:
    with tenant_session(ctx.tenant_id, engine) as s:
        execution = s.scalar(select(Execution).where(Execution.proposal_id == proposal_id))
        if execution is None:
            raise ExecutionRefused("not_started")
        return RefundResult(
            execution.status, execution.idempotency_key, execution.provider_reference
        )


def dispatch_permission(engine, ctx, proposal_id, now) -> Usability:
    """Final shared gate for money and vouchers. A known provider outcome is read-only."""
    with tenant_session(ctx.tenant_id, engine) as s:
        row = s.execute(
            select(ActionProposal, Approval, Execution.status)
            .select_from(ActionProposal)
            .join(Approval, Approval.proposal_id == ActionProposal.id)
            .join(Execution, Execution.approval_id == Approval.id)
            .where(ActionProposal.id == proposal_id)
            .with_for_update(of=Execution)
        ).one_or_none()
        if row is None:
            return Usability(False, "not_started")
        proposal, approval, status = row
        if status in TERMINAL or status == "processing":
            return Usability(False, "already_sent")
        return check_usable(approval, proposal, now or datetime.now(UTC))


def _quarantine(engine, ctx, proposal_id, reason: str) -> None:
    """The approval is no longer usable but the provider might still apply an earlier
    request. Never free the money on that uncertainty: mark the ledger
    pending_reconciliation (it still holds the balance), keep the execution unknown, and let
    later reconciles record whatever the provider reports. Releasing it is a deliberate
    operator action after a quarantine window (app/engine/release.py)."""
    with tenant_session(ctx.tenant_id, engine) as s:
        s.execute(
            update(Execution)
            .where(
                Execution.proposal_id == proposal_id, Execution.status.in_(EXEC_FORWARD["unknown"])
            )
            .values(status="unknown")
        )
        s.execute(
            update(Execution)
            .where(Execution.proposal_id == proposal_id, Execution.status.notin_(TERMINAL))
            .values(error=f"quarantined: {reason}")
        )
        changed = s.execute(
            update(RefundOperation)
            .where(
                RefundOperation.proposal_id == proposal_id,
                RefundOperation.status.in_(LEDGER_FORWARD["pending_reconciliation"]),
            )
            .values(status="pending_reconciliation")
        ).rowcount
        if not changed:  # already quarantined (or finished): nothing new to audit
            return
        audit.record(
            s,
            ctx.tenant_id,
            actor_type="system",
            actor_id=None,
            event="refund.quarantined",
            entity_type="proposal",
            entity_id=proposal_id,
            payload={"reason": reason},
        )


def _reserve_once(engine, ctx, proposal_id, now) -> "_Job | RefundResult":
    with tenant_session(ctx.tenant_id, engine) as s:
        proposal = s.get(ActionProposal, proposal_id)
        if proposal is None or proposal.action != "refund":
            raise ExecutionRefused("not_found")
        params = proposal.params
        order_id = uuid.UUID(params["transaction_id"])
        amount = params["amount_paise"]  # from the hashed params, never a separate column
        # Lock the order first: every reservation for it queues here (balance check + insert
        # happen while no other transaction can reserve against the same order).
        order, facts = order_facts(s, order_id, lock=True, exclude_proposal=proposal.id)
        existing = s.scalar(select(Execution).where(Execution.proposal_id == proposal.id))
        if existing is not None:
            if existing.status in TERMINAL:
                return RefundResult(
                    existing.status, existing.idempotency_key, existing.provider_reference
                )
            return _Job(
                existing.idempotency_key,
                _payment_reference(s, order.id),
                amount,
                facts.settings,
                fresh=False,
            )

        approval = s.scalar(select(Approval).where(Approval.proposal_id == proposal.id))
        usable = check_usable(approval, proposal, now)
        if not usable.ok:
            raise ExecutionRefused(usable.reason)
        action = get_action("refund")()
        inp = action.Input.model_validate_json(json.dumps(params))
        result = action.validate(ctx, inp, facts)
        if not result.ok:  # e.g. another refund used the balance since approval
            raise ExecutionRefused("not_eligible: " + "; ".join(result.errors))

        key = refund_key(proposal.id)
        s.add(
            Execution(
                tenant_id=ctx.tenant_id,
                proposal_id=proposal.id,
                approval_id=approval.id,
                idempotency_key=key,
                status="submitted",
            )
        )
        s.add(
            RefundOperation(
                tenant_id=ctx.tenant_id,
                transaction_id=order.id,
                proposal_id=proposal.id,
                idempotency_key=key,
                amount_paise=amount,
                status="reserved",
            )
        )
        audit.record(
            s,
            ctx.tenant_id,
            actor_type="system",
            actor_id=None,
            event="refund.reserved",
            entity_type="proposal",
            entity_id=proposal.id,
            payload={"amount_paise": amount, "checks": result.checks},
        )
        s.flush()
        return _Job(key, _payment_reference(s, order.id), amount, facts.settings, fresh=True)


def _payment_reference(session, order_id) -> str:
    ref = session.scalar(
        select(Payment.provider_reference)
        .where(Payment.transaction_id == order_id, Payment.status.in_(CAPTURED_STATUSES))
        .order_by(Payment.amount_paise.desc())
        .limit(1)
    )
    if ref is None:
        raise ExecutionRefused("no_captured_payment")
    return ref


def _persist(engine, ctx, proposal_id, key, outcome: RefundOutcome) -> RefundResult:
    """Record the provider's answer. Only moves forward (a slower worker's stale answer is
    ignored), never erases a known provider reference, and records a late success even for a
    quarantined refund."""
    exec_status, ledger_status = STATUS_MAP[outcome.status]
    ref = {"provider_reference": outcome.provider_reference} if outcome.provider_reference else {}
    with tenant_session(ctx.tenant_id, engine) as s:
        changed = s.execute(
            update(Execution)
            .where(
                Execution.proposal_id == proposal_id,
                Execution.status.in_(EXEC_FORWARD[exec_status]),
            )
            .values(status=exec_status, error=outcome.failure_reason, **ref)
        ).rowcount
        s.execute(
            update(RefundOperation)
            .where(
                RefundOperation.proposal_id == proposal_id,
                RefundOperation.status.in_(LEDGER_FORWARD[ledger_status]),
            )
            .values(status=ledger_status, **ref)
        )
        if changed:
            audit.record(
                s,
                ctx.tenant_id,
                actor_type="system",
                actor_id=None,
                event=f"refund.{exec_status}",
                entity_type="proposal",
                entity_id=proposal_id,
                payload={"provider_status": outcome.status},
            )
            if exec_status in TERMINAL:
                s.add(
                    DomainEvent(
                        tenant_id=ctx.tenant_id,
                        event=f"refund.{exec_status}",
                        entity_id=proposal_id,
                        payload={"idempotency_key": key},
                    )
                )
        current = s.scalar(select(Execution).where(Execution.proposal_id == proposal_id))
        return RefundResult(current.status, key, current.provider_reference)
