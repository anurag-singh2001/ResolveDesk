"""The no-LLM refund flow over HTTP, for every tenant (PROJECT.md section 19, day 2 done-when:
"a refund resolves via API with no LLM, for both tenants")."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select, update

from app.actions.base import get_action
from app.api.deps import get_clock
from app.config import get_settings
from app.core.db import tenant_session
from app.core.models import (
    ActionProposal,
    Approval,
    AuditEvent,
    Case,
    Customer,
    Execution,
    LineItem,
    Location,
    RefundOperation,
    Ticket,
    TicketMessage,
    Transaction,
    User,
    Verification,
)
from app.core.money import percent_of
from app.core.tenancy import tenant_id_for
from app.engine.approvals import check_usable
from app.engine.cases import MAX_CUSTOMER_MESSAGES
from app.engine.eligibility import order_facts
from mocks.base import Chaos
from mocks.registry import get_mock, merchant_id_for, reset_mocks
from tests.helpers import login


@pytest.fixture(autouse=True)
def clean_mocks():
    reset_mocks()
    yield
    reset_mocks()


@pytest.fixture
def flow(api, app_engine, maint_engine, seeded_history, tenant):
    """A demo customer, one of their orders with one item marked missing, and staff logins."""
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    customer = next(u for u in cfg.users if u.role == "customer")
    with tenant_session(tid, app_engine) as s:
        user_id = s.scalar(select(User.id).where(User.email == customer.email))
        customer_id = s.scalar(select(Customer.id).where(Customer.user_id == user_id))
        order = s.scalars(
            select(Transaction)
            .where(Transaction.customer_id == customer_id)
            .order_by(Transaction.placed_at.desc())
            .limit(1)
        ).one()
        line = s.scalars(
            select(LineItem)
            .where(LineItem.transaction_id == order.id)
            .order_by(LineItem.unit_price_paise.desc())
            .limit(1)
        ).one()
        info = {
            "tid": tid,
            "cfg": cfg,
            "order_id": order.id,
            "line_id": line.id,
            "missing_paise": line.unit_price_paise,
            "qty": line.quantity,
            "customer_email": customer.email,
        }
        s.execute(
            update(LineItem)
            .where(LineItem.id == line.id)
            .values(quantity_fulfilled=line.quantity - 1)
        )
    info["customer"] = login(api, cfg.slug, customer.email)
    info["hq"] = login(api, cfg.slug, next(u.email for u in cfg.users if u.role == "hq_owner"))
    yield info
    with tenant_session(tid, app_engine) as s:
        s.execute(
            update(LineItem)
            .where(LineItem.id == info["line_id"])
            .values(quantity_fulfilled=info["qty"])
        )
    with tenant_session(tid, maint_engine) as s:
        # Tickets opened with the case go first (deleting a case only unlinks its ticket).
        case_ids = select(Case.id).where(
            Case.tenant_id == tid, Case.transaction_id == info["order_id"]
        )
        s.execute(delete(Ticket).where(Ticket.tenant_id == tid, Ticket.case_id.in_(case_ids)))
        s.execute(
            delete(RefundOperation).where(
                RefundOperation.tenant_id == tid,
                RefundOperation.transaction_id == info["order_id"],
            )
        )
        s.execute(
            delete(Case).where(Case.tenant_id == tid, Case.transaction_id == info["order_id"])
        )


def _open(api, f, category="missing_items", message="One item was missing from my order."):
    resp = api.post(
        "/cases",
        headers=f["customer"],
        json={
            "transaction_id": str(f["order_id"]),
            "category": category,
            "message": message,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_refund_resolves_over_http_with_no_llm(api, flow):
    f = flow
    opened = _open(api, f)
    assert opened["stage"] == "awaiting_approval" and opened["action"] == "refund"
    assert opened["amount_paise"] == f["missing_paise"]

    def update():
        res = api.get("/customer/updates", headers=f["customer"])
        assert res.status_code == 200 and "no-store" in res.headers["cache-control"]
        return next(u for u in res.json() if u["case_id"] == opened["id"])

    pending = update()
    assert pending["stage"] == "awaiting_approval"
    assert update()["update_id"] == pending["update_id"]
    assert api.get("/customer/updates", headers=f["hq"]).status_code == 403
    queue = api.get("/approvals", headers=f["hq"]).json()
    item = next(p for p in queue if p["case_id"] == opened["id"])
    assert item["eligible"] and item["amount_paise"] == f["missing_paise"]

    decided = api.post(
        f"/approvals/{item['proposal_id']}/decision", headers=f["hq"], json={"decision": "approved"}
    )
    assert decided.status_code == 200 and decided.json()["execution"] == "queued"

    final = api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()
    assert final["stage"] == "confirmed", final
    done = update()
    assert done["update_id"] != pending["update_id"]
    history = api.get(f"/cases/{opened['id']}/timeline", headers=f["customer"]).json()
    assert history[-1]["at"] == done["updated_at"]
    for key in ("stage", "action", "amount_paise", "message", "transaction_id"):
        assert done[key] == final[key]
    assert len(get_mock("payment").operations(merchant_id_for(f["tid"]))) == 1


def test_customer_sees_processing_not_success_after_a_timeout(api, flow):
    f = flow
    opened = _open(api, f)
    get_mock("payment").set_chaos(Chaos(accept_then_timeout_rate=1.0), merchant_id_for(f["tid"]))
    api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["hq"],
        json={"decision": "approved"},
    )
    mid = api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()
    updates = api.get("/customer/updates", headers=f["customer"]).json()
    assert next(u for u in updates if u["case_id"] == opened["id"])["stage"] == "processing"
    assert mid["stage"] == "processing"  # never "confirmed" without the provider saying so
    get_mock("payment").set_chaos(Chaos(), merchant_id_for(f["tid"]))
    assert (
        api.post(f"/approvals/{opened['proposal_id']}/reconcile", headers=f["hq"]).status_code
        == 202
    )
    assert api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()["stage"] == "confirmed"
    assert len(get_mock("payment").operations(merchant_id_for(f["tid"]))) == 1


def test_rejection_is_reported_honestly(api, flow):
    f = flow
    opened = _open(api, f)
    api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["hq"],
        json={"decision": "rejected", "note": "photo shows all items"},
    )
    assert api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()["stage"] == "declined"
    assert get_mock("payment").operations(merchant_id_for(f["tid"])) == []


def test_second_decision_is_409(api, flow):
    f = flow
    opened = _open(api, f)
    url = f"/approvals/{opened['proposal_id']}/decision"
    assert api.post(url, headers=f["hq"], json={"decision": "approved"}).status_code == 200
    assert api.post(url, headers=f["hq"], json={"decision": "rejected"}).status_code == 409


def test_unmapped_category_escalates(api, flow):
    f = flow
    opened = _open(api, f, category="payment_issue")
    assert opened["stage"] == "escalated" and opened["proposal_id"] is None


def test_staff_cannot_open_cases_and_customers_cannot_decide(api, flow):
    f = flow
    body = {"transaction_id": str(f["order_id"]), "category": "missing_items", "message": "x"}
    assert api.post("/cases", headers=f["hq"], json=body).status_code == 403
    opened = _open(api, f)
    resp = api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["customer"],
        json={"decision": "approved"},
    )
    assert resp.status_code == 403


def test_customer_cannot_open_a_case_on_someone_elses_order(api, app_engine, flow):
    f = flow
    with tenant_session(f["tid"], app_engine) as s:
        own = s.scalar(
            select(Customer.id)
            .join(User, User.id == Customer.user_id)
            .where(User.email == f["customer_email"])
        )
        other = s.scalar(select(Transaction.id).where(Transaction.customer_id != own).limit(1))
    resp = api.post(
        "/cases",
        headers=f["customer"],
        json={"transaction_id": str(other), "category": "missing_items", "message": "mine?"},
    )
    assert resp.status_code == 404
    assert resp.json() == {"detail": "not found"}
    resp = api.post(
        "/cases",
        headers=f["customer"],
        json={"transaction_id": str(uuid.uuid4()), "category": "missing_items", "message": "x"},
    )
    assert resp.status_code == 404


def test_case_events_are_staff_only_and_redacted(api, flow):
    f = flow
    opened = _open(api, f)
    assert api.get(f"/cases/{opened['id']}/events", headers=f["customer"]).status_code == 403
    events = api.get(f"/cases/{opened['id']}/events", headers=f["hq"]).json()
    opened_event = next(e for e in events if e["event"] == "case.opened")
    assert opened_event["payload"]["message"] == "[redacted]"


def test_missing_items_refund_never_exceeds_the_percent_cap(api, app_engine, flow):
    """Everything missing: the proposal is capped, so it stays approvable."""
    from app.core.money import percent_of
    from app.engine.eligibility import order_facts

    f = flow
    with tenant_session(f["tid"], app_engine) as s:
        lines = s.scalars(select(LineItem).where(LineItem.transaction_id == f["order_id"])).all()
        saved = {li.id: li.quantity_fulfilled for li in lines}
        s.execute(
            update(LineItem)
            .where(LineItem.transaction_id == f["order_id"])
            .values(quantity_fulfilled=0)
        )
        order, facts = order_facts(s, f["order_id"])
        cap = percent_of(order.total_paise, facts.settings["refund_max_percent"])
    try:
        opened = _open(api, f)
        assert opened["amount_paise"] <= cap
        item = next(
            p for p in api.get("/approvals", headers=f["hq"]).json() if p["case_id"] == opened["id"]
        )
        assert item["eligible"], item["errors"]
    finally:
        with tenant_session(f["tid"], app_engine) as s:
            for line_id, qty in saved.items():
                s.execute(
                    update(LineItem).where(LineItem.id == line_id).values(quantity_fulfilled=qty)
                )


def test_reopening_the_same_order_returns_the_open_case(api, app_engine, flow):
    f = flow
    first, again = _open(api, f), _open(api, f)
    assert again["id"] == first["id"]
    pending = [
        p for p in api.get("/approvals", headers=f["hq"]).json() if p["case_id"] == first["id"]
    ]
    assert len(pending) == 1  # no second proposal
    with tenant_session(f["tid"], app_engine) as s:
        thread = s.scalars(
            select(TicketMessage.author)
            .join(Ticket, Ticket.id == TicketMessage.ticket_id)
            .where(Ticket.case_id == uuid.UUID(first["id"]))
        ).all()
    assert thread.count("customer") == 2  # the second report is kept on the same thread
    assert thread.count("system") == 1  # one code-templated update ("waiting for approval")


def test_an_approved_but_stuck_refund_is_not_shown_as_progressing(api, app_engine, flow):
    """Approved long ago and never executed: the customer is told it needs a check."""
    from datetime import UTC, datetime, timedelta

    from app.core.tenancy import load_context
    from app.engine.approvals import decide

    f = flow
    opened = _open(api, f)
    hq_email = next(u.email for u in f["cfg"].users if u.role == "hq_owner")
    with tenant_session(f["tid"], app_engine) as s:
        hq = load_context(s, f["tid"], s.scalar(select(User.id).where(User.email == hq_email)))
        decide(
            s,
            hq,
            uuid.UUID(opened["proposal_id"]),
            "approved",
            datetime.now(UTC) - timedelta(days=2),
        )
    stage = api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()["stage"]
    assert stage == "escalated"
    assert _stages(api, opened["id"], f["customer"])[-1] == "escalated"  # timeline agrees


def test_an_approval_expired_under_the_dev_clock_is_reported_as_stuck(api, app_engine, flow):
    """Approved but not executed: fine now, "needs a check" once the dev clock passes expiry."""
    from datetime import UTC, datetime

    import app.api.deps as deps
    from app.core.tenancy import load_context
    from app.engine.approvals import decide

    f = flow
    opened = _open(api, f)
    hq_email = next(u.email for u in f["cfg"].users if u.role == "hq_owner")
    with tenant_session(f["tid"], app_engine) as s:
        hq = load_context(s, f["tid"], s.scalar(select(User.id).where(User.email == hq_email)))
        decide(s, hq, uuid.UUID(opened["proposal_id"]), "approved", datetime.now(UTC))
    url = f"/cases/{opened['id']}"
    try:
        assert api.get(url, headers=f["customer"]).json()["stage"] != "escalated"
        resp = api.post("/admin/clock", headers=f["hq"], json={"advance_seconds": 86400})
        assert resp.status_code == 200
        body = api.get(url, headers=f["customer"]).json()
        assert body["stage"] == "escalated" and "confirmed" not in body["message"].lower()
        assert _stages(api, opened["id"], f["customer"])[-1] == "escalated"  # timeline agrees
        # Display only: at real time the approval is still usable, so nothing could execute early.
        with tenant_session(f["tid"], app_engine) as s:
            proposal = s.get(ActionProposal, uuid.UUID(opened["proposal_id"]))
            approval = s.scalar(select(Approval).where(Approval.proposal_id == proposal.id))
            assert check_usable(approval, proposal, datetime.now(UTC)).ok
    finally:
        deps.reset_clock()
    assert api.get(url, headers=f["customer"]).json()["stage"] != "escalated"


def test_a_decision_made_under_the_dev_clock_is_stamped_in_real_time(api, app_engine, flow):
    """The clock offset is display-only: approval writes use real time (hard rule 6)."""
    from datetime import UTC, datetime, timedelta

    import app.api.deps as deps

    f = flow
    opened = _open(api, f)
    try:
        api.post("/admin/clock", headers=f["hq"], json={"advance_seconds": 15 * 86400})
        resp = api.post(
            f"/approvals/{opened['proposal_id']}/decision",
            headers=f["hq"],
            json={"decision": "approved"},
        )
        assert resp.status_code == 200, resp.text
    finally:
        deps.reset_clock()
    now = datetime.now(UTC)
    with tenant_session(f["tid"], app_engine) as s:
        approval = s.scalar(
            select(Approval).where(Approval.proposal_id == uuid.UUID(opened["proposal_id"]))
        )
        assert abs(now - approval.decided_at) < timedelta(minutes=2)
        ttl = approval.expires_at - approval.decided_at
        assert abs(now + ttl - approval.expires_at) < timedelta(minutes=2)  # expiry from real now
        assert approval.expires_at < now + timedelta(days=1)


def test_fair_use_count_ignores_a_decision_made_under_the_dev_clock(api, app_engine, flow):
    from datetime import UTC, datetime

    import app.api.deps as deps
    from app.core.settings_resolver import effective_settings
    from app.engine.eligibility import fair_use

    f = flow
    opened = _open(api, f)

    def count() -> int:
        with tenant_session(f["tid"], app_engine) as s:
            case = s.get(Case, uuid.UUID(opened["id"]))
            settings = effective_settings(s)
            return fair_use(s, case.customer_id, settings, datetime.now(UTC)).grants_30d

    before = count()
    try:
        api.post("/admin/clock", headers=f["hq"], json={"advance_seconds": 15 * 86400})
        resp = api.post(
            f"/approvals/{opened['proposal_id']}/decision",
            headers=f["hq"],
            json={"decision": "approved"},
        )
        assert resp.status_code == 200, resp.text
    finally:
        deps.reset_clock()
    assert count() == before + 1  # a future-stamped decision would not have counted


def test_case_list_is_scoped_to_the_caller(api, app_engine, flow):
    f = flow
    opened = _open(api, f)
    mine = api.get("/cases", headers=f["customer"]).json()
    assert opened["id"] in {c["id"] for c in mine}
    assert opened["id"] in {c["id"] for c in api.get("/cases", headers=f["hq"]).json()}
    others = [u for u in f["cfg"].users if u.role == "customer" and u.email != f["customer_email"]]
    for other in others:
        theirs = api.get("/cases", headers=login(api, f["cfg"].slug, other.email)).json()
        assert opened["id"] not in {c["id"] for c in theirs}


@pytest.fixture
def agents_mode(monkeypatch):
    import app.api.routes_cases as routes

    runs = []
    agents = routes.get_settings().model_copy(update={"engine_mode": "agents"})
    monkeypatch.setattr(routes, "get_settings", lambda: agents)
    monkeypatch.setattr(routes, "run_agents", lambda *a: runs.append(a))
    return runs


def test_free_text_case_is_queued_for_the_agents(api, app_engine, flow, agents_mode):
    f = flow
    resp = api.post(
        "/cases",
        headers=f["customer"],
        json={"transaction_id": str(f["order_id"]), "message": "Something was missing."},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["stage"], body["category"], body["proposal_id"]) == ("investigating", None, None)
    assert len(agents_mode) == 1  # exactly one run scheduled
    with tenant_session(f["tid"], app_engine) as s:
        ticket = s.scalar(select(Ticket.category).where(Ticket.case_id == uuid.UUID(body["id"])))
    assert ticket == "unknown"
    again = api.post(
        "/cases",
        headers=f["customer"],
        json={"transaction_id": str(f["order_id"]), "message": "Hello? Still missing."},
    )
    assert again.json()["id"] == body["id"]  # same open case


def test_category_is_required_outside_agents_mode(api, flow):
    f = flow
    resp = api.post(
        "/cases",
        headers=f["customer"],
        json={"transaction_id": str(f["order_id"]), "message": "Something was missing."},
    )
    assert resp.status_code == 422


def test_cases_and_approvals_carry_the_frontend_fields(api, app_engine, flow):
    f = flow
    opened = _open(api, f)
    with tenant_session(f["tid"], app_engine) as s:
        order = s.get(Transaction, f["order_id"])
        location_name = s.scalar(select(Location.name).where(Location.id == order.location_id))
        order_ref = order.external_ref
    assert opened["order_ref"] == order_ref
    assert opened["created_at"]
    cases = api.get("/cases", headers=f["customer"]).json()
    assert next(c for c in cases if c["id"] == opened["id"])["order_ref"] == order_ref

    queue = api.get("/approvals", headers=f["hq"]).json()
    item = next(p for p in queue if p["case_id"] == opened["id"])
    assert item["customer_message"] == "One item was missing from my order."
    assert item["location_name"] == location_name
    assert item["created_at"]
    assert isinstance(item["citations"], list)
    assert all(isinstance(c["section_ref"], str) for c in item["citations"])


def _stages(api, case_id, headers):
    resp = api.get(f"/cases/{case_id}/timeline", headers=headers)
    assert resp.status_code == 200, resp.text
    return [step["stage"] for step in resp.json()]


def test_timeline_follows_the_refund_in_code_written_steps(api, app_engine, flow):
    f = flow
    opened = _open(api, f)
    assert _stages(api, opened["id"], f["customer"]) == [
        "received",
        "investigating",
        "awaiting_approval",
    ]
    api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["hq"],
        json={"decision": "approved", "note": "internal note"},
    )
    steps = api.get(f"/cases/{opened['id']}/timeline", headers=f["customer"]).json()
    assert [s["stage"] for s in steps] == [
        "received",
        "investigating",
        "awaiting_approval",
        "processing",
        "confirmed",
    ]
    times = [s["at"] for s in steps]
    assert times == sorted(times)
    with tenant_session(f["tid"], app_engine) as s:
        reason = s.scalar(
            select(ActionProposal.reason).where(
                ActionProposal.id == uuid.UUID(opened["proposal_id"])
            )
        )
    text = " ".join(s["title"] + " " + s["text"] for s in steps)
    assert reason not in text and "internal note" not in text  # templates only
    assert _stages(api, opened["id"], f["hq"]) == [s["stage"] for s in steps]


def test_timeline_and_status_agree_after_a_verification_mismatch(api, app_engine, flow):
    """S12.5: executed fine, then the verifier found the provider has no record. The customer
    must not see "Refund confirmed" next to a status that says it needs a check."""
    f = flow
    opened = _open(api, f)
    api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["hq"],
        json={"decision": "approved", "note": "ok"},
    )
    with tenant_session(f["tid"], app_engine) as s:
        # verifications are append-only for the app role: add a newer, mismatching one, as the
        # verifier does, instead of rewriting the earlier row.
        s.add(
            Verification(
                tenant_id=f["tid"],
                execution_id=s.scalar(
                    select(Execution.id).where(
                        Execution.proposal_id == uuid.UUID(opened["proposal_id"])
                    )
                ),
                status="mismatch",
                detail={"reason": "provider has no record of this refund"},
            )
        )
        s.flush()
        s.execute(update(Case).where(Case.id == uuid.UUID(opened["id"])).values(status="escalated"))
    steps = api.get(f"/cases/{opened['id']}/timeline", headers=f["customer"]).json()
    case = api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()
    assert steps[-1]["stage"] == "escalated"
    assert all(st["stage"] != "confirmed" for st in steps)
    assert "confirmed" not in " ".join(st["title"] + st["text"] for st in steps).lower()
    assert case["stage"] == steps[-1]["stage"] == "escalated"


def test_declined_case_timeline_ends_declined(api, flow):
    f = flow
    opened = _open(api, f)
    api.post(
        f"/approvals/{opened['proposal_id']}/decision",
        headers=f["hq"],
        json={"decision": "rejected"},
    )
    assert _stages(api, opened["id"], f["customer"])[-1] == "declined"


def test_timeline_has_the_same_visibility_as_the_case(api, seeded, flow):
    f = flow
    opened = _open(api, f)
    others = [u for u in f["cfg"].users if u.role == "customer" and u.email != f["customer_email"]]
    for other in others:
        headers = login(api, f["cfg"].slug, other.email)
        assert api.get(f"/cases/{opened['id']}", headers=headers).status_code == 404
        resp = api.get(f"/cases/{opened['id']}/timeline", headers=headers)
        assert resp.status_code == 404 and resp.json() == {"detail": "not found"}
    for cfg in (c for c in seeded.values() if c.slug != f["cfg"].slug):
        for user in cfg.users:
            resp = api.get(
                f"/cases/{opened['id']}/timeline", headers=login(api, cfg.slug, user.email)
            )
            assert resp.status_code == 404, user.email
    assert api.get(f"/cases/{uuid.uuid4()}/timeline", headers=f["customer"]).status_code == 404


def test_timeline_ends_voucher_issued_once_the_provider_confirms(api, app_engine, flow):
    """An auto-approved voucher gets its own final step, as a confirmed refund does."""
    from app.core.settings_resolver import tenant_pack

    f = flow
    reset_mocks()
    with tenant_session(f["tid"], app_engine) as s:
        category = next(c for c, rule in tenant_pack(s).remedies.items() if rule == "voucher")
    try:
        opened = _open(api, f, category=category)
        steps = api.get(f"/cases/{opened['id']}/timeline", headers=f["customer"]).json()
        assert [s["stage"] for s in steps][-2:] == ["processing", "confirmed"], steps
        assert steps[-1]["title"] == "Voucher issued"
        assert api.get(f"/cases/{opened['id']}", headers=f["customer"]).json()["stage"] == (
            "confirmed"
        )
    finally:
        reset_mocks()


def test_one_customer_opening_two_cases_at_once_does_not_deadlock(
    api, app_engine, maint_engine, flow
):
    """Concurrency smoke test for the customer lock (S5.2). It does not reliably reproduce the
    share-then-exclusive deadlock the review found (that needs the auto-approve path to take
    the customer row again); the fix is the lock mode and order in cases.lock_customer, whose
    reasoning is in DECISIONS.md. This guards that two reports of one customer still work."""
    from concurrent.futures import ThreadPoolExecutor

    f = flow
    with tenant_session(f["tid"], app_engine) as s:
        customer_id = s.scalar(
            select(Transaction.customer_id).where(Transaction.id == f["order_id"])
        )
        other = s.scalar(
            select(Transaction.id)
            .where(Transaction.customer_id == customer_id, Transaction.id != f["order_id"])
            .order_by(Transaction.placed_at.desc())
            .limit(1)
        )
    if other is None:
        pytest.skip("the demo customer has a single order")

    def report(order_id):
        return api.post(
            "/cases",
            headers=f["customer"],
            json={
                "transaction_id": str(order_id),
                "category": "missing_items",
                "message": "One item was missing from my order.",
            },
        ).status_code

    try:
        for _ in range(3):  # a few rounds: a deadlock is a race
            with ThreadPoolExecutor(2) as pool:
                assert list(pool.map(report, [f["order_id"], other])) == [201, 201]
    finally:
        with tenant_session(f["tid"], maint_engine) as s:
            cases = select(Case.id).where(Case.tenant_id == f["tid"], Case.transaction_id == other)
            s.execute(delete(Ticket).where(Ticket.tenant_id == f["tid"], Ticket.case_id.in_(cases)))
            s.execute(delete(Case).where(Case.tenant_id == f["tid"], Case.transaction_id == other))


def test_case_list_loads_orders_in_one_query(api, app_engine, flow):
    """S12.3: the list must not look up each case's order separately (a remote round trip each)."""
    from tests.integration.test_query_counts import _Count

    f = flow
    _open(api, f)
    with tenant_session(f["tid"], app_engine) as s:
        others = s.scalars(
            select(Transaction.id)
            .where(Transaction.customer_id == s.get(Transaction, f["order_id"]).customer_id)
            .where(Transaction.id != f["order_id"])
            .limit(4)
        ).all()
    for order_id in others:  # one case per order: open more on the customer's other orders
        api.post(
            "/cases",
            headers=f["customer"],
            json={"transaction_id": str(order_id), "category": "missing_items", "message": "x"},
        )
    with _Count(app_engine) as c:
        resp = api.get("/cases?limit=20", headers=f["hq"])
    assert resp.status_code == 200
    assert len(resp.json()) >= 2, "the list must not be empty, or the count proves nothing"
    order_loads = [q for q in c.statements if "FROM transactions" in q]
    assert all("transactions.id IN" in q for q in order_loads)
    assert len(order_loads) == 1, order_loads  # the single prefetch (IN), no per-row lookup
    assert len(c.statements) <= 2 + 8 * len(resp.json()), len(c.statements)


def test_case_detail_gives_staff_the_customer_and_customers_nothing(api, app_engine, flow):
    f = flow
    opened = _open(api, f)
    with tenant_session(f["tid"], app_engine) as s:
        owner = select(Case.customer_id).where(Case.id == opened["id"]).scalar_subquery()
        person = s.scalar(select(Customer).where(Customer.id == owner))
        want = {
            "ref": person.external_ref,
            "name": person.name,
            "phone": person.phone,
            "email": person.email,
        }
    url = f"/cases/{opened['id']}"
    assert api.get(url, headers=f["customer"]).json()["customer"] is None
    assert api.get(url, headers=f["hq"]).json()["customer"] == want
    for user in f["cfg"].users:
        if user.role in ("customer", "hq_owner"):
            continue
        resp = api.get(url, headers=login(api, f["cfg"].slug, user.email))
        if resp.status_code == 200:  # a location in the user's scope: same details
            assert resp.json()["customer"] == want
        else:  # another location: the case does not exist for them
            assert resp.status_code == 404


def test_staff_view_of_contact_details_is_audited_once_and_holds_none_of_them(
    api, app_engine, flow
):
    f = flow
    opened = _open(api, f)
    url = f"/cases/{opened['id']}"
    api.get(url, headers=f["customer"])
    # Concurrent polls share a real audit window even when the demo clock is advanced.
    api.app.dependency_overrides[get_clock] = lambda: datetime.now(UTC) + timedelta(days=2)
    with ThreadPoolExecutor(max_workers=3) as pool:
        polls = [pool.submit(api.get, url, headers=f["hq"]) for _ in range(3)]
        assert all(poll.result().status_code == 200 for poll in polls)
    assert api.get(url, headers=f["hq"]).status_code == 200
    with tenant_session(f["tid"], app_engine) as s:
        rows = list(
            s.scalars(
                select(AuditEvent).where(
                    AuditEvent.event == "case.customer_details_viewed",
                    AuditEvent.entity_id == uuid.UUID(opened["id"]),
                )
            )
        )
        hq_id = s.scalar(
            select(User.id).where(
                User.email == next(u.email for u in f["cfg"].users if u.role == "hq_owner")
            )
        )
        assert len(rows) == 1
        assert rows[0].actor_id == str(hq_id)
        assert rows[0].payload == {}


def test_status_only_read_returns_no_contact_and_audits_no_view(api, app_engine, flow):
    """The approval card reads the status with contact=false: no contact block, no audit."""
    f = flow
    opened = _open(api, f)
    resp = api.get(f"/cases/{opened['id']}?contact=false", headers=f["hq"])
    assert resp.status_code == 200
    assert resp.json()["customer"] is None and resp.json()["message"]
    with tenant_session(f["tid"], app_engine) as s:
        viewed = s.scalars(
            select(AuditEvent).where(
                AuditEvent.event == "case.customer_details_viewed",
                AuditEvent.entity_id == uuid.UUID(opened["id"]),
            )
        ).all()
    assert viewed == []


def test_repeating_a_report_starts_no_second_ai_run(api, flow, monkeypatch):
    """Pen test: each repeat of POST /cases used to queue another paid agent run."""
    f = flow
    runs = []
    agents = get_settings().model_copy(update={"engine_mode": "agents"})
    monkeypatch.setattr("app.api.routes_cases.get_settings", lambda: agents)
    monkeypatch.setattr(
        "app.api.routes_cases.run_agents", lambda *args, **kwargs: runs.append(args)
    )
    body = {"transaction_id": str(f["order_id"]), "message": "Something was wrong."}
    first = api.post("/cases", headers=f["customer"], json=body)
    assert first.status_code == 201, first.text
    for _ in range(3):
        assert api.post("/cases", headers=f["customer"], json=body).status_code == 201
    assert len(runs) == 1


def test_repeated_reports_cannot_grow_a_case_without_limit(api, app_engine, flow):
    f = flow
    opened = _open(api, f)
    for _ in range(MAX_CUSTOMER_MESSAGES + 3):
        _open(api, f, message="Again.")
    with tenant_session(f["tid"], app_engine) as s:
        ticket = s.scalar(select(Ticket.id).where(Ticket.case_id == uuid.UUID(opened["id"])))
        count = s.scalar(
            select(func.count()).select_from(TicketMessage).where(TicketMessage.ticket_id == ticket)
        )
    assert count == MAX_CUSTOMER_MESSAGES


def test_the_queue_says_which_action_and_risk_wait_for_a_decision(api, flow):
    f = flow
    opened = _open(api, f)
    rows = api.get("/cases/queue", headers=f["hq"]).json()
    row = next(r for r in rows if r["case_id"] == opened["id"])
    assert row["action"] == "refund"
    assert row["risk"] in ("low", "medium", "high")


def test_two_refunds_on_one_order_stay_within_the_percent_limit(api, app_engine, flow):
    """Pen test: the limit used to apply to each refund, so a repeat report could double it."""
    f = flow
    first = _open(api, f)
    item = next(
        p for p in api.get("/approvals", headers=f["hq"]).json() if p["case_id"] == first["id"]
    )
    decided = api.post(
        f"/approvals/{item['proposal_id']}/decision", headers=f["hq"], json={"decision": "approved"}
    )
    assert decided.status_code == 200
    assert api.get(f"/cases/{first['id']}", headers=f["customer"]).json()["stage"] == "confirmed"
    with tenant_session(f["tid"], app_engine) as s:
        _, facts = order_facts(s, f["order_id"])
    limit = percent_of(facts.order_total_paise, facts.settings["refund_max_percent"])
    assert facts.refunded_paise == f["missing_paise"]
    over = limit - facts.refunded_paise + 1
    action = get_action("refund")()
    result = action.validate(
        None,
        action.Input(transaction_id=f["order_id"], amount_paise=over, reason="again"),
        facts,
    )
    assert not result.ok and any("earlier refunds" in e for e in result.errors)
    top = action.amount_range(facts)
    assert top is None or top.max_paise == limit - facts.refunded_paise


def _report(f, **over) -> dict:
    return {
        "transaction_id": str(f["order_id"]),
        "category": "missing_items",
        "message": "One item was missing from my order.",
        "idempotency_key": str(uuid.uuid4()),
        **over,
    }


def _stored(app_engine, f) -> tuple[int, int]:
    """Cases on the order, and customer messages on them."""
    with tenant_session(f["tid"], app_engine) as s:
        cases = list(s.scalars(select(Case.id).where(Case.transaction_id == f["order_id"])))
        messages = s.scalar(
            select(func.count())
            .select_from(TicketMessage)
            .join(Ticket, Ticket.id == TicketMessage.ticket_id)
            .where(Ticket.case_id.in_(cases), TicketMessage.author == "customer")
        )
        return len(cases), messages


def test_the_same_report_again_is_the_same_case_and_one_message(api, app_engine, flow):
    f, body = flow, _report(flow)
    first = api.post("/cases", headers=f["customer"], json=body)
    again = api.post("/cases", headers=f["customer"], json=body)
    assert (first.status_code, again.status_code) == (201, 200), again.text
    assert again.json()["id"] == first.json()["id"]
    assert _stored(app_engine, f) == (1, 1)
    sent = api.get(f"/customer/sent/{body['idempotency_key']}", headers=f["customer"])
    assert sent.status_code == 200 and sent.json() == {"case_id": first.json()["id"]}


def test_a_late_retry_does_not_open_a_second_case_after_the_first_is_decided(api, app_engine, flow):
    f, body = flow, _report(flow)
    opened = api.post("/cases", headers=f["customer"], json=body).json()
    with tenant_session(f["tid"], app_engine) as s:
        s.get(Case, uuid.UUID(opened["id"])).status = "closed"
    again = api.post("/cases", headers=f["customer"], json=body)
    assert again.status_code == 200 and again.json()["id"] == opened["id"]
    assert _stored(app_engine, f) == (1, 1)


def test_reports_sent_at_the_same_moment_store_one_message(api, app_engine, flow):
    f, body = flow, _report(flow)
    with ThreadPoolExecutor(3) as pool:
        got = list(
            pool.map(lambda _: api.post("/cases", headers=f["customer"], json=body), range(3))
        )
    assert sorted(r.status_code for r in got) == [200, 200, 201]
    assert _stored(app_engine, f) == (1, 1)


def test_a_key_used_again_for_other_words_is_409(api, app_engine, flow):
    f, body = flow, _report(flow)
    assert api.post("/cases", headers=f["customer"], json=body).status_code == 201
    other = api.post("/cases", headers=f["customer"], json={**body, "message": "Also cold."})
    assert other.status_code == 409
    assert _stored(app_engine, f) == (1, 1)


def test_a_new_key_adds_to_the_open_case(api, app_engine, flow):
    f = flow
    ids = {
        api.post("/cases", headers=f["customer"], json=_report(f)).json()["id"] for _ in range(2)
    }
    assert len(ids) == 1
    assert _stored(app_engine, f) == (1, 2)


def test_only_the_sender_learns_that_a_report_arrived(api, seeded, flow):
    f, body = flow, _report(flow)
    assert api.post("/cases", headers=f["customer"], json=body).status_code == 201
    url = f"/customer/sent/{body['idempotency_key']}"
    others = [u for u in f["cfg"].users if u.role == "customer" and u.email != f["customer_email"]]
    for other in others:
        assert api.get(url, headers=login(api, f["cfg"].slug, other.email)).status_code == 404
    for cfg in (c for c in seeded.values() if c.slug != f["cfg"].slug):
        customer = next(u for u in cfg.users if u.role == "customer")
        assert api.get(url, headers=login(api, cfg.slug, customer.email)).status_code == 404
    assert api.get(url, headers=f["hq"]).status_code == 403
    unused = f"/customer/sent/{uuid.uuid4()}"
    assert api.get(unused, headers=f["customer"]).status_code == 404
    # A wildcard must not work as "any key".
    assert api.get("/customer/sent/%25%25%25%25%25%25%25%25", headers=f["customer"]
                   ).status_code == 422  # fmt: skip
