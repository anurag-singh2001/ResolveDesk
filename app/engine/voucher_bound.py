"""A voucher in place of a refund is bounded by that refund (owner decision 2026-12-24).

Without this a voucher was bounded only by the order total and `voucher_max_paise`, so a
Rs 34.50 refund (the 50% cap of a Rs 69 order) could be switched to a Rs 69 voucher. Now, when
a voucher replaces a refund, it is at most the refund cap plus `voucher_uplift_max_pct`, and
that small bonus is given only `voucher_uplift_max_per_90d` times per customer. An uplifted
voucher is never auto-approved (`FreeItemVoucher.can_auto_approve`).

A voucher "replaces a refund" when, from our own records and never from input:
- its case's rule offers a refund (a customer choice such as {options: [voucher, refund 50%]},
  or refund_missing) and refunds go through the tenant on this order; or
- it supersedes a refund proposal, directly or further up the switch chain (S7.10, S8.10).
Anything else (a late-delivery voucher tier, a quality voucher) keeps today's sizing.

The baseline is the refund CAP for the order (refund_max_percent of the total, less refunds
already held or paid), not the amount of one refund proposal: the most the rules allow.

The bonus count comes from the approval audit trail: `approvals.decide` records the checks it
approved, including `voucher_uplifted`, in an append-only `approval.approved` event. Uplifted
vouchers are never auto-approved, so every one has such an event. All amounts are integer paise.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.actions.base import Facts, registered_actions
from app.actions.free_item_voucher import VOUCHER_UPLIFTED
from app.core.models import ActionProposal, Approval, AuditEvent, Case, ProposalSupersession
from app.core.money import percent_of
from app.core.settings_resolver import tenant_pack
from app.core.verticals import RefundPercentOption, rule_options

UPLIFT_WINDOW = timedelta(days=90)
REFUND_ACTION = "refund"
_CHAIN_LIMIT = 50  # a switch chain is a handful of links; this only stops a malformed loop


def refund_cap_paise(facts: Facts) -> int | None:
    """The most the rules would refund on this order now (the refund validator's cap)."""
    if facts.order_total_paise is None:
        return None
    full = percent_of(facts.order_total_paise, facts.settings["refund_max_percent"])
    return max(0, full - facts.refunded_paise)


def rule_offers_refund(session: Session, category: str | None, settings: dict) -> bool:
    """The case's rule gives a refund the customer could have had on this order."""
    if category is None or settings.get("refund_channel") != "tenant_gateway":
        return False
    rule = tenant_pack(session).remedies.get(category)
    if rule is None:
        return False
    return any(
        isinstance(o, RefundPercentOption) or o == "refund_missing" for o in rule_options(rule)
    )


def chain_has_refund(session: Session, proposal_id: uuid.UUID) -> bool:
    """This proposal, or one it superseded (at any depth), is a refund."""
    current: uuid.UUID | None = proposal_id
    seen: set[uuid.UUID] = set()
    while current is not None and current not in seen and len(seen) < _CHAIN_LIMIT:
        seen.add(current)
        action = session.scalar(select(ActionProposal.action).where(ActionProposal.id == current))
        if action == REFUND_ACTION:
            return True
        current = session.scalar(
            select(ProposalSupersession.old_proposal_id).where(
                ProposalSupersession.new_proposal_id == current
            )
        )
    return False


def uplifts_90d(
    session: Session,
    customer_id: uuid.UUID,
    now: datetime,
    exclude_proposal: uuid.UUID | None = None,
) -> int:
    """Approved vouchers above the refund they replaced, for this customer, in the 90 days
    before `now`. RLS keeps it to the session's tenant; the audit row is also tied to the
    proposal's tenant explicitly (audit_events is append-only, not tenant-owned)."""
    bounded = [n for n, cls in registered_actions().items() if cls.bounded_by_refund]
    query = (
        select(func.count(func.distinct(Approval.proposal_id)))
        .select_from(Approval)
        .join(ActionProposal, ActionProposal.id == Approval.proposal_id)
        .join(Case, Case.id == ActionProposal.case_id)
        .join(
            AuditEvent,
            (AuditEvent.entity_id == Approval.proposal_id)
            & (AuditEvent.tenant_id == ActionProposal.tenant_id),
        )
        .where(
            Case.customer_id == customer_id,
            Approval.decision == "approved",
            ActionProposal.action.in_(bounded),
            Approval.decided_at > now - UPLIFT_WINDOW,
            Approval.decided_at <= now,
            AuditEvent.entity_type == "proposal",
            AuditEvent.event == "approval.approved",
            AuditEvent.payload.contains({"checks": {VOUCHER_UPLIFTED: True}}),
        )
    )
    if exclude_proposal is not None:
        query = query.where(ActionProposal.id != exclude_proposal)
    return int(session.scalar(query))


def bound_facts(
    session: Session,
    facts: Facts,
    *,
    category: str | None,
    customer_id: uuid.UUID | None,
    now: datetime | None = None,
    after: uuid.UUID | None = None,
    exclude_proposal: uuid.UUID | None = None,
) -> Facts:
    """`facts` with the refund bound filled in when a voucher here would replace a refund.

    `after`: the proposal the voucher is (or would be) in the switch chain of; that proposal
    itself counts, so pass the OLD proposal when pricing a switch from it."""
    if facts.voucher_refund_cap_paise is not None:
        return facts  # already bound for this order
    replaces = rule_offers_refund(session, category, facts.settings) or (
        after is not None and chain_has_refund(session, after)
    )
    cap = refund_cap_paise(facts) if replaces else None
    if cap is None:
        return facts
    if customer_id is None:  # no customer to count for: no bonus (the safe side)
        used = facts.settings.get("voucher_uplift_max_per_90d", 0)
    else:
        used = uplifts_90d(session, customer_id, now or datetime.now(UTC), exclude_proposal)
    return replace(facts, voucher_refund_cap_paise=cap, voucher_uplifts_90d=used)
