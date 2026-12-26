"""S24 simulated partner webhooks against the database. WRITTEN BUT NOT RUN when it was built
(the shared test database was busy; migration 0042 must be applied first). Runs for every
tenant folder and never names one: the source comes from the tenant's own channel catalogue.
"""

import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select

from app.actions.base import enabled_actions
from app.actions.refund import RefundInput
from app.config import get_settings
from app.core import partner_webhooks as pw
from app.core.db import tenant_session
from app.core.models import (
    ActionProposal,
    AuditEvent,
    Case,
    CatalogueItem,
    Customer,
    Fulfilment,
    Location,
    LocationBrand,
    PartnerEndpoint,
    PartnerEvent,
    Ticket,
    Transaction,
    User,
)
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.tenancy import tenant_id_for
from app.engine import partner_inbox
from app.engine.eligibility import order_facts
from app.engine.partner_inbox import SIM_MARKER, partner_card
from tests.helpers import login


def _hq(api, cfg):
    return login(api, cfg.slug, next(u for u in cfg.users if u.role == "hq_owner").email)


@pytest.fixture
def endpoint(maint_engine, seeded_history, tenant):
    """One simulated endpoint for the tenant's first webhook-capable source, removed after."""
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, maint_engine) as s:
        location = s.scalar(select(Location).order_by(Location.slug).limit(1))
        pack = tenant_pack(s)
        settings = effective_settings(s, location_id=location.id, pack=pack)
        source = next(c.key for c in pack.channels if partner_card(pack.channels, settings, c.key))
        s.execute(delete(PartnerEvent))
        s.execute(delete(PartnerEndpoint))
        ep = PartnerEndpoint(
            id=uuid.uuid4(), tenant_id=tid, source_key=source, location_id=location.id,
            label="Test endpoint (simulated)",
        )  # fmt: skip
        s.add(ep)
        out = {"id": ep.id, "tid": tid, "source": source, "location_id": location.id, "cfg": cfg}
    yield out
    _cleanup(maint_engine, tid)


def _cleanup(maint_engine, tid) -> None:
    sim = select(Transaction.id).where(
        Transaction.tenant_id == tid, Transaction.attributes["synthetic"].astext == SIM_MARKER
    )
    with tenant_session(tid, maint_engine) as s:
        s.execute(delete(PartnerEvent))
        s.execute(delete(PartnerEndpoint))
        cases = select(Case.id).where(Case.transaction_id.in_(sim))
        s.execute(delete(Ticket).where(Ticket.case_id.in_(cases)))
        s.execute(delete(Ticket).where(Ticket.transaction_id.in_(sim)))
        s.execute(delete(Case).where(Case.transaction_id.in_(sim)))
        s.execute(delete(Transaction).where(Transaction.id.in_(sim)))
        s.execute(delete(Transaction).where(Transaction.external_ref.like("SEEDED-SIM-%")))


def _order_event(app_engine, ep, ref: str, event_id: str) -> dict:
    with tenant_session(ep["tid"], app_engine) as s:
        customer_ref = s.scalar(
            select(Customer.external_ref)
            .where(Customer.user_id.is_not(None))
            .order_by(Customer.external_ref)
        )
        brand = s.scalar(
            select(LocationBrand.brand_id)
            .where(LocationBrand.location_id == ep["location_id"])
            .order_by(LocationBrand.brand_id)
        )
        item = s.scalar(
            select(CatalogueItem).where(CatalogueItem.brand_id == brand).order_by(CatalogueItem.sku)
        )
        sku, name, price = item.sku, item.name, item.price_paise
    return {
        "event_id": event_id,
        "type": "order.placed",
        "occurred_at": "2026-12-26T10:00:00+00:00",
        "order": {
            "ref": ref,
            "customer_ref": customer_ref,
            "items": [{"sku": sku, "name": name, "qty": 2, "unit_paise": price}],
            "total_paise": 2 * price,
            "promised_at": "2026-12-26T10:30:00+00:00",
        },
    }


def _post(api, ep, event: dict, *, secret: str | None = None, ts: int | None = None):
    raw = pw.encode(event)
    secret = secret or pw.derive_secret(get_settings().jwt_secret, ep["id"])
    headers = pw.signed_headers(ep["id"], secret, ts or int(time.time()), raw)
    return api.post(f"/webhooks/partners/{ep['source']}", content=raw, headers=headers)


def _counts(app_engine, ep) -> dict:
    with tenant_session(ep["tid"], app_engine) as s:
        return {
            m.__tablename__: s.scalar(select(func.count()).select_from(m))
            for m in (Transaction, Fulfilment, Case, ActionProposal)
        }


def test_applied_order_appears_in_the_tenant_orders(api, app_engine, endpoint):
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    resp = _post(api, endpoint, _order_event(app_engine, endpoint, ref, "evt_a1"))
    assert resp.status_code == 200 and resp.json() == {"status": "applied"}
    with tenant_session(endpoint["tid"], app_engine) as s:
        order = s.scalar(select(Transaction).where(Transaction.external_ref == ref))
        assert order.source == endpoint["source"] and order.status == "placed"
        assert order.location_id == endpoint["location_id"]
        assert isinstance(order.total_paise, int)
        order_id = order.id
        assert s.scalar(
            select(func.count()).select_from(AuditEvent)
            .where(AuditEvent.event == "partner_event.applied")
        ) >= 1  # fmt: skip
    detail = api.get(f"/orders/{order_id}", headers=_hq(api, endpoint["cfg"]))
    assert detail.status_code == 200 and detail.json()["external_ref"] == ref
    assert detail.json()["source"] == endpoint["source"]


def test_a_duplicate_event_changes_nothing(api, app_engine, endpoint):
    event = _order_event(app_engine, endpoint, f"SIM-T-{uuid.uuid4().hex[:8]}", "evt_dup")
    assert _post(api, endpoint, event).json() == {"status": "applied"}
    before = _counts(app_engine, endpoint)
    again = _post(api, endpoint, event)
    assert again.status_code == 200 and again.json() == {"status": "duplicate"}
    assert _counts(app_engine, endpoint) == before
    with tenant_session(endpoint["tid"], app_engine) as s:
        statuses = sorted(
            s.scalars(select(PartnerEvent.status).where(PartnerEvent.event_id == "evt_dup"))
        )
    assert statuses == ["applied", "duplicate"]


def test_bad_signature_and_stale_timestamp_get_the_uniform_401(api, app_engine, endpoint):
    event = _order_event(app_engine, endpoint, "SIM-T-BAD", "evt_bad")
    before = _counts(app_engine, endpoint)
    bad = _post(api, endpoint, event, secret="0" * 64)
    stale = _post(api, endpoint, event, ts=int(time.time()) - 301)
    for resp in (bad, stale):
        assert resp.status_code == 401 and resp.json() == {"status": "rejected"}
    assert _counts(app_engine, endpoint) == before
    with tenant_session(endpoint["tid"], app_engine) as s:
        rows = s.execute(select(PartnerEvent.reason, PartnerEvent.event_id)).all()
    assert sorted(r.reason for r in rows) == ["bad_signature", "stale_timestamp"]
    assert all(r.event_id is None for r in rows)
    # the rejected event id does not block a later valid copy
    assert _post(api, endpoint, event).json() == {"status": "applied"}


def test_delivery_cancel_and_ignored_follow_ups(api, app_engine, endpoint):
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    _post(api, endpoint, _order_event(app_engine, endpoint, ref, "evt_f1"))
    late = {
        "event_id": "evt_f2", "type": "order.delivered", "occurred_at": "2026-12-26T11:20:00+00:00",
        "order": {"ref": ref, "delivered_at": "2026-12-26T11:20:00+00:00"},
    }  # fmt: skip
    assert _post(api, endpoint, late).json() == {"status": "applied"}
    cancel = {
        "event_id": "evt_f3", "type": "order.cancelled", "occurred_at": "2026-12-26T11:30:00+00:00",
        "order": {"ref": ref, "reason": "too late"},
    }  # fmt: skip
    assert _post(api, endpoint, cancel).json() == {
        "status": "ignored", "reason": "already_delivered"
    }  # fmt: skip
    unknown = {**late, "event_id": "evt_f4", "order": {**late["order"], "ref": "SIM-NOPE"}}
    assert _post(api, endpoint, unknown).json() == {"status": "ignored", "reason": "unknown_order"}
    with tenant_session(endpoint["tid"], app_engine) as s:
        order = s.scalar(select(Transaction).where(Transaction.external_ref == ref))
        f = s.scalar(select(Fulfilment).where(Fulfilment.transaction_id == order.id))
        assert order.status == "completed" and f.status == "completed"
        assert (f.completed_at - f.promised_at).total_seconds() == 50 * 60  # late by 50 min


def test_unknown_customer_is_ignored(api, app_engine, endpoint):
    event = _order_event(app_engine, endpoint, "SIM-T-NOCUST", "evt_nc")
    event["order"]["customer_ref"] = "NO-SUCH-CUSTOMER"
    assert _post(api, endpoint, event).json() == {
        "status": "ignored", "reason": "unknown_customer"
    }  # fmt: skip


def test_complaint_records_only_and_the_order_is_refused_a_refund(api, app_engine, endpoint):
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    _post(api, endpoint, _order_event(app_engine, endpoint, ref, "evt_c1"))
    before = _counts(app_engine, endpoint)
    complaint = {
        "event_id": "evt_c2", "type": "complaint.raised",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": {"ref": ref, "category": "late_delivery", "text": "Call 9876543210, cold food"},
    }  # fmt: skip
    assert _post(api, endpoint, complaint).json() == {"status": "applied"}
    assert _counts(app_engine, endpoint) == before  # no case, no proposal
    with tenant_session(endpoint["tid"], app_engine) as s:
        summary = s.scalar(select(PartnerEvent.summary).where(PartnerEvent.event_id == "evt_c2"))
        assert "9876543210" not in str(summary)
        order = s.scalar(select(Transaction).where(Transaction.external_ref == ref))
        _, facts = order_facts(s, order.id)
        assert facts.settings["refund_channel"] == "aggregator_only"
        action = enabled_actions(tenant_pack(s).actions)["refund"]()
        inp = RefundInput(transaction_id=order.id, amount_paise=100, reason="partner order")
        assert not action.validate(None, inp, facts).ok


def test_simulator_story_and_channels_status(api, app_engine, endpoint):
    headers = _hq(api, endpoint["cfg"])
    eps = api.get("/admin/partner-endpoints", headers=headers).json()
    assert [e["endpoint_id"] for e in eps] == [str(endpoint["id"])]
    assert eps[0]["secret"] == pw.derive_secret(get_settings().jwt_secret, endpoint["id"])

    def send(scenario):
        resp = api.post(
            "/admin/partner-sim/send",
            json={"source_key": endpoint["source"], "scenario": scenario},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    placed = send("new_order")
    assert placed["result"]["status"] == "applied", placed
    assert send("late_delivery")["result"]["status"] == "applied"
    assert send("complaint")["result"]["status"] == "applied"
    replay = send("replay_last")
    assert replay["result"]["status"] == "duplicate"
    bad = send("bad_signature")
    assert bad["http_status"] == 401 and bad["result"]["status"] == "rejected"

    events = api.get("/admin/partner-events?limit=20", headers=headers).json()
    assert [e["status"] for e in events][:2] == ["rejected", "duplicate"]
    order_ref = placed["sent"]["order_ref"]
    linked = [e for e in events if e["order_ref"] == order_ref]
    assert linked and all(e["order_id"] for e in linked)
    cards = {c["key"]: c for c in api.get("/channels", headers=headers).json()["channels"]}
    assert cards[endpoint["source"]]["status"] == "simulated"
    assert "connected" not in {c["status"] for c in cards.values()}


def test_other_roles_cannot_use_the_simulator(api, endpoint):
    cfg = endpoint["cfg"]
    for user in cfg.users:
        if user.role == "hq_owner":
            continue
        h = login(api, cfg.slug, user.email)
        assert api.get("/admin/partner-endpoints", headers=h).status_code == 403
        body = {"source_key": endpoint["source"], "scenario": "new_order"}
        assert api.post("/admin/partner-sim/send", json=body, headers=h).status_code == 403


# --- safety-review follow-ups (written, not run) -----------------------------------------------


def _signed(ep, event: dict) -> tuple[bytes, dict]:
    raw = pw.encode(event)
    secret = pw.derive_secret(get_settings().jwt_secret, ep["id"])
    return raw, pw.signed_headers(ep["id"], secret, int(time.time()), raw)


def _concurrently(app_engine, ep, bodies: list[dict]) -> list[dict]:
    """Send each event at once from its own thread through the real receiver."""
    out: list = [None] * len(bodies)
    start = threading.Barrier(len(bodies))

    def run(i: int) -> None:
        raw, headers = _signed(ep, bodies[i])
        start.wait()
        out[i] = partner_inbox.receive(app_engine, ep["source"], raw, headers).body

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(bodies))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return out


def test_concurrent_copies_of_one_event_apply_once(app_engine, endpoint):
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    event = _order_event(app_engine, endpoint, ref, "evt_race")
    results = _concurrently(app_engine, endpoint, [event] * 5)
    assert sorted(r["status"] for r in results) == ["applied"] + ["duplicate"] * 4
    with tenant_session(endpoint["tid"], app_engine) as s:
        assert s.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.external_ref == ref)
        ) == 1  # fmt: skip
        logged = s.scalar(
            select(func.count()).select_from(PartnerEvent)
            .where(PartnerEvent.event_id == "evt_race", PartnerEvent.status == "duplicate")
        )  # fmt: skip
    assert logged <= partner_inbox.DUPLICATE_LOG_MAX


def test_concurrent_delivered_and_cancelled_apply_only_one(api, app_engine, endpoint):
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    assert _post(api, endpoint, _order_event(app_engine, endpoint, ref, "evt_r0")).json() == {
        "status": "applied"
    }
    at = "2026-12-26T10:40:00+00:00"
    delivered = {
        "event_id": "evt_r1", "type": "order.delivered", "occurred_at": at,
        "order": {"ref": ref, "delivered_at": at},
    }  # fmt: skip
    cancelled = {
        "event_id": "evt_r2", "type": "order.cancelled", "occurred_at": at,
        "order": {"ref": ref, "reason": "customer cancelled"},
    }  # fmt: skip
    results = _concurrently(app_engine, endpoint, [delivered, cancelled])
    assert sorted(r["status"] for r in results) == ["applied", "ignored"]
    with tenant_session(endpoint["tid"], app_engine) as s:
        order = s.scalar(select(Transaction).where(Transaction.external_ref == ref))
        f = s.scalar(select(Fulfilment).where(Fulfilment.transaction_id == order.id))
        assert (order.status, f.status) in {("completed", "completed"), ("cancelled", "cancelled")}


def test_follow_ups_never_touch_orders_the_endpoint_did_not_create(api, app_engine, endpoint):
    """A seeded-looking order with the same source and ref, at the same location, is not this
    endpoint's: a follow-up naming it is ignored and the order is unchanged."""
    ref = f"SEEDED-SIM-{uuid.uuid4().hex[:6]}"
    with tenant_session(endpoint["tid"], app_engine) as s:
        model = s.scalar(
            select(Transaction).where(Transaction.location_id == endpoint["location_id"]).limit(1)
        )
        seeded_id = uuid.uuid4()
        s.add(
            Transaction(
                id=seeded_id, tenant_id=endpoint["tid"], customer_id=model.customer_id,
                brand_id=model.brand_id, location_id=endpoint["location_id"],
                source=endpoint["source"], external_ref=ref,
                placed_at=datetime.now(UTC) - timedelta(hours=1), total_paise=100,
                status="placed", attributes={},
            )
        )  # fmt: skip
    for event in (
        {"type": "order.delivered", "order": {"ref": ref, "delivered_at": "2026-12-26T11:00:00Z"}},
        {"type": "order.cancelled", "order": {"ref": ref, "reason": "x"}},
    ):
        body = {"event_id": f"evt_{uuid.uuid4().hex[:8]}", "occurred_at": "2026-12-26T11:00:00Z"}
        resp = _post(api, endpoint, body | event)
        assert resp.json() == {"status": "ignored", "reason": "unknown_order"}
    with tenant_session(endpoint["tid"], app_engine) as s:
        assert s.get(Transaction, seeded_id).status == "placed"


def test_another_location_endpoint_cannot_touch_this_endpoints_orders(
    api, app_engine, maint_engine, endpoint
):
    with tenant_session(endpoint["tid"], maint_engine) as s:
        other_loc = s.scalar(
            select(Location.id).where(Location.id != endpoint["location_id"]).limit(1)
        )
        if other_loc is None:
            pytest.skip("the tenant has one location")
        other = PartnerEndpoint(
            id=uuid.uuid4(), tenant_id=endpoint["tid"], source_key=endpoint["source"],
            location_id=other_loc, label="Second test endpoint (simulated)",
        )  # fmt: skip
        s.add(other)
        other_ep = {**endpoint, "id": other.id, "location_id": other_loc}
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    _post(api, endpoint, _order_event(app_engine, endpoint, ref, "evt_l1"))
    cancel = {
        "event_id": "evt_l2", "type": "order.cancelled",
        "occurred_at": "2026-12-26T11:00:00+00:00", "order": {"ref": ref, "reason": "x"},
    }  # fmt: skip
    assert _post(api, other_ep, cancel).json() == {"status": "ignored", "reason": "unknown_order"}
    with tenant_session(endpoint["tid"], app_engine) as s:
        assert s.scalar(select(Transaction).where(Transaction.external_ref == ref)).status == (
            "placed"
        )


def test_every_webhook_source_in_the_catalogue_takes_orders(
    api, app_engine, maint_engine, endpoint
):
    """Every delivery-app card that is also an aggregator source (ondc included where the
    pack lists it) gets an endpoint and applies an order with its own source."""
    tid = endpoint["tid"]
    with tenant_session(tid, maint_engine) as s:
        pack = tenant_pack(s)
        settings = effective_settings(s, location_id=endpoint["location_id"], pack=pack)
        sources = [c.key for c in pack.channels if partner_card(pack.channels, settings, c.key)]
        eps = {endpoint["source"]: endpoint}
        for src in sources:
            if src in eps:
                continue
            row = PartnerEndpoint(
                id=uuid.uuid4(), tenant_id=tid, source_key=src,
                location_id=endpoint["location_id"], label=f"{src} test endpoint (simulated)",
            )  # fmt: skip
            s.add(row)
            eps[src] = {**endpoint, "id": row.id, "source": src}
    assert len(sources) >= 3  # every pack lists three delivery apps
    for src, ep in eps.items():
        ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
        resp = _post(api, ep, _order_event(app_engine, ep, ref, f"evt_{src}"))
        assert resp.json() == {"status": "applied"}, src
        with tenant_session(tid, app_engine) as s:
            assert (
                s.scalar(select(Transaction.source).where(Transaction.external_ref == ref)) == src
            )


def test_a_customer_case_on_a_webhook_order_is_refused_a_refund(api, app_engine, endpoint):
    """Through the real case path: the customer reports a problem on the webhook order; no
    refund is offered or proposed, because the partner app collected the money."""
    ref = f"SIM-T-{uuid.uuid4().hex[:8]}"
    event = _order_event(app_engine, endpoint, ref, "evt_case")
    assert _post(api, endpoint, event).json() == {"status": "applied"}
    cfg = endpoint["cfg"]
    with tenant_session(endpoint["tid"], app_engine) as s:
        order_id = s.scalar(select(Transaction.id).where(Transaction.external_ref == ref))
        email = s.scalar(
            select(User.email)
            .join(Customer, Customer.user_id == User.id)
            .where(Customer.external_ref == event["order"]["customer_ref"])
        )
        pack = tenant_pack(s)
    customer = login(api, cfg.slug, email)
    refundable = [cat for cat, rule in pack.remedies.items() if "refund" in str(rule)]
    assert refundable, "the pack offers a refund for some category on own orders"
    for category in refundable:
        options = api.get(
            f"/orders/{order_id}/remedy-options", params={"category": category}, headers=customer
        )
        if options.status_code == 200:
            assert "refund" not in [o["kind"] for o in options.json()["options"]], category
    resp = api.post(
        "/cases",
        headers=customer,
        json={"transaction_id": str(order_id), "category": refundable[0], "message": "Not right."},
    )
    assert resp.status_code == 201, resp.text
    with tenant_session(endpoint["tid"], app_engine) as s:
        actions = set(
            s.scalars(
                select(ActionProposal.action)
                .join(Case, Case.id == ActionProposal.case_id)
                .where(Case.transaction_id == order_id)
            )
        )
        _, facts = order_facts(s, order_id)
    assert "refund" not in actions
    assert facts.settings["refund_channel"] == "aggregator_only"
