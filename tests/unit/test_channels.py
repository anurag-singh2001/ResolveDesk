"""Channels page (S23.C1/C2), without a database.

The catalogue comes from each tenant's vertical pack (through the `tenant` fixture, never by
name); the status rules are pure functions; the request schema is Pydantic. "Connected" must be
impossible today: no connector is real, and dev, test and demo deployments never show it.
"""

import contextlib
import logging
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

import app.connectors.mock_connectors  # noqa: F401  (registers the mocks)
from app.api import routes_channels
from app.api.deps import get_clock, get_tenant_context, tenant_db
from app.api.routes_channels import ChannelRequestIn
from app.connectors.base import MessagingConnector, registered_connectors
from app.core import audit
from app.core import channels as ch
from app.core.settings_resolver import resolve
from app.core.tenancy import TenantContext
from app.core.tenant_config import load_tenant
from app.core.verticals import ChannelCard, VerticalPack, load_pack
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_KINDS = {"delivery_app", "own_app", "pos", "payments", "riders", "messaging", "reviews"}
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def _pack(tenant: Path) -> VerticalPack:
    return load_pack(load_tenant(tenant).vertical_pack)


def _settings(tenant: Path) -> dict:
    cfg = load_tenant(tenant)
    pack = load_pack(cfg.vertical_pack)
    return resolve(pack.settings, cfg.settings.org)


def _card(**over) -> ChannelCard:
    base = {
        "key": "made_up",
        "name": "Made-up system",
        "kind": "pos",
        "reads": ["r"],
        "can_do": ["c"],
        "cannot_do": ["n"],
        "business_provides": ["b"],
    }
    return ChannelCard.model_validate(base | over)


def _ev(seen=(), selected=(), last=None, live=False) -> ch.Evidence:
    return ch.Evidence(frozenset(seen), frozenset(selected), last or {}, live)


class _RealMessaging(MessagingConnector):
    """A stand-in for a future real provider; never registered."""

    name = "made_up_real_messaging"
    real: ClassVar[bool] = True

    def send(self, ctx, idempotency_key, to, template, params):  # pragma: no cover
        raise AssertionError("never called")


REG = registered_connectors() | {_RealMessaging.name: _RealMessaging}


# --- Catalogue in the packs -------------------------------------------------------------------


def test_every_tenant_catalogue_covers_the_required_systems(tenant):
    pack = _pack(tenant)
    assert {c.kind for c in pack.channels} >= REQUIRED_KINDS
    for card in pack.channels:
        assert card.name and card.reads and card.can_do and card.cannot_do
        assert card.business_provides


def test_every_tenant_has_delivery_apps_needing_platform_approval(tenant):
    apps = [c for c in _pack(tenant).channels if c.kind == "delivery_app"]
    assert len(apps) >= 2
    assert sum(c.platform_approval for c in apps) >= 2


def test_catalogue_connectors_are_registered_and_none_is_real(tenant):
    registry = registered_connectors()
    for card in _pack(tenant).channels:
        for name in card.connectors:
            assert name in registry, f"{card.key} names unknown connector {name}"
    assert not any(cls.real for cls in registry.values())


def test_pack_rejects_duplicate_channel_keys(tenant):
    data = _pack(tenant).model_dump(mode="json")
    data["channels"].append(data["channels"][0])
    with pytest.raises(ValidationError, match="unique"):
        VerticalPack.model_validate(data)


def test_card_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        _card(connected=True)


def test_channel_names_stay_out_of_channels_code(tenant):
    """Display names live in the packs only; the Channels code never spells one out."""
    files = [
        ROOT / "app/core/channels.py",
        ROOT / "app/api/routes_channels.py",
        ROOT / "web/src/pages/ChannelsPage.tsx",
        ROOT / "web/src/platform/ChannelRequestsPage.tsx",
    ]
    text = "\n".join(f.read_text(encoding="utf-8").lower() for f in files)
    for card in _pack(tenant).channels:
        if card.kind in {"delivery_app", "messaging", "reviews"}:
            assert card.name.lower() not in text, card.name


# --- Status rules -----------------------------------------------------------------------------


def test_mock_only_system_is_available_on_request_never_ready_to_set_up():
    card = _card(connectors=["mock_pos"])
    assert ch.channel_status(card, REG, _ev()) == ("available_on_request", None)


def test_system_with_no_connector_is_available_on_request():
    assert ch.channel_status(_card(), REG, _ev())[0] == "available_on_request"


def test_platform_approval_without_evidence_needs_approval():
    card = _card(kind="delivery_app", platform_approval=True, order_sources=["made_up_app"])
    assert ch.channel_status(card, REG, _ev())[0] == "needs_approval"


def test_orders_from_the_source_mean_demo_data():
    card = _card(order_sources=["made_up_src"])
    assert ch.channel_status(card, REG, _ev(seen={"made_up_src"}))[0] == "demo_data"


def test_selected_mock_connector_means_demo_data():
    card = _card(connectors=["mock_messaging"])
    assert ch.channel_status(card, REG, _ev(selected={"mock_messaging"}))[0] == "demo_data"


def test_real_connector_not_set_up_is_ready_to_set_up():
    card = _card(kind="messaging", connectors=[_RealMessaging.name])
    assert ch.channel_status(card, REG, _ev(live=True))[0] == "ready_to_set_up"


def test_connected_needs_real_selected_received_and_live():
    card = _card(kind="messaging", connectors=[_RealMessaging.name])
    last = {_RealMessaging.name: NOW}
    ev = _ev(selected={_RealMessaging.name}, last=last, live=True)
    assert ch.channel_status(card, REG, ev) == ("connected", NOW)
    # Without a last-received time, it is not connected.
    assert ch.channel_status(card, REG, _ev(selected={_RealMessaging.name}, live=True))[0] != (
        "connected"
    )


def test_connected_is_impossible_outside_live_even_for_a_real_connector():
    card = _card(kind="messaging", connectors=[_RealMessaging.name])
    ev = _ev(selected={_RealMessaging.name}, last={_RealMessaging.name: NOW}, live=False)
    assert ch.channel_status(card, REG, ev)[0] != "connected"


def test_mock_connector_is_never_connected_even_with_a_received_time():
    card = _card(connectors=["mock_pos"])
    ev = _ev(selected={"mock_pos"}, last={"mock_pos": NOW}, live=True)
    assert ch.channel_status(card, REG, ev)[0] == "demo_data"


@pytest.mark.parametrize(
    ("env", "demo_auth", "allowed"),
    [("dev", False, False), ("test", False, False), ("prod", True, False), ("prod", False, True)],
)
def test_live_status_allowed_only_in_prod_without_demo_sign_in(env, demo_auth, allowed):
    assert ch.live_status_allowed(env, demo_auth) is allowed


def test_honesty_guard_refuses_connected_outside_live():
    with pytest.raises(ch.DishonestStatus):
        ch.check_honest("connected", live_allowed=False)
    assert ch.check_honest("demo_data", live_allowed=False) == "demo_data"


@pytest.mark.parametrize("live", [False, True])
def test_tenant_catalogue_on_seeded_data_never_shows_connected(tenant, live):
    """The tenant's own catalogue and settings with orders from every pack source."""
    pack, settings = _pack(tenant), _settings(tenant)
    ev = ch.Evidence(
        frozenset(pack.order_sources), frozenset(ch.selected_connectors(settings)), {}, live
    )
    statuses = {c.key: ch.channel_status(c, registered_connectors(), ev)[0] for c in pack.channels}
    assert "connected" not in statuses.values()
    assert "ready_to_set_up" not in statuses.values()
    assert "demo_data" in statuses.values()  # the seeded orders and mocks are labelled as demo
    for card in pack.channels:
        if card.platform_approval and not set(card.order_sources) & set(pack.order_sources):
            assert statuses[card.key] == "needs_approval"


def test_tenant_can_hide_cards_through_settings(tenant):
    pack = _pack(tenant)
    first = pack.channels[0].key
    settings = resolve(pack.settings, {"channels_hidden": [first, "not_a_channel"]})
    shown = ch.visible_cards(pack.channels, settings["channels_hidden"])
    assert first not in {c.key for c in shown}
    assert len(shown) == len(pack.channels) - 1


def test_selected_connectors_read_from_settings(tenant):
    names = ch.selected_connectors(_settings(tenant))
    assert names and names <= set(registered_connectors())


# --- "We use this" request schema --------------------------------------------------------------


def _req(**over) -> dict:
    return {"contact_name": "A. Person", "contact_email": "a@example.test", "note": "x"} | over


@pytest.mark.parametrize("field", ["password", "token", "api_key", "tenant_id", "created_by"])
def test_request_rejects_any_extra_field(field):
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(**{field: "secret-value"}))


def test_request_needs_an_email_or_a_phone():
    with pytest.raises(ValidationError, match="email or a phone"):
        ChannelRequestIn.model_validate(_req(contact_email=None))
    with pytest.raises(ValidationError, match="email or a phone"):
        ChannelRequestIn.model_validate(_req(contact_email="  "))
    ok = ChannelRequestIn.model_validate(_req(contact_email=None, contact_phone="+91 98765 43210"))
    assert ok.contact_phone == "+91 98765 43210"


def test_request_bounds_and_formats():
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(note="x" * 501))
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(contact_email="not-an-email"))
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(contact_email=None, contact_phone="call me"))
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(contact_name=""))


def test_request_audit_payload_is_redacted():
    body = ChannelRequestIn.model_validate(_req(contact_phone="+91 98765 43210"))
    stored = audit.redact({"channel_key": "k", **body.model_dump()})
    assert stored["channel_key"] == "k"
    for field in ("contact_name", "contact_email", "contact_phone", "note"):
        assert stored[field] == "[redacted]"


# --- Role gates (no database: the gate answers before any query) -------------------------------


def _client(role: str, db=None, now: datetime = NOW) -> TestClient:
    ctx = TenantContext(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
        role=role,  # type: ignore[arg-type]
        brand_ids=frozenset(),
        location_ids=frozenset(),
    )
    app = create_app()
    app.dependency_overrides[get_tenant_context] = lambda: ctx
    app.dependency_overrides[tenant_db] = lambda: db  # None: any query would fail loudly
    app.dependency_overrides[get_clock] = lambda: now
    return TestClient(app)


@pytest.mark.parametrize("role", ["location_manager", "customer"])
def test_other_roles_cannot_read_channels(role):
    assert _client(role).get("/channels").status_code == 403


@pytest.mark.parametrize("role", ["franchisee_owner", "location_manager", "customer"])
def test_only_hq_can_send_a_request(role):
    res = _client(role).post("/channels/any_key/requests", json=_req())
    assert res.status_code == 403


def test_request_with_a_password_field_is_422():
    res = _client("hq_owner").post("/channels/any_key/requests", json=_req(password="hunter2"))
    assert res.status_code == 422


# --- Review fixes (2026-12-25) ------------------------------------------------------------------


def test_every_delivery_app_source_is_an_aggregator_source(tenant):
    """A delivery-app card says ResolveDesk does not refund its orders; the refund rule must
    agree, so every such card's order sources are in the aggregator sources setting."""
    pack = _pack(tenant)
    aggregators = {str(x).lower() for x in _settings(tenant)["aggregator_order_sources"]}
    for card in pack.channels:
        if card.kind == "delivery_app":
            assert card.order_sources, card.key
            assert set(card.order_sources) <= aggregators, card.key
            assert all(pack.fulfilment_kinds.get(src) == "delivery" for src in card.order_sources)


@pytest.mark.parametrize("bad", ["one_key", 7, {"k": 1}, ["ok", 3], [None]])
def test_bad_channels_hidden_falls_back_to_showing_every_card(tenant, bad, caplog):
    pack = _pack(tenant)
    with caplog.at_level(logging.WARNING, logger="app.core.channels"):
        shown = ch.visible_cards(pack.channels, ch.hidden_keys(bad))
    assert len(shown) == len(pack.channels)
    assert "channels_hidden ignored" in caplog.text


def test_good_or_missing_channels_hidden_is_used_as_is():
    assert ch.hidden_keys(None) == []
    assert ch.hidden_keys(["a", "b"]) == ["a", "b"]


@pytest.mark.parametrize("field", ["contact_name", "contact_email", "contact_phone", "note"])
@pytest.mark.parametrize("char", ["\x00", "\x07", "\x1b", "\x7f", "\x85"])
def test_control_characters_are_rejected(field, char):
    values = {
        "contact_name": f"A{char}B",
        "contact_email": f"a{char}@example.test",
        "contact_phone": f"+91 98765{char}43210",
        "note": f"line{char}more",
    }
    with pytest.raises(ValidationError):
        ChannelRequestIn.model_validate(_req(**{field: values[field]}))


def test_note_keeps_line_breaks_and_tabs():
    assert ChannelRequestIn.model_validate(_req(note="one\ntwo\r\n\tthree")).note


def test_control_character_request_is_422():
    res = _client("hq_owner").post("/channels/k/requests", json=_req(contact_name="A\x00B"))
    assert res.status_code == 422


@pytest.fixture
def catalogue(tenant, monkeypatch):
    """The tenant's pack and settings without a database; returns a setter for overrides."""
    pack = _pack(tenant)
    state = {"org": load_tenant(tenant).settings.org}
    monkeypatch.setattr(routes_channels, "tenant_pack", lambda db: pack)
    monkeypatch.setattr(
        routes_channels,
        "effective_settings",
        lambda db, pack=None: resolve(pack.settings, state["org"]),
    )

    def _set(**over):
        state["org"] = {**state["org"], **over}

    return pack, _set


class FakeSession:
    """Just enough of a Session for the request route. `found` answers each lookup in turn."""

    def __init__(self, found=(), conflict=False):
        self.found, self.conflict = list(found), conflict
        self.added: list = []

    def scalar(self, stmt):
        return self.found.pop(0) if self.found else None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        if self.conflict:
            self.conflict = False
            self.added.clear()
            raise IntegrityError("INSERT", {}, Exception("uq_channel_requests_day"))

    def refresh(self, obj):
        obj.created_at = NOW

    def begin_nested(self):
        return contextlib.nullcontext()


def test_hidden_card_cannot_be_requested(catalogue):
    pack, set_settings = catalogue
    key = pack.channels[0].key
    set_settings(channels_hidden=[key])
    res = _client("hq_owner").post(f"/channels/{key}/requests", json=_req())
    assert res.status_code == 404


def test_unknown_card_cannot_be_requested(catalogue):
    res = _client("hq_owner").post("/channels/not_in_catalogue/requests", json=_req())
    assert res.status_code == 404


def test_first_request_of_the_day_is_saved_with_the_local_date(catalogue):
    pack, _ = catalogue
    key = pack.channels[0].key
    db = FakeSession()
    late = datetime(2026, 12, 25, 20, 0, tzinfo=UTC)  # already the 26th in an eastern zone
    res = _client("hq_owner", db, now=late).post(f"/channels/{key}/requests", json=_req())
    assert res.status_code == 201
    [row] = [o for o in db.added if isinstance(o, routes_channels.ChannelRequest)]
    tz_day = routes_channels.business_date(late, resolve(pack.settings))
    assert row.request_day == tz_day and isinstance(tz_day, date)
    assert any(getattr(o, "event", None) == "channel.requested" for o in db.added)


def test_repeat_on_the_same_day_returns_the_saved_request_and_inserts_nothing(catalogue):
    pack, _ = catalogue
    key = pack.channels[0].key
    saved = routes_channels.ChannelRequest(channel_key=key, created_at=NOW)
    db = FakeSession(found=[saved])
    res = _client("hq_owner", db).post(f"/channels/{key}/requests", json=_req())
    assert res.status_code == 200
    assert res.json()["requested_at"].startswith("2026-12-25T09:00")
    assert db.added == []  # no row, no audit event


def test_concurrent_repeat_falls_back_to_the_saved_request(catalogue):
    pack, _ = catalogue
    key = pack.channels[0].key
    saved = routes_channels.ChannelRequest(channel_key=key, created_at=NOW)
    db = FakeSession(found=[None, saved], conflict=True)
    res = _client("hq_owner", db).post(f"/channels/{key}/requests", json=_req())
    assert res.status_code == 200
    assert db.added == []
