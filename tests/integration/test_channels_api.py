"""S23.C1/C2 Channels API against the database. WRITTEN BUT NOT RUN when it was built (the
shared database was reserved for the v3 release; migration 0041 must be applied first). Runs for
every tenant folder and never names one: who may do what comes from the users' roles.
"""

from datetime import date

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.db import tenant_session
from app.core.models import AuditEvent, ChannelRequest
from app.core.tenancy import tenant_id_for
from app.core.verticals import load_pack
from tests.helpers import login

REQUEST = {"contact_name": "Made-up Person", "contact_email": "person@example.test", "note": "n"}


@pytest.fixture(autouse=True)
def _remove_requests(maint_engine, seeded, tenant):
    """Requests are append-only for the app role; the maintenance role clears this test's."""
    yield
    tid = tenant_id_for(seeded[tenant.name].slug)
    with tenant_session(tid, maint_engine) as s:
        s.execute(delete(ChannelRequest).where(ChannelRequest.tenant_id == tid))


def _users(cfg, role):
    return [u for u in cfg.users if u.role == role]


def _hq(api, cfg):
    return login(api, cfg.slug, _users(cfg, "hq_owner")[0].email)


def test_needs_a_token(api):
    assert api.get("/channels").status_code == 401


def test_hq_and_franchisee_read_others_are_403(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    for user in cfg.users:
        resp = api.get("/channels", headers=login(api, cfg.slug, user.email))
        expected = 200 if user.role in ("hq_owner", "franchisee_owner") else 403
        assert resp.status_code == expected, user.email


def test_catalogue_is_the_tenant_pack_and_never_connected(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    pack = load_pack(cfg.vertical_pack)
    body = api.get("/channels", headers=_hq(api, cfg)).json()
    assert body["demo"] is True
    cards = {c["key"]: c for c in body["channels"]}
    assert set(cards) == {c.key for c in pack.channels}
    statuses = {c["status"] for c in cards.values()}
    assert "connected" not in statuses and "ready_to_set_up" not in statuses
    assert "demo_data" in statuses  # seeded orders and mocks are labelled as demo data
    for card in pack.channels:
        out = cards[card.key]
        assert out["last_received_at"] is None
        if card.kind == "delivery_app":
            assert "stay in the partner app" in out["partner_app_note"]
        else:
            assert out["partner_app_note"] is None
        if card.platform_approval and not set(card.order_sources) & set(pack.order_sources):
            assert out["status"] == "needs_approval"
        if set(card.order_sources) & set(pack.order_sources):
            assert out["status"] == "demo_data"


def test_hq_request_is_saved_audited_redacted_and_shown_as_a_date(
    api, app_engine, seeded_history, tenant
):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    headers = _hq(api, cfg)
    key = load_pack(cfg.vertical_pack).channels[0].key
    resp = api.post(f"/channels/{key}/requests", json=REQUEST, headers=headers)
    assert resp.status_code == 201, resp.text
    with tenant_session(tid, app_engine) as s:
        row = s.scalars(select(ChannelRequest).order_by(ChannelRequest.created_at.desc())).first()
        assert row.channel_key == key and row.contact_email == REQUEST["contact_email"]
        event = s.scalars(
            select(AuditEvent)
            .where(AuditEvent.event == "channel.requested", AuditEvent.entity_id == row.id)
        ).one()  # fmt: skip
        payload = event.payload  # read while the session is open
        assert payload["channel_key"] == key
        for field in ("contact_name", "contact_email", "note"):
            assert payload[field] == "[redacted]"
        assert REQUEST["contact_email"] not in str(payload)
    cards = {c["key"]: c for c in api.get("/channels", headers=headers).json()["channels"]}
    assert cards[key]["requested_at"] is not None


def test_a_repeat_on_the_same_day_returns_the_saved_request(
    api, app_engine, seeded_history, tenant
):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    headers = _hq(api, cfg)
    key = load_pack(cfg.vertical_pack).channels[0].key
    first = api.post(f"/channels/{key}/requests", json=REQUEST, headers=headers)
    assert first.status_code == 201, first.text
    with tenant_session(tid, app_engine) as s:
        rows = s.scalar(select(func.count()).select_from(ChannelRequest))
        audits = s.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event == "channel.requested")
        )
    repeat = {**REQUEST, "note": "again"}
    again = api.post(f"/channels/{key}/requests", json=repeat, headers=headers)
    assert again.status_code == 200
    assert again.json()["requested_at"] == first.json()["requested_at"]
    with tenant_session(tid, app_engine) as s:
        assert s.scalar(select(func.count()).select_from(ChannelRequest)) == rows
        assert (
            s.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event == "channel.requested")
            )
            == audits
        )


def test_franchisee_and_manager_cannot_request_and_never_see_the_date(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    key = load_pack(cfg.vertical_pack).channels[0].key
    for user in cfg.users:
        if user.role in ("franchisee_owner", "location_manager", "customer"):
            headers = login(api, cfg.slug, user.email)
            resp = api.post(f"/channels/{key}/requests", json=REQUEST, headers=headers)
            assert resp.status_code == 403, user.email
            if user.role == "franchisee_owner":
                cards = api.get("/channels", headers=headers).json()["channels"]
                assert all(c["requested_at"] is None for c in cards)


@pytest.mark.parametrize("extra", ["password", "token", "api_key"])
def test_extra_fields_are_422_and_nothing_is_saved(api, app_engine, seeded_history, tenant, extra):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    key = load_pack(cfg.vertical_pack).channels[0].key
    with tenant_session(tid, app_engine) as s:
        before = s.scalar(select(func.count()).select_from(ChannelRequest))
    resp = api.post(
        f"/channels/{key}/requests", json={**REQUEST, extra: "s3cret"}, headers=_hq(api, cfg)
    )
    assert resp.status_code == 422
    with tenant_session(tid, app_engine) as s:
        assert s.scalar(select(func.count()).select_from(ChannelRequest)) == before


def test_unknown_or_hidden_channel_is_404(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    resp = api.post("/channels/not_in_catalogue/requests", json=REQUEST, headers=_hq(api, cfg))
    assert resp.status_code == 404


def test_app_role_cannot_update_or_delete_requests(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    key = load_pack(cfg.vertical_pack).channels[0].key
    assert api.post(f"/channels/{key}/requests", json=REQUEST, headers=_hq(api, cfg)
                    ).status_code == 201  # fmt: skip
    for sql in ("UPDATE channel_requests SET note = 'x'", "DELETE FROM channel_requests"):
        with (
            pytest.raises(DBAPIError, match="permission denied"),
            tenant_session(tid, app_engine) as s,
        ):
            s.execute(text(sql))


def test_no_contact_is_rejected_by_the_database_too(app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as s:
        user_id = s.execute(text("SELECT id FROM users LIMIT 1")).scalar()
    with (
        pytest.raises(DBAPIError, match="ck_channel_requests_contact"),
        tenant_session(tid, app_engine) as s,
    ):
        s.add(
            ChannelRequest(
                tenant_id=tid,
                channel_key="k",
                contact_name="n",
                created_by=user_id,
                request_day=date(2026, 12, 25),
            )
        )
        s.flush()
