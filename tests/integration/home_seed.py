"""Seed real activity for the HQ home tests (S23): the simulator makes orders only, so without
this the needs-you, complaint, refund and money checks would compare zero with zero.

`seed_location` adds, at one location, all dated "now":
- an order with a location-unique source (so the channel list can be checked);
- a case awaiting approval with an undecided refund proposal (an approval item);
- a case with an approved, executed refund and voucher (yesterday's refunds and money lost);
- a status-question case (must not count as a complaint).

`seed_privacy_request` adds an open erasure request inside the due-soon window. Every row is
removed again by `cleanup`. Generic over tenants: it picks locations and users by role.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from app.core.db import tenant_session
from app.core.models import Case, Customer, DataRequest, RefundOperation, Transaction, User
from app.core.money import percent_of
from app.core.settings_resolver import effective_settings
from app.core.tenancy import load_context, tenant_id_for
from app.engine import data_held
from app.engine.approvals import decide
from app.engine.eligibility import order_facts
from app.engine.executor import execute_refund
from app.engine.proposals import create_proposal
from app.engine.voucher_executor import execute_voucher


@dataclass
class Seeded:
    tenant_id: uuid.UUID
    location_id: uuid.UUID
    source: str = ""
    pending_proposal_id: uuid.UUID | None = None
    pending_case_id: uuid.UUID | None = None
    money_case_id: uuid.UUID | None = None
    refund_paise: int = 0
    voucher_paise: int = 0
    cases: list[uuid.UUID] = field(default_factory=list)
    orders: list[uuid.UUID] = field(default_factory=list)
    refund_orders: list[uuid.UUID] = field(default_factory=list)
    data_requests: list[uuid.UUID] = field(default_factory=list)


def hq_ctx(app_engine, cfg):
    tid = tenant_id_for(cfg.slug)
    email = next(u.email for u in cfg.users if u.role == "hq_owner")
    with tenant_session(tid, app_engine) as s:
        return load_context(s, tid, s.scalar(select(User.id).where(User.email == email)))


def _case(s, tid, order, now, status, category=None) -> uuid.UUID:
    cid = uuid.uuid4()
    s.add(
        Case(
            id=cid,
            tenant_id=tid,
            customer_id=order.customer_id,
            transaction_id=order.id,
            status=status,
            category=category,
            channel="app",
            opened_at=now,
        )
    )
    s.flush()
    return cid


def seed_location(app_engine, cfg, location_id: uuid.UUID, tag: str, brand_ids=()) -> Seeded:
    """`brand_ids`, when given, limits the order picked to those brands (a brand-scoped
    franchisee sees only them)."""
    tid = tenant_id_for(cfg.slug)
    hq = hq_ctx(app_engine, cfg)
    now = datetime.now(UTC)
    source = f"home_{tag}_src"[:32]
    with tenant_session(tid, app_engine) as s:
        order = s.scalars(
            select(Transaction)
            .where(
                Transaction.location_id == location_id,
                Transaction.status != "cancelled",
                Transaction.brand_id.in_(list(brand_ids)) if brand_ids else True,
            )
            .order_by(Transaction.total_paise.desc(), Transaction.id)
            .limit(1)
        ).one()
        extra = Transaction(
            id=uuid.uuid4(),
            tenant_id=tid,
            customer_id=order.customer_id,
            brand_id=order.brand_id,
            location_id=location_id,
            source=source,
            external_ref=f"HOME-{uuid.uuid4().hex[:12]}",
            placed_at=now,
            total_paise=10000,
            status="completed",
            attributes={},
        )
        s.add(extra)
        _, facts = order_facts(s, order.id)
        st = facts.settings
        amount = max(
            1,
            min(
                percent_of(order.total_paise, st["refund_max_percent"]),
                st["refund_without_escalation_paise"],
            )
            // 4,
        )
        voucher_paise = st["voucher_auto_approve_max_paise"]
        pending_case = _case(s, tid, order, now, "awaiting_approval")
        pending = create_proposal(
            s,
            tid,
            case_id=pending_case,
            action="refund",
            reason="policy",
            params={"transaction_id": str(order.id), "amount_paise": amount, "reason": "late"},
        ).id
        money_case = _case(s, tid, order, now, "awaiting_approval")
        refund = create_proposal(
            s,
            tid,
            case_id=money_case,
            action="refund",
            reason="policy",
            params={"transaction_id": str(order.id), "amount_paise": amount, "reason": "late"},
        ).id
        voucher = create_proposal(
            s,
            tid,
            case_id=money_case,
            action="free_item_voucher",
            reason="policy",
            params={"transaction_id": str(order.id), "value_paise": voucher_paise, "reason": "x"},
        ).id
        question = _case(s, tid, order, now, "resolved", category="status_question")
        order_id, extra_id = order.id, extra.id
    for pid in (refund, voucher):
        with tenant_session(tid, app_engine) as s:
            decide(s, hq, pid, "approved", now)
    assert execute_refund(app_engine, hq, refund).status == "succeeded"
    assert execute_voucher(app_engine, hq, voucher).status == "succeeded"
    return Seeded(
        tenant_id=tid,
        location_id=location_id,
        source=source,
        pending_proposal_id=pending,
        pending_case_id=pending_case,
        money_case_id=money_case,
        refund_paise=amount,
        voucher_paise=voucher_paise,
        cases=[pending_case, money_case, question],
        orders=[extra_id],
        refund_orders=[order_id],
    )


def seed_privacy_request(app_engine, cfg, location_id: uuid.UUID, into: Seeded) -> uuid.UUID:
    """An open erasure request two days before its target date, for a customer of this
    location with no active request (one active request per customer is enforced)."""
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as s:
        days = data_held.target_days(effective_settings(s))
        active = select(DataRequest.customer_id).where(
            DataRequest.status.in_(("pending_approval", "deferred"))
        )
        customer = s.scalar(
            select(Customer.id)
            .join(Transaction, Transaction.customer_id == Customer.id)
            .where(Transaction.location_id == location_id, Customer.id.not_in(active))
            .limit(1)
        )
        rid = uuid.uuid4()
        s.add(
            DataRequest(
                id=rid,
                tenant_id=tid,
                customer_id=customer,
                kind="erasure",
                status="pending_approval",
                created_at=datetime.now(UTC) - timedelta(days=days - 2),
            )
        )
    into.data_requests.append(rid)
    return rid


def cleanup(maint_engine, *seeded: Seeded) -> None:
    for x in seeded:
        with tenant_session(x.tenant_id, maint_engine) as s:
            s.execute(delete(DataRequest).where(DataRequest.id.in_(x.data_requests)))
            s.execute(
                delete(RefundOperation).where(RefundOperation.transaction_id.in_(x.refund_orders))
            )
            s.execute(delete(Case).where(Case.id.in_(x.cases)))
            s.execute(delete(Transaction).where(Transaction.id.in_(x.orders)))
