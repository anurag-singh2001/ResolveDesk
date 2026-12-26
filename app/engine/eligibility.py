"""Facts for deterministic eligibility, read inside the tenant's transaction.

The refundable balance counts every refund that holds or moved money (reserved, submitted,
succeeded, unknown, pending_reconciliation): an in-flight refund must block a second one.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.actions.base import Facts, registered_actions
from app.core.models import (
    ActionProposal,
    Approval,
    Case,
    Execution,
    Payment,
    RefundOperation,
    Transaction,
)
from app.core.settings_resolver import effective_settings

HOLDING_STATUSES = ("reserved", "submitted", "succeeded", "unknown", "pending_reconciliation")
CAPTURED_STATUSES = ("captured", "partially_refunded")


def refunded_paise(
    session: Session, transaction_id: uuid.UUID, exclude_proposal: uuid.UUID | None = None
) -> int:
    """Refunds on this order that are paid or may yet be paid, by any case."""
    held = select(func.coalesce(func.sum(RefundOperation.amount_paise), 0)).where(
        RefundOperation.transaction_id == transaction_id,
        RefundOperation.status.in_(HOLDING_STATUSES),
    )
    if exclude_proposal is not None:
        held = held.where(RefundOperation.proposal_id != exclude_proposal)
    return int(session.scalar(held))


def refundable_paise(
    session: Session, transaction_id: uuid.UUID, exclude_proposal: uuid.UUID | None = None
) -> int:
    captured = session.scalar(
        select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
            Payment.transaction_id == transaction_id, Payment.status.in_(CAPTURED_STATUSES)
        )
    )
    return int(captured) - refunded_paise(session, transaction_id, exclude_proposal)


FAIR_USE_WINDOW = timedelta(days=30)


@dataclass(frozen=True)
class FairUse:
    grants_30d: int
    max_grants_30d: int

    @property
    def ok(self) -> bool:
        return self.grants_30d < self.max_grants_30d

    def checks(self) -> dict:
        return {
            "fair_use_ok": self.ok,
            "fair_use_grants_30d": self.grants_30d,
            "fair_use_max_grants_30d": self.max_grants_30d,
        }


def fair_use(
    session: Session,
    customer_id: uuid.UUID,
    settings: dict,
    now: datetime,
    exclude_proposal: uuid.UUID | None = None,
) -> FairUse:
    """Refunds and vouchers approved (by a person or a tenant rule) for this customer in the
    30 days before `now`. Approval is the grant decision: vouchers have no execution yet, and
    an approved refund that later failed still counts, which only sends more cases to a
    person. A signal for review, never a denial (PROJECT.md section 2). RLS keeps it to the
    session's tenant; `customer_id` comes from the case record, never from input."""
    grant_actions = [name for name, cls in registered_actions().items() if cls.counts_as_grant]
    query = (
        select(func.count())
        .select_from(Approval)
        .join(ActionProposal, ActionProposal.id == Approval.proposal_id)
        .join(Case, Case.id == ActionProposal.case_id)
        .where(
            Case.customer_id == customer_id,
            Approval.decision == "approved",
            ActionProposal.action.in_(grant_actions),
            Approval.decided_at > now - FAIR_USE_WINDOW,
            Approval.decided_at <= now,
        )
    )
    if exclude_proposal is not None:
        query = query.where(ActionProposal.id != exclude_proposal)
    return FairUse(int(session.scalar(query)), settings["fair_use_max_grants_30d"])


# Always delivery apps, whatever a tenant sets: a setting can add sources but never remove these
# (both tenants' policies say these apps refund their own orders).
AGGREGATOR_SOURCES_FLOOR = frozenset({"swiggy", "zomato"})


def is_aggregator_order(order: Transaction, settings: dict) -> bool:
    """Placed through a third-party delivery app. The channel is the order's `source`; the
    sources that count are the code floor plus the setting `aggregator_order_sources`, compared
    case-insensitively, so an override can add a delivery app but cannot hide swiggy or zomato."""
    return str(order.source or "").strip().lower() in aggregator_sources(settings)


# Payment method of an order whose money a partner app collected (S24 partner webhooks). Such an
# order is refunded by the partner whatever the source settings say.
PARTNER_COLLECTED_METHOD = "partner"


def aggregator_only(order: Transaction, settings: dict, payment_methods: Iterable[str]) -> bool:
    """Refunds for this order go through the partner, never us: its source is an aggregator
    source, or any of its payments was collected by a partner app (independent of settings)."""
    return is_aggregator_order(order, settings) or PARTNER_COLLECTED_METHOD in set(payment_methods)


def aggregator_sources(settings: dict) -> frozenset[str]:
    """The code floor plus the setting `aggregator_order_sources`, lower-cased."""
    configured = settings.get("aggregator_order_sources") or []
    return AGGREGATOR_SOURCES_FLOOR | {str(x).strip().lower() for x in configured}


def vouchers_on_order(
    session: Session, transaction_id: uuid.UUID, exclude_proposal: uuid.UUID | None = None
) -> int:
    """Vouchers issued or being issued for this order, by any case. A failed one that was never
    sent does not count. The proposal under review is left out so a retry can finish."""
    query = (
        select(func.count())
        .select_from(Execution)
        .join(ActionProposal, ActionProposal.id == Execution.proposal_id)
        .join(Case, Case.id == ActionProposal.case_id)
        .where(
            Case.transaction_id == transaction_id,
            ActionProposal.action == "free_item_voucher",
            Execution.status != "failed",
        )
    )
    if exclude_proposal is not None:
        query = query.where(ActionProposal.id != exclude_proposal)
    return int(session.scalar(query))


def order_facts(
    session: Session,
    transaction_id: uuid.UUID,
    *,
    lock: bool = False,
    exclude_proposal: uuid.UUID | None = None,
) -> tuple[Transaction, Facts]:
    """Facts for one order. lock=True takes SELECT ... FOR UPDATE on the order row first, so
    concurrent reservations against the same order are serialised (PROJECT.md section 7)."""
    query = select(Transaction).where(Transaction.id == transaction_id)
    order = session.scalars(query.with_for_update() if lock else query).one_or_none()
    if order is None:
        raise LookupError("order not found")
    settings = effective_settings(session, brand_id=order.brand_id, location_id=order.location_id)
    methods = session.scalars(select(Payment.method).where(Payment.transaction_id == order.id))
    if aggregator_only(order, settings, methods):
        # The delivery app took the payment and refunds it (both tenants' policies). Every
        # refund check and option reads this one setting, so none of them can offer a refund.
        settings = {**settings, "refund_channel": "aggregator_only"}
    facts = Facts(
        settings=settings,
        order_total_paise=order.total_paise,
        refundable_paise=refundable_paise(session, order.id, exclude_proposal),
        refunded_paise=refunded_paise(session, order.id, exclude_proposal),
        vouchers_on_order=vouchers_on_order(session, order.id, exclude_proposal),
    )
    return order, facts
