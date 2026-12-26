"""S24 simulated partner webhooks, without a database.

Signing, replay window, the strict schema, redaction, the demo scenario builders, the source
check and the Channels "simulated" rule are pure. The receiver flow runs with its database
steps replaced by fakes, so every rejection path is checked for the same uniform 401. Tenant
data comes from the `tenant` fixture; no tenant is named.
"""

import contextlib
import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import routes_admin, routes_partner_webhooks
from app.api.deps import get_clock, get_db_engine
from app.connectors.base import registered_connectors
from app.core import channels as ch
from app.core import partner_webhooks as pw
from app.core.settings_resolver import resolve
from app.core.tenant_config import load_tenant
from app.core.verticals import load_pack
from app.engine import partner_inbox
from app.engine.eligibility import aggregator_sources
from app.main import create_app
from scripts.seed_partner_endpoints import plan_endpoints

SERVER_SECRET = "unit-test-server-secret-unit-test-server-secret"
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
NOW_UNIX = int(NOW.timestamp())


def _settings(tenant: Path) -> dict:
    cfg = load_tenant(tenant)
    return resolve(load_pack(cfg.vertical_pack).settings, cfg.settings.org)


def _cards(tenant: Path):
    return load_pack(load_tenant(tenant).vertical_pack).channels


def _partner_sources(tenant: Path) -> list[str]:
    settings = _settings(tenant)
    cards = _cards(tenant)
    return [c.key for c in cards if partner_inbox.partner_card(cards, settings, c.key)]


def _catalogue(tenant: Path) -> list[pw.CatalogueLine]:
    cfg = load_tenant(tenant)
    brand = sorted(cfg.catalogue, key=lambda i: i.sku)[0].brand
    return [
        pw.CatalogueLine(i.sku, i.name, i.price_paise) for i in cfg.catalogue if i.brand == brand
    ]


def _placed(**over) -> dict:
    event = {
        "event_id": "evt_1",
        "type": "order.placed",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": {
            "ref": "SIM-X-1",
            "customer_ref": "C000000",
            "items": [{"sku": "S1", "name": "Item", "qty": 2, "unit_paise": 15000}],
            "total_paise": 30000,
            "promised_at": "2026-12-26T11:30:00+00:00",
        },
    }
    event.update(over)
    return event


# --- signing and replay window -----------------------------------------------------------------


def test_secret_is_derived_per_endpoint_and_stable():
    a, b = uuid.uuid4(), uuid.uuid4()
    assert pw.derive_secret(SERVER_SECRET, a) == pw.derive_secret(SERVER_SECRET, a)
    assert pw.derive_secret(SERVER_SECRET, a) != pw.derive_secret(SERVER_SECRET, b)
    assert pw.derive_secret(SERVER_SECRET, a) != pw.derive_secret(SERVER_SECRET + "x", a)
    assert len(pw.derive_secret(SERVER_SECRET, a)) == 64


def test_secret_exists_only_in_dev_and_test():
    assert pw.secret_available("dev") and pw.secret_available("test")
    assert not pw.secret_available("prod")


def test_signature_covers_timestamp_and_exact_body():
    secret = pw.derive_secret(SERVER_SECRET, uuid.uuid4())
    raw = pw.encode(_placed())
    sig = pw.sign(secret, NOW_UNIX, raw)
    assert sig.startswith("sha256=") and len(sig) == 7 + 64
    assert pw.signature_valid(secret, NOW_UNIX, raw, sig)
    assert not pw.signature_valid(secret, NOW_UNIX + 1, raw, sig)
    assert not pw.signature_valid(secret, NOW_UNIX, raw + b" ", sig)
    assert not pw.signature_valid("other", NOW_UNIX, raw, sig)


@pytest.mark.parametrize(
    ("offset", "fresh"), [(0, True), (300, True), (-300, True), (301, False), (-301, False)]
)
def test_timestamp_skew_window(offset, fresh):
    assert pw.timestamp_fresh(NOW_UNIX + offset, NOW_UNIX) is fresh


def test_headers_are_read_case_insensitively_and_malformed_ones_refused():
    ep = uuid.uuid4()
    good = pw.signed_headers(ep, "s", NOW_UNIX, b"{}")
    parsed = pw.read_headers({k.lower(): v for k, v in good.items()})
    assert parsed == pw.SignedHeaders(ep, NOW_UNIX, good["X-RD-Signature"])
    assert pw.read_headers({}) is None
    assert pw.read_headers(good | {"X-RD-Endpoint": "not-a-uuid"}) is None
    assert pw.read_headers(good | {"X-RD-Timestamp": "12.5"}) is None
    assert pw.read_headers(good | {"X-RD-Signature": "md5=abc"}) is None


# --- schema ------------------------------------------------------------------------------------


def test_each_event_type_parses():
    assert isinstance(pw.parse_event(pw.encode(_placed())), pw.OrderPlaced)
    base = {"event_id": "e", "occurred_at": "2026-12-26T11:00:00+00:00"}
    delivered = base | {
        "type": "order.delivered",
        "order": {"ref": "R1", "delivered_at": "2026-12-26T11:40:00+00:00"},
    }
    cancelled = base | {"type": "order.cancelled", "order": {"ref": "R1", "reason": "x"}}
    complaint = base | {
        "type": "complaint.raised",
        "order": {"ref": "R1", "category": "late_delivery", "text": "cold"},
    }
    assert isinstance(pw.parse_event(pw.encode(delivered)), pw.OrderDelivered)
    assert isinstance(pw.parse_event(pw.encode(cancelled)), pw.OrderCancelled)
    assert isinstance(pw.parse_event(pw.encode(complaint)), pw.ComplaintRaised)


def _invalid(event) -> bool:
    try:
        pw.parse_event(event if isinstance(event, bytes) else pw.encode(event))
    except pw.InvalidEvent:
        return True
    return False


def test_strict_schema_refuses_bad_events():
    e = _placed()
    assert _invalid(e | {"extra": 1})  # unknown top-level field
    assert _invalid(_placed(order={**e["order"], "customer_name": "x"}))  # unknown nested field
    float_item = [{"sku": "S1", "name": "Item", "qty": 2, "unit_paise": 150.0}]
    assert _invalid(_placed(order={**e["order"], "items": float_item}))  # money is integer
    assert _invalid(_placed(order={**e["order"], "total_paise": 30001}))  # total must add up
    assert _invalid(_placed(order={**e["order"], "total_paise": "30000"}))
    assert _invalid(_placed(type="order.refunded"))
    assert _invalid(_placed(occurred_at="2026-12-26T11:00:00"))  # naive time
    assert _invalid(_placed(order={**e["order"], "promised_at": "2026-12-26T10:00:00+00:00"}))
    assert _invalid(_placed(event_id=""))
    assert _invalid(_placed(event_id="x" * 81))
    complaint = {
        "event_id": "e",
        "type": "complaint.raised",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": {"ref": "R1", "category": "late", "text": "t" * 501},
    }
    assert _invalid(complaint)
    assert _invalid(b"not json")
    assert _invalid(b" " * (pw.MAX_BODY_BYTES + 1))


def test_summary_is_redacted_and_truncated():
    text = "Call me on +91 98765 43210 or mail someone@example.test. " + "x" * 300
    event = pw.parse_event(
        pw.encode(
            {
                "event_id": "e",
                "type": "complaint.raised",
                "occurred_at": "2026-12-26T11:00:00+00:00",
                "order": {"ref": "R1", "category": "late_delivery", "text": text},
            }
        )
    )
    summary = pw.event_summary(event)
    assert "98765" not in summary["text"] and "example.test" not in summary["text"]
    assert len(summary["text"]) <= pw.SUMMARY_TEXT_CHARS
    placed = pw.event_summary(pw.parse_event(pw.encode(_placed())))
    assert placed == {
        "item_count": 2,
        "total_paise": 30000,
        "promised_at": "2026-12-26T11:30:00+00:00",
    }
    assert "C000000" not in json.dumps(placed)  # no customer reference kept


# --- scenario builders (both tenants) ----------------------------------------------------------


def test_new_order_uses_tenant_catalogue_and_paise(tenant):
    catalogue = _catalogue(tenant)
    rng = random.Random(1)
    for source in _partner_sources(tenant):
        event = pw.build_scenario_event(
            "new_order", source_key=source, now=NOW, rng=rng, customer_ref="C000000",
            catalogue=catalogue,
        )  # fmt: skip
        parsed = pw.parse_event(pw.encode(event))
        skus = {c.sku: c.unit_paise for c in catalogue}
        assert all(skus[i.sku] == i.unit_paise for i in parsed.order.items)
        assert parsed.order.total_paise == sum(i.qty * i.unit_paise for i in parsed.order.items)
        assert isinstance(parsed.order.total_paise, int)
        assert parsed.order.promised_at - parsed.occurred_at == timedelta(
            minutes=pw.PROMISE_MINUTES
        )


def test_follow_ups_target_the_order_and_are_late_or_on_time(tenant):
    rng = random.Random(2)
    placed = NOW - timedelta(minutes=pw.PLACED_MINUTES_AGO)
    target = pw.TargetOrder("SIM-REF-1", placed, placed + timedelta(minutes=pw.PROMISE_MINUTES))
    for source in _partner_sources(tenant):
        late = pw.parse_event(
            pw.encode(pw.build_scenario_event(
                "late_delivery", source_key=source, now=NOW, rng=rng, target=target
            ))
        )  # fmt: skip
        assert late.order.ref == target.ref
        assert late.order.delivered_at - target.promised_at == timedelta(minutes=pw.LATE_BY_MINUTES)
        assert late.order.delivered_at <= NOW
        on_time = pw.parse_event(
            pw.encode(pw.build_scenario_event(
                "on_time_delivery", source_key=source, now=NOW, rng=rng, target=target
            ))
        )  # fmt: skip
        assert target.placed_at < on_time.order.delivered_at < target.promised_at
        for scenario, cls in (("cancel", pw.OrderCancelled), ("complaint", pw.ComplaintRaised)):
            event = pw.parse_event(
                pw.encode(pw.build_scenario_event(
                    scenario, source_key=source, now=NOW, rng=rng, target=target
                ))
            )  # fmt: skip
            assert isinstance(event, cls) and event.order.ref == target.ref


def test_follow_up_without_an_order_names_an_unknown_ref():
    event = pw.build_scenario_event(
        "late_delivery", source_key="made_up", now=NOW, rng=random.Random(3)
    )
    assert event["order"]["ref"].startswith("SIM-")
    with pytest.raises(ValueError):
        pw.build_scenario_event("new_order", source_key="made_up", now=NOW, rng=random.Random())
    with pytest.raises(ValueError):
        pw.build_scenario_event("replay_last", source_key="made_up", now=NOW, rng=random.Random())


def test_sent_summary_has_no_customer_reference():
    event = _placed()
    sent = pw.sent_summary(
        event, endpoint_id=uuid.uuid4(), source_key="s", scenario="new_order", signature="valid"
    )
    assert sent["order_ref"] == "SIM-X-1" and sent["type"] == "order.placed"
    assert "C000000" not in json.dumps(sent)


# --- source check and seed plan ----------------------------------------------------------------


def test_only_delivery_app_cards_that_are_aggregator_sources_take_webhooks(tenant):
    settings = _settings(tenant)
    cards = _cards(tenant)
    sources = _partner_sources(tenant)
    assert sources, "every pack has at least one delivery app"
    for card in cards:
        accepted = partner_inbox.partner_card(cards, settings, card.key) is not None
        expected = card.kind == "delivery_app" and card.key in aggregator_sources(settings)
        assert accepted is expected, card.key
    assert partner_inbox.partner_card(cards, settings, "made_up_source") is None


def test_seed_plan_is_additive_and_idempotent(tenant):
    settings = _settings(tenant)
    cards = _cards(tenant)
    plan = plan_endpoints(cards, settings, set())
    assert [p.source_key for p in plan] == _partner_sources(tenant)
    assert all("simulated" in p.label for p in plan)
    assert plan_endpoints(cards, settings, {p.source_key for p in plan}) == []


# --- Channels "simulated" rule -----------------------------------------------------------------


def _activity(**over) -> ch.EndpointActivity:
    base = {
        "source_key": "s",
        "location_id": uuid.uuid4(),
        "enabled": True,
        "last_applied_at": NOW - timedelta(hours=1),
    }
    return ch.EndpointActivity(**(base | over))


def test_simulated_needs_enabled_visible_endpoint_with_a_recent_applied_event():
    yes = lambda _loc: True  # noqa: E731
    assert ch.simulated_sources([_activity()], NOW, yes) == {"s"}
    assert ch.simulated_sources([_activity(enabled=False)], NOW, yes) == frozenset()
    assert ch.simulated_sources([_activity(last_applied_at=None)], NOW, yes) == frozenset()
    old = NOW - timedelta(hours=24, seconds=1)
    assert ch.simulated_sources([_activity(last_applied_at=old)], NOW, yes) == frozenset()
    assert ch.simulated_sources([_activity()], NOW, lambda _loc: False) == frozenset()


def test_simulated_status_only_for_delivery_cards_and_never_connected(tenant):
    cards = _cards(tenant)
    registry = registered_connectors()
    sources = frozenset(c.key for c in cards)
    ev = ch.Evidence(frozenset(), frozenset(), {}, False, simulated_sources=sources)
    for card in cards:
        state, last = ch.channel_status(card, registry, ev)
        assert ch.check_honest(state, False) == state
        assert state != "connected" and last is None
        assert (state == "simulated") is (card.kind == "delivery_app")
    with pytest.raises(ch.DishonestStatus):
        ch.check_honest("connected", False)


# --- receiver flow (database steps faked) ------------------------------------------------------


class _Fakes:
    def __init__(self, monkeypatch, *, source: str = "made_up", app_env: str = "test"):
        self.endpoint = partner_inbox.Endpoint(uuid.uuid4(), uuid.uuid4(), source, uuid.uuid4())
        self.known = True
        self.rejections: list[str] = []
        self.logged: list[tuple] = []
        self.recorded: list = []
        self.card = object()
        monkeypatch.setattr(
            partner_inbox,
            "get_settings",
            lambda: SimpleNamespace(app_env=app_env, jwt_secret=SERVER_SECRET),
        )
        monkeypatch.setattr(
            partner_inbox,
            "lookup_endpoint",
            lambda engine, eid: self.endpoint if self.known and eid == self.endpoint.id else None,
        )
        monkeypatch.setattr(
            partner_inbox,
            "_log_rejection",
            lambda engine, ep, reason: self.rejections.append(reason),
        )
        monkeypatch.setattr(
            partner_inbox, "tenant_session", lambda tid, engine: contextlib.nullcontext(None)
        )
        monkeypatch.setattr(partner_inbox, "_catalogue", lambda s, ep: (None, self.card))
        monkeypatch.setattr(
            partner_inbox, "_log", lambda s, ep, status, **kw: self.logged.append((status, kw))
        )

        def record(engine, ep, pack, event):
            self.recorded.append(event)
            return partner_inbox.Outcome(200, {"status": "applied"})

        monkeypatch.setattr(partner_inbox, "_record", record)

    @property
    def secret(self) -> str:
        return pw.derive_secret(SERVER_SECRET, self.endpoint.id)

    def send(self, raw: bytes, *, path: str | None = None, ts: int = NOW_UNIX, secret=None):
        headers = pw.signed_headers(self.endpoint.id, secret or self.secret, ts, raw)
        return partner_inbox.receive(None, path or self.endpoint.source_key, raw, headers, now=NOW)


def test_valid_signed_event_reaches_the_recorder(monkeypatch):
    f = _Fakes(monkeypatch)
    out = f.send(pw.encode(_placed()))
    assert (out.http_status, out.body) == (200, {"status": "applied"})
    assert f.recorded[0].event_id == "evt_1" and f.rejections == []


def test_every_auth_failure_is_the_same_401(monkeypatch):
    f = _Fakes(monkeypatch)
    raw = pw.encode(_placed())
    outcomes = {
        "missing headers": partner_inbox.receive(None, "made_up", raw, {}, now=NOW),
        "bad signature": f.send(raw, secret="wrong"),
        "stale": f.send(raw, ts=NOW_UNIX - 301),
        "future": f.send(raw, ts=NOW_UNIX + 301),
        "source mismatch": f.send(raw, path="other_source"),
    }
    f.known = False
    outcomes["unknown endpoint"] = f.send(raw)
    for name, out in outcomes.items():
        assert (out.http_status, out.body) == (401, {"status": "rejected"}), name
    assert f.rejections == [
        "bad_signature",
        "stale_timestamp",
        "stale_timestamp",
        "source_mismatch",
    ]
    assert f.recorded == []  # nothing was applied


def test_not_dev_or_test_is_404(monkeypatch):
    f = _Fakes(monkeypatch, app_env="prod")
    assert f.send(pw.encode(_placed())).http_status == 404


def test_size_limit_source_check_and_schema(monkeypatch):
    f = _Fakes(monkeypatch)
    assert f.send(b"x" * (pw.MAX_BODY_BYTES + 1)).http_status == 413
    assert partner_inbox.receive(None, "Not A Slug", b"{}", {}, now=NOW).http_status == 404
    out = f.send(pw.encode(_placed() | {"extra": True}))
    assert (out.http_status, out.body) == (422, {"status": "invalid", "reason": "schema"})
    assert f.logged[-1][0] == "invalid"
    f.card = None  # not a webhook-capable delivery app for this tenant
    assert f.send(pw.encode(_placed())).http_status == 404
    assert f.recorded == []


# --- HTTP routes -------------------------------------------------------------------------------


def _client(monkeypatch, fakes: _Fakes) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db_engine] = lambda: None
    app.dependency_overrides[get_clock] = lambda: NOW
    ctx = SimpleNamespace(tenant_id=fakes.endpoint.tenant_id, role="hq_owner")
    app.dependency_overrides[routes_admin._hq_ctx_no_session] = lambda: ctx
    return TestClient(app)


def test_route_returns_the_uniform_401_body(monkeypatch):
    f = _Fakes(monkeypatch)
    client = _client(monkeypatch, f)
    resp = client.post("/webhooks/partners/made_up", content=b"{}")
    assert resp.status_code == 401 and resp.json() == {"status": "rejected"}
    raw = pw.encode(_placed())
    headers = pw.signed_headers(f.endpoint.id, f.secret, int(datetime.now(UTC).timestamp()), raw)
    monkeypatch.setattr(partner_inbox, "receive", partner_inbox.receive)
    ok = client.post("/webhooks/partners/made_up", content=raw, headers=headers)
    # the route uses real time, the fake recorder answers applied
    assert ok.status_code == 200 and ok.json() == {"status": "applied"}


def test_admin_routes_need_a_login(monkeypatch):
    app = create_app()
    app.dependency_overrides[get_db_engine] = lambda: None
    client = TestClient(app)
    assert client.get("/admin/partner-endpoints").status_code == 401
    assert client.get("/admin/partner-events").status_code == 401
    body = {"source_key": "made_up", "scenario": "new_order"}
    assert client.post("/admin/partner-sim/send", json=body).status_code == 401


def _patch_sim(monkeypatch, f: _Fakes, inputs: dict):
    ep_row = SimpleNamespace(id=f.endpoint.id, source_key=f.endpoint.source_key)
    session = SimpleNamespace(scalar=lambda q: ep_row)
    monkeypatch.setattr(
        routes_partner_webhooks,
        "tenant_session",
        lambda tid, engine: contextlib.nullcontext(session),
    )
    monkeypatch.setattr(routes_partner_webhooks, "_sim_inputs", lambda s, ep, sc, now: inputs)
    monkeypatch.setattr(routes_partner_webhooks, "get_settings", partner_inbox.get_settings)
    routes_partner_webhooks._last_sent.clear()


def test_simulator_goes_through_the_same_receiver_and_always_answers_200(monkeypatch):
    f = _Fakes(monkeypatch)
    _patch_sim(
        monkeypatch,
        f,
        {"customer_ref": "C000000", "catalogue": [pw.CatalogueLine("S1", "Item", 12000)]},
    )
    client = _client(monkeypatch, f)

    def send(scenario):
        resp = client.post(
            "/admin/partner-sim/send", json={"source_key": "made_up", "scenario": scenario}
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    missing = client.post(
        "/admin/partner-sim/send", json={"source_key": "made_up", "scenario": "replay_last"}
    )
    assert missing.status_code == 409  # nothing sent yet in this process

    first = send("new_order")
    assert first["http_status"] == 200 and first["result"] == {"status": "applied", "reason": None}
    assert first["sent"]["type"] == "order.placed" and first["sent"]["signature"] == "valid"
    assert "C000000" not in json.dumps(first)

    replay = send("replay_last")
    assert replay["sent"]["event_id"] == first["sent"]["event_id"]
    assert f.recorded[-1].event_id == f.recorded[0].event_id  # same body reached the receiver

    bad = send("bad_signature")
    assert bad["http_status"] == 401 and bad["result"]["status"] == "rejected"
    assert bad["sent"]["signature"] == "invalid"
    assert f.rejections == ["bad_signature"]
    assert len(f.recorded) == 2  # the rejected one never reached the recorder


def test_simulator_refuses_unknown_fields():
    app = create_app()
    app.dependency_overrides[get_db_engine] = lambda: None
    client = TestClient(app)
    app.dependency_overrides[routes_admin._hq_ctx_no_session] = lambda: SimpleNamespace(
        tenant_id=uuid.uuid4(), role="hq_owner"
    )
    body = {"source_key": "made_up", "scenario": "new_order", "secret": "x"}
    assert client.post("/admin/partner-sim/send", json=body).status_code == 422
    body = {"source_key": "made_up", "scenario": "refund_everything"}
    assert client.post("/admin/partner-sim/send", json=body).status_code == 422
