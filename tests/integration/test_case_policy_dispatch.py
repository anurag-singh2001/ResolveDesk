"""A withdrawn policy stops new work. Existing provider outcomes still reconcile by key."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.connectors.base import RefundOutcome
from app.connectors.mock_connectors import MockPaymentConnector, MockVoucherConnector
from app.core.db import tenant_session
from app.core.models import ActionProposal, Approval, Case, Execution, Membership, Transaction
from app.core.settings_resolver import tenant_pack
from app.core.tenancy import load_context
from app.engine import executor, lifecycle
from app.engine.approvals import NotEligible, auto_decide, check_usable, evaluate_proposal
from app.engine.ask_customer import ask_customer
from app.engine.executor import ExecutionRefused, execute_refund
from app.engine.proposals import ProposalError, create_proposal, policy_current
from app.engine.switch import alternatives
from app.engine.voucher_executor import execute_voucher
from mocks.base import Chaos
from mocks.registry import get_mock, merchant_id_for
from tests.integration import test_ask_customer as offers
from tests.integration import test_policy_pdf_api as pdf
from tests.integration import test_refund_executor as refunds

world = refunds.world
clean_mocks = refunds.clean_mocks
patch_embedder = pdf.patch_embedder
uploaded_docs = pdf.uploaded_docs
temporary_hq = pdf.temporary_hq
ask = offers.ask


@pytest.fixture
def withdraw(api, app_engine, world, uploaded_docs):
    """Publish a reviewed policy for this pack's real category and server-linked order."""
    w = world
    headers = pdf._headers(api, w["cfg"], "hq_owner")
    with tenant_session(w["tid"], app_engine) as db:
        category = next(k for k, v in tenant_pack(db).remedies.items() if v == "voucher")
        case = db.get(Case, w["case_id"])
        case.category = category
        case.status = "awaiting_approval"
    response = pdf._upload(
        api,
        headers,
        uploaded_docs,
        w["cfg"].slug,
        topic=f"case_{category}",
        effective_from="2000-01-01",
    )
    assert response.status_code == 201, response.text
    key = response.json()["doc_key"]
    pdf._publish(api, headers, key, category="policy")

    def revoke():
        assert api.post(f"/policies/{key}/revoke", headers=headers).status_code == 200

    return revoke


def _voucher(engine, w, **kwargs):
    with tenant_session(w["tid"], engine) as db:
        proposal = create_proposal(
            db,
            w["tid"],
            case_id=w["case_id"],
            action="free_item_voucher",
            reason="review",
            params={"transaction_id": str(w["order_id"]), "value_paise": 100, "reason": "test"},
            basis=[{"code": "approver_set", "params": {}}],
            **kwargs,
        )
        return proposal.id


def test_withdrawal_blocks_approval_switch_offer_and_stale_draft(app_engine, world, withdraw):
    w = world
    pid = _voucher(app_engine, w)
    with tenant_session(w["tid"], app_engine) as db:
        proposal = db.get(ActionProposal, pid)
        assert policy_current(db, proposal)
        assert set(proposal.validation) == {"basis", "case_policy_fingerprint"}
        fingerprint = proposal.validation["case_policy_fingerprint"]
        assert len(fingerprint) == 64
    withdraw()
    with pytest.raises(ProposalError, match="case_policy_changed"):
        _voucher(app_engine, w, expected_policy_fingerprint=fingerprint)
    with pytest.raises(NotEligible, match="case_policy_changed"):
        refunds.approve(app_engine, w, pid)
    now = datetime.now(UTC)
    with tenant_session(w["tid"], app_engine) as db:
        proposal = db.get(ActionProposal, pid)
        assert not policy_current(db, proposal)
        _, _, _, result = evaluate_proposal(db, w["hq"], proposal, now)
        assert not result.ok and "case_policy_changed" in result.errors
        assert auto_decide(db, w["tid"], pid, now) is None
        with pytest.raises(NotEligible, match="case_policy_changed"):
            alternatives(db, w["hq"], pid)
        with pytest.raises(NotEligible, match="case_policy_changed"):
            ask_customer(db, w["hq"], pid, [], now)
        assert db.scalar(select(Approval.id).where(Approval.proposal_id == pid)) is None


def test_withdrawal_after_approval_escalates_unsent_work(app_engine, world, withdraw):
    w = world
    pid = refunds.propose(app_engine, w, refunds.small(w))
    refunds.approve(app_engine, w, pid)
    withdraw()
    assert lifecycle.execute_and_verify(app_engine, w["tid"], pid) == "escalated"
    with tenant_session(w["tid"], app_engine) as db:
        assert db.get(Case, w["case_id"]).status == "escalated"
        assert db.get(Case, w["case_id"]).owner_user_id == w["hq"].user_id
        assert db.scalar(select(Execution.id).where(Execution.proposal_id == pid)) is None
    assert not refunds.ledger(app_engine, w) and not refunds.provider_ops(w)


def test_new_policy_hides_previous_offer_and_blocks_cached_choice(
    api, app_engine, ask, uploaded_docs
):
    case_id, pid = ask["new_pending"]()
    with tenant_session(ask["tid"], app_engine) as db:
        category = next(k for k, v in tenant_pack(db).remedies.items() if v == "voucher")
        db.get(Case, case_id).category = category
    assert offers._ask(ask, pid).status_code == 201
    url = f"/cases/{case_id}/offer"
    code = api.get(url, headers=ask["me"]).json()["options"][0]["code"]
    doc = pdf._upload(
        api,
        ask["hq"],
        uploaded_docs,
        ask["cfg"].slug,
        topic=f"case_{category}",
        effective_from="2000-01-01",
    )
    pdf._publish(api, ask["hq"], doc.json()["doc_key"], category="policy")
    refreshed = api.get(url, headers=ask["me"]).json()
    assert refreshed["state"] == "review" and refreshed["options"] == []
    answer = api.put(f"{url}-choice", json={"option": code}, headers=ask["me"])
    assert answer.status_code == 422
    assert offers._offer_row(ask, pid).new_proposal_id is None


def test_reconciliation_requires_the_orders_brand_even_at_an_allowed_location(
    api, app_engine, world, monkeypatch
):
    from app.api import deps, routes_approvals

    w = world
    pid = refunds.propose(app_engine, w, refunds.small(w))
    headers = pdf._headers(api, w["cfg"], "location_manager")
    with tenant_session(w["tid"], app_engine) as db:
        order = db.get(Transaction, w["order_id"])
        location, brand = order.location_id, order.brand_id
    allowed_brand = uuid4()
    queued = []

    def scoped(session, tenant_id, user_id):
        ctx = load_context(session, tenant_id, user_id)
        return replace(
            ctx, location_ids=frozenset({location}), brand_ids=frozenset({allowed_brand})
        )

    monkeypatch.setattr(deps, "load_context", scoped)
    monkeypatch.setattr(routes_approvals, "_run_reconcile", lambda *args: queued.append(args[2]))
    url = f"/approvals/{pid}/reconcile"
    denied = api.post(url, headers=headers)
    missing = api.post(f"/approvals/{uuid4()}/reconcile", headers=headers)
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json() and queued == []
    allowed_brand = brand
    assert api.post(url, headers=headers).status_code == 202
    assert queued == [pid]


def test_approver_loses_authority_even_if_same_membership_is_restored(
    app_engine, temporary_hq, world
):
    w = world
    uid, _ = temporary_hq
    with tenant_session(w["tid"], app_engine) as db:
        actor = load_context(db, w["tid"], uid)
    pid = refunds.propose(app_engine, w, refunds.small(w))
    refunds.approve(app_engine, w, pid, ctx=actor)
    for role in ("location_manager", "hq_owner"):
        with tenant_session(w["tid"], app_engine) as db:
            db.get(Membership, actor.membership_id).role = role
        with pytest.raises(ExecutionRefused, match="approver_changed"):
            execute_refund(app_engine, w["hq"], pid)
    assert not refunds.provider_ops(w) and not refunds.ledger(app_engine, w)


@pytest.mark.parametrize("when", ["after_reservation", "during_backoff"])
def test_refund_rechecks_before_each_provider_write(app_engine, world, withdraw, monkeypatch, when):
    w = world
    pid = refunds.propose(app_engine, w, refunds.small(w))
    refunds.approve(app_engine, w, pid)
    attempts = []
    reserve = executor._reserve

    def reserve_then_withdraw(*args):
        job = reserve(*args)
        withdraw()
        return job

    def unavailable(self, ctx, key, payment_reference, amount_paise):
        attempts.append(key)
        withdraw()
        return RefundOutcome("unavailable")

    if when == "after_reservation":
        monkeypatch.setattr(executor, "_reserve", reserve_then_withdraw)
    monkeypatch.setattr(MockPaymentConnector, "refund", unavailable)
    with pytest.raises(ExecutionRefused, match="case_policy_changed"):
        execute_refund(app_engine, w["hq"], pid)
    assert attempts == ([] if when == "after_reservation" else [executor.refund_key(pid)])
    assert [r.status for r in refunds.ledger(app_engine, w)] == ["pending_reconciliation"]
    assert not refunds.provider_ops(w)


@pytest.mark.parametrize("kind", ["payment", "vouchers"])
def test_withdrawal_allows_lookup_but_never_replays_confirmed_work(
    app_engine, world, withdraw, monkeypatch, kind
):
    w = world
    if kind == "payment":
        pid = refunds.propose(app_engine, w, refunds.small(w))
        execute, connector, method = execute_refund, MockPaymentConnector, "refund"
    else:
        pid = _voucher(app_engine, w)
        execute, connector, method = execute_voucher, MockVoucherConnector, "issue"
    refunds.approve(app_engine, w, pid)
    provider = get_mock(kind)
    merchant = merchant_id_for(w["tid"])
    provider.set_chaos(Chaos(accept_then_timeout_rate=1.0), merchant)
    assert execute(app_engine, w["hq"], pid).status == "unknown"
    provider.set_chaos(Chaos(), merchant)
    withdraw()
    with tenant_session(w["tid"], app_engine) as db:
        proposal = db.get(ActionProposal, pid)
        approval = db.scalar(select(Approval).where(Approval.proposal_id == pid))
        assert check_usable(approval, proposal, datetime.now(UTC)).reason == "case_policy_changed"

    def forbid_replay(*args, **kwargs):
        pytest.fail("a provider lookup must never issue the remedy again")

    monkeypatch.setattr(connector, method, forbid_replay)
    assert lifecycle.reconcile_and_verify(app_engine, w["tid"], pid) == "resolved"
    assert execute(app_engine, w["hq"], pid).status == "succeeded"
    assert len(provider.operations(merchant)) == 1
