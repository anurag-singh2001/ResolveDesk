"""The terminal partner simulator (scripts/simulate_partner.py): signing, scenario payloads and
the scripted story, with an in-memory fake receiver. No database, no network.

Tenant-neutral: sources, catalogue lines and customers are made up; the tenant fixture only
checks that every tenant folder yields a usable catalogue.
"""

import hashlib
import hmac
import json
import random
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.core.tenant_config import load_tenant
from scripts import simulate_partner as sp

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
SECRET = "a" * 64
CATALOGUE = [
    sp.CatalogueLine("X-1", "Thing one", 12000),
    sp.CatalogueLine("X-2", "Thing two", 34900),
]
EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


def test_signature_is_hmac_sha256_over_timestamp_dot_body():
    raw = b'{"a":1}'
    want = hmac.new(SECRET.encode(), b"1766750400." + raw, hashlib.sha256).hexdigest()
    assert sp.sign(SECRET, 1766750400, raw) == "sha256=" + want


def test_signature_changes_with_body_timestamp_or_secret():
    base = sp.sign(SECRET, 100, b"{}")
    assert sp.sign(SECRET, 101, b"{}") != base
    assert sp.sign(SECRET, 100, b"{ }") != base
    assert sp.sign("b" * 64, 100, b"{}") != base


def test_signed_headers_carry_endpoint_timestamp_and_signature():
    h = sp.signed_headers("ep-1", SECRET, 100, b"{}")
    assert h["X-RD-Endpoint"] == "ep-1"
    assert h["X-RD-Timestamp"] == "100"
    assert re.fullmatch(r"sha256=[0-9a-f]{64}", h["X-RD-Signature"])
    assert h["Content-Type"] == "application/json"


def test_encode_is_compact_and_stable():
    assert sp.encode({"b": 1, "a": [1, 2]}) == b'{"a":[1,2],"b":1}'


def test_new_order_matches_the_contract_shape():
    event, order = sp.build_new_order(
        source_key="alpha_app",
        customer_ref="C1",
        catalogue=CATALOGUE,
        now=NOW,
        rng=random.Random(1),
    )
    assert set(event) == {"event_id", "type", "occurred_at", "order"}
    assert event["type"] == "order.placed"
    assert EVENT_ID.match(event["event_id"])
    o = event["order"]
    assert set(o) == {"ref", "customer_ref", "items", "total_paise", "promised_at"}
    assert REF.match(o["ref"]) and o["ref"] == order.ref
    assert 1 <= len(o["items"]) <= 3
    for item in o["items"]:
        assert set(item) == {"sku", "name", "qty", "unit_paise"}
        assert isinstance(item["qty"], int) and isinstance(item["unit_paise"], int)
    assert o["total_paise"] == sum(i["qty"] * i["unit_paise"] for i in o["items"])
    assert isinstance(o["total_paise"], int)
    placed = datetime.fromisoformat(event["occurred_at"])
    promised = datetime.fromisoformat(o["promised_at"])
    assert placed < promised < NOW  # the whole story sits in the past
    assert placed.tzinfo is not None and promised.tzinfo is not None


def test_new_order_needs_catalogue():
    with pytest.raises(ValueError):
        sp.build_new_order(
            source_key="alpha_app", customer_ref="C1", catalogue=[], now=NOW, rng=random.Random(1)
        )


def test_same_seed_same_event():
    a, _ = sp.build_new_order(
        source_key="alpha_app",
        customer_ref="C1",
        catalogue=CATALOGUE,
        now=NOW,
        rng=random.Random(7),
    )
    b, _ = sp.build_new_order(
        source_key="alpha_app",
        customer_ref="C1",
        catalogue=CATALOGUE,
        now=NOW,
        rng=random.Random(7),
    )
    assert a == b


def test_follow_up_events_point_at_the_order():
    _, order = sp.build_new_order(
        source_key="alpha_app",
        customer_ref="C1",
        catalogue=CATALOGUE,
        now=NOW,
        rng=random.Random(2),
    )
    rng = random.Random(3)
    late = sp.build_delivered(order, late=True, rng=rng)
    on_time = sp.build_delivered(order, late=False, rng=rng)
    cancel = sp.build_cancelled(order, now=NOW, rng=rng)
    complaint = sp.build_complaint(order, now=NOW, rng=rng)
    assert {e["order"]["ref"] for e in (late, on_time, cancel, complaint)} == {order.ref}
    assert late["type"] == on_time["type"] == "order.delivered"
    assert datetime.fromisoformat(late["order"]["delivered_at"]) > order.promised_at
    assert (
        order.placed_at
        < datetime.fromisoformat(on_time["order"]["delivered_at"])
        <= order.promised_at
    )
    assert datetime.fromisoformat(late["order"]["delivered_at"]) <= NOW
    assert set(cancel["order"]) == {"ref", "reason"}
    assert set(complaint["order"]) == {"ref", "category", "text"}
    assert len(complaint["order"]["text"]) <= 500
    assert re.fullmatch(r"[a-z][a-z0-9_]{0,39}", complaint["order"]["category"])
    ids = [e["event_id"] for e in (late, on_time, cancel, complaint)]
    assert len(set(ids)) == 4


class FakeReceiver:
    """Checks signatures with its own HMAC and remembers event ids, like the contract says."""

    def __init__(self, secret: str):
        self.secret = secret
        self.seen: set[str] = set()
        self.orders: set[str] = set()
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        raw = request.content
        ts = request.headers["x-rd-timestamp"]
        want = (
            "sha256="
            + hmac.new(self.secret.encode(), f"{ts}.".encode() + raw, hashlib.sha256).hexdigest()
        )
        if not hmac.compare_digest(want, request.headers["x-rd-signature"]):
            return httpx.Response(401, json={"status": "rejected"})
        event = json.loads(raw)
        if event["event_id"] in self.seen:
            return httpx.Response(200, json={"status": "duplicate"})
        self.seen.add(event["event_id"])
        ref = event["order"]["ref"]
        if event["type"] == "order.placed":
            self.orders.add(ref)
        elif ref not in self.orders:
            return httpx.Response(200, json={"status": "ignored", "reason": "unknown_order"})
        return httpx.Response(200, json={"status": "applied"})


def sender(receiver: FakeReceiver) -> sp.Sender:
    client = httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(receiver))
    ep = sp.Endpoint(
        "0b5e0b5e-0000-4000-8000-000000000001", "alpha_app", "Alpha App", "North kitchen", SECRET
    )
    return sp.Sender(client, ep, "C1", CATALOGUE, random.Random(5), clock=lambda: NOW)


def test_story_answers_as_expected():
    rx = FakeReceiver(SECRET)
    s = sender(rx)
    results = [s.run(name) for name in sp.STORY]
    assert [r.status for r in results] == ["applied", "applied", "applied", "duplicate", "rejected"]
    assert all(r.ok for r in results)
    assert results[-1].http_status == 401
    assert {r.url.path for r in rx.requests} == {"/webhooks/partners/alpha_app"}
    assert all(r.headers["x-rd-endpoint"] == s.endpoint.endpoint_id for r in rx.requests)
    # Replay resends the complaint's exact bytes.
    assert rx.requests[3].content == rx.requests[2].content


def test_follow_up_alone_places_an_order_first():
    rx = FakeReceiver(SECRET)
    s = sender(rx)
    s.run("late_delivery")
    assert [h.scenario for h in s.history] == ["new_order", "late_delivery"]
    assert all(h.ok for h in s.history)


def test_bad_signature_is_never_the_replayed_body():
    rx = FakeReceiver(SECRET)
    s = sender(rx)
    s.run("new_order")
    s.run("bad_signature")
    assert s.run("replay_last").status == "duplicate"


def test_describe_lines_are_plain_and_flag_surprises():
    ok = sp.StepResult("replay_last", 200, "duplicate", None, "evt_1", "SIM-1")
    assert sp.describe(ok).startswith("ok ")
    assert "nothing changed" in sp.describe(ok)
    surprise = sp.StepResult("bad_signature", 200, "applied", None, "evt_2", "SIM-2")
    line = sp.describe(surprise)
    assert line.startswith("!! ") and "expected rejected" in line
    ignored = sp.StepResult("late_delivery", 200, "ignored", "unknown_order", "evt_3", "SIM-3")
    assert "ignored: unknown order" in sp.describe(ignored)


def test_output_never_prints_the_secret_or_customer_ref(capsys):
    rx = FakeReceiver(SECRET)
    s = sender(rx)
    for name in sp.STORY:
        print(sp.describe(s.run(name)))
    out = capsys.readouterr().out
    assert SECRET not in out
    assert "C1" not in out


def test_every_tenant_location_has_catalogue_lines(tenant):
    cfg = load_tenant(tenant)
    for loc in cfg.locations:
        lines = sp.catalogue_for(tenant.name, loc.name)
        assert lines, loc.slug
        assert all(isinstance(line.unit_paise, int) and line.unit_paise > 0 for line in lines)


def test_story_timing_stays_in_the_past():
    assert sp.PROMISE_MINUTES + sp.LATE_BY_MINUTES < sp.PLACED_MINUTES_AGO
    assert timedelta(minutes=sp.EARLY_BY_MINUTES) < timedelta(minutes=sp.PROMISE_MINUTES)
