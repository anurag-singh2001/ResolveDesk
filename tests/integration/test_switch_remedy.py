"""S7.10: an approver switches a pending proposal to another allowed remedy.

For every tenant, never naming one. Each test gets a fresh case with a pending voucher on a
big order at the location manager's outlet (the order's total and payment are raised for the
test and restored after, so refund ranges are wide enough to cross the escalation limit).
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.core.db import tenant_session
from app.core.models import (
    ActionProposal,
    Approval,
    AuditEvent,
    Case,
    Payment,
    ProposalSupersession,
    Transaction,
    User,
)
from app.core.money import percent_of, uplift_cap_paise
from app.core.tenancy import load_context, tenant_id_for
from app.engine.approvals import (
    AlreadyDecided,
    NotEligible,
    check_usable,
    decide,
    head_proposal_id,
    is_superseded,
)
from app.engine.case_status import case_status
from app.engine.case_timeline import case_timeline
from app.engine.eligibility import order_facts
from app.engine.proposals import create_proposal, proposal_hash_is_intact
from app.engine.retention import unsettled_case_ids
from app.engine.staff_actions import payout_unsettled
from app.engine.switch import switch_remedy
from tests.helpers import login

BIG_ORDER_PAISE = 400_000  # Rs 4,000: wide ranges, and a refund can exceed the HQ limit


class _Rollback(Exception):
    pass


def _by_role(cfg, role):
    return [u for u in cfg.users if u.role == role]


@pytest.fixture
def sw(api, app_engine, maint_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    managers = _by_role(cfg, "location_manager")
    if not managers:
        pytest.skip("this tenant has no location_manager")
    hq = login(api, cfg.slug, _by_role(cfg, "hq_owner")[0].email)
    mgr = login(api, cfg.slug, managers[0].email)
    own_loc = uuid.UUID(api.get("/me", headers=mgr).json()["location_ids"][0])
    with tenant_session(tid, app_engine) as s:
        order = s.scalars(
            select(Transaction)
            .where(Transaction.location_id == own_loc)
            .order_by(Transaction.id)
            .limit(1)
        ).first()
        if order is None:
            pytest.skip("no order at the manager's location")
        payment = s.scalars(
            select(Payment).where(Payment.transaction_id == order.id).order_by(Payment.id)
        ).first()
        if payment is None:
            pytest.skip("order has no payment")
        saved = (order.id, order.total_paise, payment.id, payment.amount_paise, payment.status)
        order.total_paise = BIG_ORDER_PAISE
        payment.amount_paise = BIG_ORDER_PAISE
        payment.status = "captured"
        customer_id = order.customer_id
        settings = order_facts(s, order.id)[1].settings
        mgr_id = s.scalar(select(User.id).where(User.email == managers[0].email))
        hq_id = s.scalar(select(User.id).where(User.email == _by_role(cfg, "hq_owner")[0].email))
        mgr_ctx = load_context(s, tid, mgr_id)
        hq_ctx = load_context(s, tid, hq_id)
    case_ids: list[uuid.UUID] = []

    def new_pending(
        value: int = 5000, action: str = "free_item_voucher"
    ) -> tuple[uuid.UUID, uuid.UUID]:
        """A fresh case with one pending voucher (or refund); returns (case_id, proposal_id)."""
        cid = uuid.uuid4()
        with tenant_session(tid, app_engine) as s:
            s.add(
                Case(
                    id=cid,
                    tenant_id=tid,
                    customer_id=customer_id,
                    transaction_id=saved[0],
                    status="awaiting_approval",
                    channel="app",
                    opened_at=datetime.now(UTC),
                )
            )
            s.flush()
            field = "amount_paise" if action == "refund" else "value_paise"
            params = {"transaction_id": str(saved[0]), field: value, "reason": "x"}
            p = create_proposal(s, tid, case_id=cid, action=action, params=params, reason="p")
            pid = p.id
        case_ids.append(cid)
        return cid, pid

    yield {
        "api": api,
        "cfg": cfg,
        "tid": tid,
        "engine": app_engine,
        "hq": hq,
        "mgr": mgr,
        "mgr_ctx": mgr_ctx,
        "hq_ctx": hq_ctx,
        "settings": settings,
        "new_pending": new_pending,
        "seeded": seeded_history,
        "tenant_name": tenant.name,
        "order_id": saved[0],
    }
    with tenant_session(tid, maint_engine) as s:
        s.execute(delete(Case).where(Case.tenant_id == tid, Case.id.in_(case_ids)))
    with tenant_session(tid, app_engine) as s:
        o = s.get(Transaction, saved[0])
        o.total_paise = saved[1]
        p = s.get(Payment, saved[2])
        p.amount_paise, p.status = saved[3], saved[4]


def _alts(sw, headers, pid):
    resp = sw["api"].get(f"/approvals/{pid}/alternatives", headers=headers)
    assert resp.status_code == 200, resp.text
    return {a["action"]: a for a in resp.json()["alternatives"]}


def _switch(sw, headers, pid, **body):
    body.setdefault("note", "fairer remedy")
    return sw["api"].post(f"/approvals/{pid}/switch", headers=headers, json=body)


def _hq_limit(sw):
    return sw["settings"]["refund_without_escalation_paise"]


def _refund_over_limit(sw, alts):
    """An amount the rules allow but only an hq_owner may approve."""
    r = alts["refund"]
    amount = _hq_limit(sw) + 1000
    assert r["min_paise"] <= amount <= r["max_paise"], "test order must allow it"
    return amount


# --- alternatives --------------------------------------------------------------------------


def test_alternatives_show_allowed_remedies_and_ranges_for_the_caller(sw):
    _, pid = sw["new_pending"]()
    mgr, hq = _alts(sw, sw["mgr"], pid), _alts(sw, sw["hq"], pid)
    assert set(mgr) <= {"refund", "free_item_voucher"}  # compensation actions only
    assert "free_item_voucher" in mgr
    v = mgr["free_item_voucher"]
    assert v["max_paise"] <= sw["settings"]["voucher_max_paise"]
    assert v["max_paise"] <= BIG_ORDER_PAISE and v["step_paise"] == 100
    if "refund" in mgr:
        r = mgr["refund"]
        assert r["needs_hq_above_paise"] == _hq_limit(sw)
        assert r["you_can_approve_up_to_paise"] == min(r["max_paise"], _hq_limit(sw))
        assert hq["refund"]["you_can_approve_up_to_paise"] == hq["refund"]["max_paise"]
    body = sw["api"].get(f"/approvals/{pid}/alternatives", headers=sw["mgr"]).json()
    assert (body["current_action"], body["current_amount_paise"]) == ("free_item_voucher", 5000)


# --- the switch -----------------------------------------------------------------------------


def test_switch_supersedes_old_and_creates_new_with_its_own_hash(sw):
    case_id, old = sw["new_pending"]()
    with tenant_session(sw["tid"], sw["engine"]) as s:
        old_hash = s.get(ActionProposal, old).payload_hash
    resp = _switch(
        sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000, approve=False,
        note="customer asked for a bit more",
    )  # fmt: skip
    assert resp.status_code == 200, resp.text
    out = resp.json()
    new = uuid.UUID(out["proposal_id"])
    assert out["old_proposal_id"] == str(old) and new != old
    assert out["decision"] is None and out["waiting_for"] is None and out["amount_paise"] == 9000
    with tenant_session(sw["tid"], sw["engine"]) as s:
        n, o = s.get(ActionProposal, new), s.get(ActionProposal, old)
        assert n.payload_hash != old_hash and o.payload_hash == old_hash
        assert proposal_hash_is_intact(n) and proposal_hash_is_intact(o)
        assert n.params["value_paise"] == 9000 and n.case_id == case_id
        assert is_superseded(s, old) and not is_superseded(s, new)
        assert head_proposal_id(s, old) == new
        link = s.scalar(
            select(ProposalSupersession).where(ProposalSupersession.old_proposal_id == old)
        )
        assert link.new_proposal_id == new and link.reason == "customer asked for a bit more"
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == old)) is None
        audit = s.scalars(
            select(AuditEvent).where(
                AuditEvent.event == "proposal.superseded", AuditEvent.entity_id == old
            )
        ).one()
        assert (
            audit.actor_id == str(sw["mgr_ctx"].user_id) or audit.actor_id == sw["mgr_ctx"].user_id
        )
        assert audit.payload["new_proposal_id"] == str(new)
        assert audit.payload["switch_reason"] == "customer asked for a bit more"
        assert (
            audit.payload["old_amount_paise"] == 5000 and audit.payload["new_amount_paise"] == 9000
        )
    # The queue shows only the new one.
    pending = {p["proposal_id"] for p in sw["api"].get("/approvals", headers=sw["mgr"]).json()}
    assert str(new) in pending and str(old) not in pending


def test_old_proposal_can_no_longer_be_decided_or_switched_again(sw):
    _, old = sw["new_pending"]()
    assert (
        _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000).status_code
        == 200
    )
    for decision in ("approved", "rejected"):
        r = sw["api"].post(
            f"/approvals/{old}/decision", headers=sw["mgr"], json={"decision": decision}
        )
        assert r.status_code == 409, r.text
    again = _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=8000)
    assert again.status_code == 409
    assert sw["api"].get(f"/approvals/{old}/alternatives", headers=sw["mgr"]).status_code == 409


def test_a_downgrade_can_be_approved_in_the_same_step_and_binds_to_the_new_hash(sw):
    _, old = sw["new_pending"](9000)
    r = _switch(
        sw, sw["mgr"], old, action="free_item_voucher", amount_paise=5000, approve=True,
        note="ok",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    new = uuid.UUID(out["proposal_id"])
    assert out["decision"] == "approved" and out["waiting_for"] is None and out["expires_at"]
    assert out["self_approved"] == "downgrade"
    with tenant_session(sw["tid"], sw["engine"]) as s:
        n = s.get(ActionProposal, new)
        approval = s.scalar(select(Approval).where(Approval.proposal_id == new))
        assert approval.payload_hash == n.payload_hash
        assert approval.decided_by == sw["mgr_ctx"].user_id
        assert n.proposed_by == sw["mgr_ctx"].user_id  # the switcher is the author
        assert check_usable(approval, n, datetime.now(UTC)).ok
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == old)) is None
        event = s.scalar(
            select(AuditEvent).where(
                AuditEvent.event == "approval.approved", AuditEvent.entity_id == new
            )
        )
        assert event.payload["self_approved"] is True
        assert event.payload["self_approval_basis"] == "downgrade"


def test_an_upgrade_by_its_author_waits_for_a_different_person(sw):
    _, old = sw["new_pending"]()
    r = _switch(
        sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000, approve=True,
        note="more",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    new = out["proposal_id"]
    assert out["decision"] is None and out["waiting_for"] == "second_person"
    assert out["self_approved"] is None and out["execution"] == "none"
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert s.get(ActionProposal, uuid.UUID(new)).proposed_by == sw["mgr_ctx"].user_id
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == uuid.UUID(new))) is None
    # The author cannot approve it afterwards either (four-eyes), but may withdraw it.
    deny = sw["api"].post(
        f"/approvals/{new}/decision", headers=sw["mgr"], json={"decision": "approved"}
    )
    assert deny.status_code == 403
    # A different eligible person can.
    ok = sw["api"].post(
        f"/approvals/{new}/decision", headers=sw["hq"], json={"decision": "approved"}
    )
    assert ok.status_code == 200, ok.text


def test_a_same_amount_change_of_remedy_is_not_a_downgrade(sw):
    """A voucher is never 'smaller' than another voucher unless the amount is lower."""
    _, old = sw["new_pending"](9000)
    out = _switch(
        sw, sw["hq"], old, action="free_item_voucher", amount_paise=9500, approve=True
    ).json()
    assert out["decision"] is None and out["waiting_for"] == "second_person"


def test_the_switcher_is_never_auto_approved(sw):
    """Even a voucher under the auto-approve cap waits: a person authored it."""
    _, old = sw["new_pending"](9000)
    out = _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=2000).json()
    assert out["decision"] is None
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert (
            s.scalar(
                select(Approval.id).where(Approval.proposal_id == uuid.UUID(out["proposal_id"]))
            )
            is None
        )


def test_an_owner_override_needs_a_reason_and_is_audited_as_self_approved(sw):
    _, old = sw["new_pending"]()
    limit = sw["settings"]["switch_self_approve_max_paise"]
    assert limit == 50000  # Rs 500
    # Without a reason an hq_owner's upgrade just waits for a second person.
    waits = _switch(sw, sw["hq"], old, action="free_item_voucher", amount_paise=9000, approve=True)
    assert waits.json()["decision"] is None and waits.json()["waiting_for"] == "second_person"
    _, old2 = sw["new_pending"]()
    r = _switch(
        sw, sw["hq"], old2, action="free_item_voucher", amount_paise=9000, approve=True,
        self_approve_reason="only person on shift",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decision"] == "approved" and out["self_approved"] == "owner_override"
    new = uuid.UUID(out["proposal_id"])
    with tenant_session(sw["tid"], sw["engine"]) as s:
        event = s.scalar(
            select(AuditEvent).where(
                AuditEvent.event == "approval.approved", AuditEvent.entity_id == new
            )
        )
        assert event.payload["self_approved"] is True
        assert event.payload["self_approval_basis"] == "owner_override"
        switched = s.scalar(
            select(AuditEvent).where(
                AuditEvent.event == "proposal.superseded", AuditEvent.entity_id == old2
            )
        )
        assert switched.payload["self_approved"] is True
        assert switched.payload["override_reason"] == "only person on shift"


def test_an_owner_override_above_the_limit_stays_pending(sw):
    _, old = sw["new_pending"]()
    alts = _alts(sw, sw["hq"], old)
    if "refund" not in alts:
        pytest.skip("refunds are not offered for this tenant's order")
    amount = sw["settings"]["switch_self_approve_max_paise"] + 1000
    assert alts["refund"]["min_paise"] <= amount <= alts["refund"]["max_paise"]
    r = _switch(
        sw, sw["hq"], old, action="refund", amount_paise=amount, approve=True,
        self_approve_reason="nobody else",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decision"] is None and out["waiting_for"] == "second_person"
    assert out["self_approved"] is None


@pytest.mark.parametrize(
    ("approve", "reason", "status"),
    [(True, "   ", 422), (False, "why not", 422)],
)
def test_a_bad_override_request_is_refused_and_leaves_nothing(sw, approve, reason, status):
    _, old = sw["new_pending"]()
    r = _switch(
        sw, sw["hq"], old, action="free_item_voucher", amount_paise=9000, approve=approve,
        self_approve_reason=reason,
    )  # fmt: skip
    assert r.status_code == status, r.text
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)


def test_only_an_hq_owner_may_ask_for_an_override(sw):
    _, old = sw["new_pending"]()
    r = _switch(
        sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000, approve=True,
        self_approve_reason="I am sure",
    )  # fmt: skip
    assert r.status_code == 403, r.text
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)


def test_a_manager_cannot_approve_above_the_limit_so_it_waits_for_hq(sw):
    _, old = sw["new_pending"]()
    alts = _alts(sw, sw["mgr"], old)
    if "refund" not in alts:
        pytest.skip("refunds are not offered for this tenant's order")
    amount = _refund_over_limit(sw, alts)
    r = _switch(sw, sw["mgr"], old, action="refund", amount_paise=amount, approve=True, note="hq")
    assert r.status_code == 200, r.text
    out = r.json()
    new = out["proposal_id"]
    assert (
        out["decision"] is None and out["waiting_for"] == "hq_owner" and out["execution"] == "none"
    )
    # The manager still cannot decide it; HQ can (limit checks are approvals.decide's, unchanged).
    deny = sw["api"].post(
        f"/approvals/{new}/decision", headers=sw["mgr"], json={"decision": "approved"}
    )
    assert deny.status_code == 403
    with tenant_session(sw["tid"], sw["engine"]) as s:
        case = s.scalar(select(Case).join(ActionProposal, ActionProposal.case_id == Case.id)
                        .where(ActionProposal.id == uuid.UUID(new)))  # fmt: skip
        assert case.owner_user_id is None or case.owner_user_id != sw["mgr_ctx"].user_id
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == uuid.UUID(new))) is None


def test_hq_can_switch_above_the_limit_and_approve_in_one_step(sw):
    _, old = sw["new_pending"]()
    alts = _alts(sw, sw["hq"], old)
    if "refund" not in alts:
        pytest.skip("refunds are not offered for this tenant's order")
    amount = _refund_over_limit(sw, alts)
    r = _switch(sw, sw["hq"], old, action="refund", amount_paise=amount, approve=False)
    assert r.status_code == 200 and r.json()["decision"] is None, r.text
    new = uuid.UUID(r.json()["proposal_id"])
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert s.get(ActionProposal, new).risk == "high"


# --- out of rule ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"action": "free_item_voucher", "amount_paise": 10**9},  # over the voucher limit
        {"action": "free_item_voucher", "amount_paise": 999},  # under the minimum
        {"action": "free_item_voucher", "amount_paise": 5050},  # not whole rupees
        {"action": "free_item_voucher", "amount_paise": 5000},  # nothing changes
        {"action": "free_item_voucher"},  # no amount
        {"action": "refund", "amount_paise": 10**9},  # over the refund cap
        {"action": "loyalty_credit", "amount_paise": 500},  # not a switchable remedy
        {"action": "send_status_update", "amount_paise": 500},
        {"action": "no_such_action", "amount_paise": 500},
    ],
)
def test_amounts_and_remedies_outside_the_rule_are_422_and_leave_nothing(sw, body):
    _, old = sw["new_pending"]()
    r = _switch(sw, sw["hq"], old, approve=True, **body)
    assert r.status_code == 422, r.text
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == old)) is None


@pytest.mark.parametrize("bad", [34900.0, "34900", True, -5, 0])
def test_client_amounts_are_strict_integers(sw, bad):
    _, old = sw["new_pending"]()
    r = _switch(sw, sw["hq"], old, action="free_item_voucher", amount_paise=bad)
    assert r.status_code == 422, r.text


def test_no_proposal_is_left_behind_when_a_switch_is_refused(sw):
    case_id, old = sw["new_pending"]()
    _switch(sw, sw["hq"], old, action="free_item_voucher", amount_paise=10**9)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        n = len(s.scalars(select(ActionProposal.id).where(ActionProposal.case_id == case_id)).all())
        assert n == 1


# --- hash binding ----------------------------------------------------------------------------


def test_an_approval_of_the_old_hash_cannot_execute_the_new_payload_or_a_superseded_one(sw):
    _, old = sw["new_pending"]()
    r = _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000)
    new = uuid.UUID(r.json()["proposal_id"])
    now = datetime.now(UTC)
    with pytest.raises(_Rollback), tenant_session(sw["tid"], sw["engine"]) as s:
        o, n = s.get(ActionProposal, old), s.get(ActionProposal, new)
        # Even a stray approval row of the old proposal (the app cannot make one through
        # decide) is useless: it is for another proposal and another hash ...
        stray = Approval(
            id=uuid.uuid4(), tenant_id=sw["tid"], proposal_id=old, payload_hash=o.payload_hash,
            decision="approved", mode="human", decided_by=sw["mgr_ctx"].user_id,
            decided_at=now, expires_at=now + timedelta(hours=1),
        )  # fmt: skip
        s.add(stray)
        s.flush()
        assert check_usable(stray, n, now).reason == "approval_for_another_proposal"
        # ... and the superseded proposal itself never becomes usable.
        assert check_usable(stray, o, now).reason == "superseded"
        raise _Rollback


def test_deciding_the_superseded_proposal_in_the_engine_is_refused(sw):
    _, old = sw["new_pending"]()
    _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000)
    with pytest.raises(AlreadyDecided), tenant_session(sw["tid"], sw["engine"]) as s:
        decide(s, sw["mgr_ctx"], old, "approved", datetime.now(UTC))


# --- race: the case row lock gives exactly one winner ----------------------------------------


def _race(sw, first, second):
    """`first` runs and holds its transaction open (so holds the case lock); `second` starts
    meanwhile and must wait for the lock, then see the winner's result."""
    holding, release, out = threading.Event(), threading.Event(), {}

    def run_first():
        try:
            with tenant_session(sw["tid"], sw["engine"]) as s:
                first(s)
                holding.set()
                release.wait(10)
        except Exception as exc:  # pragma: no cover - surfaced by the assert below
            out["first"] = exc
            holding.set()

    def run_second():
        try:
            with tenant_session(sw["tid"], sw["engine"]) as s:
                second(s)
            out["second"] = None
        except Exception as exc:
            out["second"] = exc

    t1 = threading.Thread(target=run_first)
    t1.start()
    assert holding.wait(10)
    t2 = threading.Thread(target=run_second)
    t2.start()
    t2.join(1.0)
    assert t2.is_alive(), "the second transaction should be waiting on the case lock"
    release.set()
    t1.join(10)
    t2.join(10)
    assert "first" not in out, out.get("first")
    return out["second"]


def test_race_switch_holds_the_lock_then_approve_old_loses(sw):
    _, old = sw["new_pending"]()
    now = datetime.now(UTC)

    def do_switch(s):
        switch_remedy(s, sw["mgr_ctx"], old, action="free_item_voucher", amount_paise=9000,
                      approve=False, note="x", now=now)  # fmt: skip

    loser = _race(sw, do_switch, lambda s: decide(s, sw["mgr_ctx"], old, "approved", now))
    assert isinstance(loser, AlreadyDecided)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert is_superseded(s, old)
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == old)) is None


def test_race_approve_old_holds_the_lock_then_switch_loses(sw):
    _, old = sw["new_pending"]()
    now = datetime.now(UTC)

    def switch(s):
        switch_remedy(s, sw["mgr_ctx"], old, action="free_item_voucher", amount_paise=9000,
                      approve=False, note="x", now=now)  # fmt: skip

    loser = _race(sw, lambda s: decide(s, sw["mgr_ctx"], old, "approved", now), switch)
    assert isinstance(loser, AlreadyDecided)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == old)) is not None


# --- scope and tenancy -------------------------------------------------------------------------


def test_other_tenant_and_non_staff_cannot_see_or_switch(sw):
    _, old = sw["new_pending"]()
    others = [c for name, c in sw["seeded"].items() if name != sw["tenant_name"]]
    if not others:
        pytest.skip("needs a second tenant")
    other = others[0]
    other_hq = login(sw["api"], other.slug, _by_role(other, "hq_owner")[0].email)
    assert sw["api"].get(f"/approvals/{old}/alternatives", headers=other_hq).status_code == 404
    r = _switch(sw, other_hq, old, action="free_item_voucher", amount_paise=9000)
    assert r.status_code == 404
    customer = login(sw["api"], sw["cfg"].slug, _by_role(sw["cfg"], "customer")[0].email)
    assert (
        _switch(sw, customer, old, action="free_item_voucher", amount_paise=9000).status_code == 403
    )
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)


def test_staff_outside_the_outlet_get_404(sw):
    _, old = sw["new_pending"]()
    cfg = sw["cfg"]
    for u in _by_role(cfg, "location_manager"):
        hdr = login(sw["api"], cfg.slug, u.email)
        locs = sw["api"].get("/me", headers=hdr).json()["location_ids"]
        with tenant_session(sw["tid"], sw["engine"]) as s:
            loc = s.scalar(select(Transaction.location_id).where(Transaction.id == sw["order_id"]))
        if str(loc) not in locs:
            r = _switch(sw, hdr, old, action="free_item_voucher", amount_paise=9000)
            assert r.status_code == 404
            assert sw["api"].get(f"/approvals/{old}/alternatives", headers=hdr).status_code == 404
            return
    pytest.skip("every location manager of this tenant sees the order's outlet")


# --- what the customer is told -----------------------------------------------------------------


def test_the_customer_story_only_shows_the_new_remedy(sw):
    case_id, old = sw["new_pending"]()
    r = _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000)
    new = r.json()["proposal_id"]
    now = datetime.now(UTC)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        case = s.get(Case, case_id)
        status = case_status(s, case, now, "en")
        assert status.proposal_id == new and status.stage == "awaiting_approval"
        steps = case_timeline(s, case, now, "en")
        assert [x.stage for x in steps].count("awaiting_approval") == 1
        assert "90" in " ".join(x.text for x in steps)  # the new amount (Rs 90), not Rs 50
        assert "50" not in " ".join(x.text for x in steps if x.stage == "awaiting_approval")


def test_a_blank_or_missing_why_is_refused(sw):
    _, old = sw["new_pending"]()
    for note in ("", "   "):
        r = _switch(sw, sw["hq"], old, action="free_item_voucher", amount_paise=9000, note=note)
        assert r.status_code == 422, r.text
    r = sw["api"].post(
        f"/approvals/{old}/switch",
        headers=sw["hq"],
        json={"action": "free_item_voucher", "amount_paise": 9000},
    )
    assert r.status_code == 422
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, old)


def test_hq_approving_in_the_same_step_does_not_hand_the_case_over(sw):
    case_id, old = sw["new_pending"]()
    alts = _alts(sw, sw["hq"], old)
    if "refund" not in alts:
        pytest.skip("refunds are not offered for this tenant's order")
    amount = _refund_over_limit(sw, alts)
    r = _switch(sw, sw["hq"], old, action="refund", amount_paise=amount, approve=False)
    assert r.status_code == 200, r.text
    with tenant_session(sw["tid"], sw["engine"]) as s:
        handed = [
            e
            for e in s.scalars(
                select(AuditEvent).where(
                    AuditEvent.event == "case.owner_assigned", AuditEvent.entity_id == case_id
                )
            )
            if "why" in e.payload  # only the switch's hand-over writes this key
        ]
        assert handed == []


def test_retention_treats_a_switched_case_as_settled_once_the_new_one_is_decided(sw):
    case_id, old = sw["new_pending"]()
    now = datetime.now(UTC)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        res = switch_remedy(s, sw["mgr_ctx"], old, action="free_item_voucher",
                            amount_paise=9000, approve=False, note="x", now=now)  # fmt: skip
        new = res.proposal.id
    with tenant_session(sw["tid"], sw["engine"]) as s:
        # The replacement is pending: the case is unsettled. The superseded one adds nothing.
        assert case_id in set(s.scalars(unsettled_case_ids(sw["tid"])))
        decide(s, sw["hq_ctx"], new, "approved", now)  # the switcher authored it: HQ decides
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert case_id not in set(s.scalars(unsettled_case_ids(sw["tid"])))


def test_a_superseded_proposal_does_not_block_closing_the_case(sw):
    case_id, old = sw["new_pending"]()
    now = datetime.now(UTC)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        res = switch_remedy(s, sw["mgr_ctx"], old, action="free_item_voucher",
                            amount_paise=9000, approve=False, note="x", now=now)  # fmt: skip
        decide(s, sw["mgr_ctx"], res.proposal.id, "rejected", now)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        # Old: superseded, never decided. New: rejected. Nothing is owed.
        assert payout_unsettled(s, s.get(Case, case_id)) is False


def test_cutting_your_own_proposal_is_not_a_downgrade(sw):
    """Four eyes cannot be beaten by raising an amount and then 'downgrading' the raise."""
    _, old = sw["new_pending"]()
    raised = _switch(sw, sw["mgr"], old, action="free_item_voucher", amount_paise=9000).json()
    assert raised["decision"] is None
    again = _switch(
        sw,
        sw["mgr"],
        raised["proposal_id"],
        action="free_item_voucher",
        amount_paise=7000,
        approve=True,
    ).json()
    assert again["decision"] is None and again["waiting_for"] == "second_person"
    assert again["self_approved"] is None
    with tenant_session(sw["tid"], sw["engine"]) as s:
        new = uuid.UUID(again["proposal_id"])
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == new)) is None


def test_a_proposal_the_caller_authored_is_not_a_baseline(sw):
    case_id, _ = sw["new_pending"]()
    with tenant_session(sw["tid"], sw["engine"]) as s:
        mine = create_proposal(
            s,
            sw["tid"],
            case_id=case_id,
            action="free_item_voucher",
            params={"transaction_id": str(sw["order_id"]), "value_paise": 9000, "reason": "x"},
            reason="p",
            proposed_by=sw["mgr_ctx"].user_id,
        ).id
    r = _switch(
        sw, sw["mgr"], mine, action="free_item_voucher", amount_paise=5000, approve=True
    ).json()
    assert r["decision"] is None and r["waiting_for"] == "second_person"


def test_someone_else_may_cut_a_raise_and_approve_it(sw):
    _, old = sw["new_pending"]()
    raised = _switch(sw, sw["hq"], old, action="free_item_voucher", amount_paise=9000).json()
    cut = _switch(
        sw,
        sw["mgr"],
        raised["proposal_id"],
        action="free_item_voucher",
        amount_paise=7000,
        approve=True,
    ).json()
    assert cut["decision"] == "approved" and cut["self_approved"] == "downgrade"


# --- a voucher in place of a refund (owner decision 2026-12-24) -----------------------------

SMALL_ORDER_PAISE = 6900  # Rs 69: the owner's example


def _shrink_order(sw, total=SMALL_ORDER_PAISE):
    """The fixture restores the order's total and payment afterwards."""
    with tenant_session(sw["tid"], sw["engine"]) as s:
        s.get(Transaction, sw["order_id"]).total_paise = total
        for p in s.scalars(select(Payment).where(Payment.transaction_id == sw["order_id"])):
            p.amount_paise, p.status = total, "captured"
        return order_facts(s, sw["order_id"])[1].settings


def _bound(settings, refund_cap, uplifts_used=0):
    pct = settings.get("voucher_uplift_max_pct", 0)
    if uplifts_used >= settings.get("voucher_uplift_max_per_90d", 0):
        pct = 0
    return min(settings["voucher_max_paise"], SMALL_ORDER_PAISE, uplift_cap_paise(refund_cap, pct))


def _pending_refund(sw, settings):
    cap = percent_of(SMALL_ORDER_PAISE, settings["refund_max_percent"])
    _, pid = sw["new_pending"](cap, action="refund")
    return cap, pid


def test_a_voucher_switched_from_a_refund_is_bounded_by_that_refund(sw):
    settings = _shrink_order(sw)
    cap, pid = _pending_refund(sw, settings)
    v = _alts(sw, sw["mgr"], pid)["free_item_voucher"]
    assert v["replaces_refund_paise"] == cap
    assert v["max_paise"] == _bound(settings, cap) and v["step_paise"] == 1
    over = _switch(sw, sw["mgr"], pid, action="free_item_voucher", amount_paise=v["max_paise"] + 1)
    assert over.status_code == 422, over.text
    assert any("in place of a refund" in e for e in over.json()["detail"]), over.text
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert not is_superseded(s, pid)  # a refused switch leaves nothing
        links = s.scalars(
            select(ProposalSupersession.id).where(ProposalSupersession.old_proposal_id == pid)
        ).all()
        assert links == []


def test_an_equal_value_voucher_for_a_refund_is_a_downgrade_with_paise(sw):
    settings = _shrink_order(sw)
    cap, pid = _pending_refund(sw, settings)
    r = _switch(sw, sw["mgr"], pid, action="free_item_voucher", amount_paise=cap, approve=True)
    assert r.status_code == 200, r.text
    assert r.json()["self_approved"] == "downgrade"


def test_an_uplifted_voucher_waits_for_a_person_and_records_the_bonus(sw):
    settings = _shrink_order(sw)
    cap, pid = _pending_refund(sw, settings)
    top = _bound(settings, cap)
    if top <= cap:
        pytest.skip("this pack's bonus cannot exceed the refund on this order")
    r = _switch(sw, sw["mgr"], pid, action="free_item_voucher", amount_paise=top, approve=True)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decision"] is None and out["waiting_for"] == "second_person"
    with tenant_session(sw["tid"], sw["engine"]) as s:
        audit = s.scalars(
            select(AuditEvent).where(
                AuditEvent.event == "proposal.superseded", AuditEvent.entity_id == pid
            )
        ).one()
        assert audit.payload["checks"]["voucher_uplifted"] is True
        assert audit.payload["checks"]["voucher_replacement_cap_paise"] == top


def test_the_bonus_stops_after_the_customer_used_it_up(sw):
    settings = _shrink_order(sw)
    limit = settings.get("voucher_uplift_max_per_90d", 0)
    cap = percent_of(SMALL_ORDER_PAISE, settings["refund_max_percent"])
    if _bound(settings, cap) <= cap or limit < 1:
        pytest.skip("this pack gives no bonus above the refund on this order")
    for _ in range(limit):
        _, pid = _pending_refund(sw, settings)
        top = _alts(sw, sw["mgr"], pid)["free_item_voucher"]["max_paise"]
        assert top > cap
        new = _switch(sw, sw["mgr"], pid, action="free_item_voucher", amount_paise=top).json()
        with tenant_session(sw["tid"], sw["engine"]) as s:  # another person approves it
            decide(s, sw["hq_ctx"], uuid.UUID(new["proposal_id"]), "approved", datetime.now(UTC))
    _, pid = _pending_refund(sw, settings)
    v = _alts(sw, sw["mgr"], pid)["free_item_voucher"]
    assert v["max_paise"] == _bound(settings, cap, uplifts_used=limit)
    assert v["max_paise"] <= cap  # no bonus left: never more than the refund


def test_a_standalone_voucher_switch_keeps_todays_range(sw):
    _shrink_order(sw)
    _, pid = sw["new_pending"](2000)  # a voucher case with no category and no refund
    v = _alts(sw, sw["mgr"], pid)["free_item_voucher"]
    assert v["replaces_refund_paise"] is None and v["step_paise"] == 100
    assert v["max_paise"] == min(sw["settings"]["voucher_max_paise"], SMALL_ORDER_PAISE)


def _uplifted_pending(sw, settings):
    """A refund case switched by the manager to the largest voucher (a bonus over the refund),
    waiting for another person. Returns (refund_cap, new_proposal_id)."""
    cap, pid = _pending_refund(sw, settings)
    top = _alts(sw, sw["mgr"], pid)["free_item_voucher"]["max_paise"]
    assert top > cap
    new = _switch(sw, sw["mgr"], pid, action="free_item_voucher", amount_paise=top).json()
    return cap, uuid.UUID(new["proposal_id"])


def _needs_bonus(settings):
    cap = percent_of(SMALL_ORDER_PAISE, settings["refund_max_percent"])
    if _bound(settings, cap) <= cap or settings.get("voucher_uplift_max_per_90d", 0) < 1:
        pytest.skip("this pack gives no bonus above the refund on this order")


def test_an_approved_uplifted_voucher_is_counted_once(sw):
    from app.engine.voucher_bound import uplifts_90d

    settings = _shrink_order(sw)
    _needs_bonus(settings)
    now = datetime.now(UTC)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        customer = s.get(Transaction, sw["order_id"]).customer_id
        before = uplifts_90d(s, customer, now)
    _, new = _uplifted_pending(sw, settings)
    with tenant_session(sw["tid"], sw["engine"]) as s:
        decide(s, sw["hq_ctx"], new, "approved", datetime.now(UTC))
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert uplifts_90d(s, customer, datetime.now(UTC)) == before + 1
        assert uplifts_90d(s, customer, datetime.now(UTC), exclude_proposal=new) == before


def test_an_owner_override_never_approves_a_bonus_over_the_refund(sw):
    settings = _shrink_order(sw)
    _needs_bonus(settings)
    cap, pid = _pending_refund(sw, settings)
    top = _alts(sw, sw["hq"], pid)["free_item_voucher"]["max_paise"]
    assert top <= settings["switch_self_approve_max_paise"], "inside the override limit"
    r = _switch(
        sw, sw["hq"], pid, action="free_item_voucher", amount_paise=top, approve=True,
        self_approve_reason="nobody else is in today",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["decision"] is None and out["self_approved"] is None
    assert out["waiting_for"] == "second_person"


def test_race_two_cases_of_one_customer_cannot_both_take_the_last_bonus(sw):
    """The customer row lock serialises the bonus count across that customer's cases."""
    settings = _shrink_order(sw)
    _needs_bonus(settings)
    limit = settings["voucher_uplift_max_per_90d"]
    for _ in range(limit - 1):  # leave exactly one bonus
        _, new = _uplifted_pending(sw, settings)
        with tenant_session(sw["tid"], sw["engine"]) as s:
            decide(s, sw["hq_ctx"], new, "approved", datetime.now(UTC))
    _, first = _uplifted_pending(sw, settings)
    _, second = _uplifted_pending(sw, settings)
    now = datetime.now(UTC)
    loser = _race(
        sw,
        lambda s: decide(s, sw["hq_ctx"], first, "approved", now),
        lambda s: decide(s, sw["hq_ctx"], second, "approved", now),
    )
    assert isinstance(loser, NotEligible), loser
    with tenant_session(sw["tid"], sw["engine"]) as s:
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == first)) is not None
        assert s.scalar(select(Approval.id).where(Approval.proposal_id == second)) is None


def test_cutting_an_uplifted_voucher_is_not_a_self_approved_downgrade(sw):
    """Smaller than someone else's bonus voucher can still be a bonus over the refund."""
    settings = _shrink_order(sw)
    _needs_bonus(settings)
    cap, pid = _pending_refund(sw, settings)
    top = _alts(sw, sw["hq"], pid)["free_item_voucher"]["max_paise"]
    if top - 1 <= cap:
        pytest.skip("no room for a smaller voucher that is still above the refund")
    raised = _switch(sw, sw["hq"], pid, action="free_item_voucher", amount_paise=top).json()
    cut = _switch(
        sw, sw["mgr"], raised["proposal_id"], action="free_item_voucher", amount_paise=top - 1,
        approve=True,
    ).json()  # fmt: skip
    assert cut["decision"] is None and cut["self_approved"] is None
    assert cut["waiting_for"] == "second_person"


def test_race_open_case_and_approval_on_one_case_finish_without_deadlock(sw):
    """A customer reopening their case and an approver deciding it both lock the case before
    the customer, so one waits for the other instead of deadlocking."""
    from app.core.models import Customer
    from app.engine.cases import open_case

    settings = _shrink_order(sw)
    _needs_bonus(settings)
    _, voucher = _uplifted_pending(sw, settings)  # this test's only open case on the order
    with tenant_session(sw["tid"], sw["engine"]) as s:
        customer = s.get(Transaction, sw["order_id"]).customer_id
        user_id = s.scalar(select(Customer.user_id).where(Customer.id == customer))
        if user_id is None:
            pytest.skip("the order's customer has no sign-in")
        cust_ctx = load_context(s, sw["tid"], user_id)
    now = datetime.now(UTC)

    def reopen(s):
        open_case(s, cust_ctx, transaction_id=sw["order_id"], category=None,
                  message="any news?", now=now)  # fmt: skip

    loser = _race(sw, reopen, lambda s: decide(s, sw["hq_ctx"], voucher, "approved", now))
    assert loser is None  # the approval waited for the case lock, then went through
