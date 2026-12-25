"""S23.C2 channel requests: tenant isolation and the platform-only read path. WRITTEN BUT NOT RUN
when it was built (the shared database was reserved for the v3 release; migration 0041 must be
applied first). Tests never name a tenant: the `tenants` fixture makes two fresh ones (each with
one request row, see conftest), and tenant-user tests run over every folder under tenants/.
"""

from datetime import date

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import ProgrammingError

from app.api.routes_platform import CHANNEL_REQUESTS_PER_TENANT
from app.core.db import tenant_session
from app.core.models import ChannelRequest
from app.core.tenancy import tenant_id_for
from app.core.verticals import load_pack
from tests.helpers import login
from tests.isolation.test_platform_admin import (  # noqa: F401  (fixtures)
    ROLE,
    _clean_settings,
    _platform_headers,
    _slugs,
    papi,
    platform_engine,
    platform_env,
)

pytestmark = pytest.mark.isolation

VIEW = "platform_channel_requests_v"
REQUEST = {"contact_name": "Made-up Person", "contact_email": "person@example.test"}


def test_rls_is_enabled_and_forced(owner_engine):
    with owner_engine.connect() as c:
        enabled, forced = c.execute(
            text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                 "WHERE relname = 'channel_requests'")
        ).one()  # fmt: skip
        policies = c.execute(
            text("SELECT count(*) FROM pg_policies WHERE tablename = 'channel_requests' "
                 "AND policyname = 'tenant_isolation'")
        ).scalar()  # fmt: skip
    assert enabled and forced and policies == 1


def test_a_tenant_sees_only_its_own_requests(app_engine, tenants):
    a, b = tenants
    with tenant_session(a.tenant_id, app_engine) as s:
        owners = set(s.scalars(select(ChannelRequest.tenant_id)))
    assert owners == {a.tenant_id}


def test_other_tenant_request_never_shows_on_the_card(
    papi,  # noqa: F811
    app_engine,
    maint_engine,
    seeded,
    tenant,
):
    """A request saved for another business never marks this business's card as requested."""
    cfg = seeded[tenant.name]
    others = [c for name, c in seeded.items() if name != tenant.name]
    if not others:
        pytest.skip("needs a second tenant folder")
    other = others[0]
    other_tid = tenant_id_for(other.slug)
    key = load_pack(cfg.vertical_pack).channels[0].key
    with tenant_session(other_tid, app_engine) as s:
        user_id = s.execute(text("SELECT id FROM users LIMIT 1")).scalar()
        s.add(
            ChannelRequest(
                tenant_id=other_tid,
                channel_key=key,
                created_by=user_id,
                request_day=date(2026, 12, 25),
                **REQUEST,
            )
        )
    try:
        hq = next(u for u in cfg.users if u.role == "hq_owner")
        cards = papi.get("/channels", headers=login(papi, cfg.slug, hq.email)).json()["channels"]
        assert all(c["requested_at"] is None for c in cards if c["key"] == key)
    finally:
        with tenant_session(other_tid, maint_engine) as s:
            s.execute(delete(ChannelRequest).where(ChannelRequest.tenant_id == other_tid))


def test_location_manager_cannot_open_channels(papi, seeded, tenant):  # noqa: F811
    cfg = seeded[tenant.name]
    for user in cfg.users:
        if user.role == "location_manager":
            headers = login(papi, cfg.slug, user.email)
            assert papi.get("/channels", headers=headers).status_code == 403


def test_tenant_token_cannot_read_the_platform_list(papi, seeded, tenant):  # noqa: F811
    cfg = seeded[tenant.name]
    assert papi.get("/platform/channel-requests").status_code == 401
    for user in cfg.users:
        headers = login(papi, cfg.slug, user.email)
        assert papi.get("/platform/channel-requests", headers=headers).status_code == 403


def test_platform_owner_sees_requests_from_both_tenants(papi, app_engine, tenants):  # noqa: F811
    a, b = tenants
    rows = papi.get("/platform/channel-requests", headers=_platform_headers(papi))
    assert rows.status_code == 200
    slugs = {r["tenant_slug"] for r in rows.json()}
    assert {_slugs(app_engine, a), _slugs(app_engine, b)} <= slugs
    for row in rows.json():
        assert "id" not in row and "tenant_id" not in row and "created_by" not in row


def test_platform_count_matches_the_tenant_own_rows(papi, app_engine, tenants):  # noqa: F811
    a, _ = tenants
    with tenant_session(a.tenant_id, app_engine) as s:
        own = s.scalar(select(func.count()).select_from(ChannelRequest))
    rows = papi.get("/platform/channel-requests", headers=_platform_headers(papi)).json()
    assert sum(r["tenant_slug"] == _slugs(app_engine, a) for r in rows) == own


def test_platform_role_cannot_select_the_table(platform_engine):  # noqa: F811
    with platform_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied"):
        c.execute(text("SELECT 1 FROM channel_requests LIMIT 1"))


@pytest.mark.parametrize("role", ["resolvedesk_app", "resolvedesk_maint"])
def test_app_roles_cannot_read_the_platform_view(app_engine, maint_engine, role):
    engine = app_engine if role == "resolvedesk_app" else maint_engine
    with engine.connect() as c:
        assert not c.execute(
            text("SELECT has_table_privilege(current_user, :v, 'SELECT')"), {"v": VIEW}
        ).scalar()


def test_view_has_no_row_tenant_or_user_id(platform_engine):  # noqa: F811
    with platform_engine.connect() as c:
        cols = c.execute(
            text("SELECT column_name FROM information_schema.columns WHERE table_name = :v"),
            {"v": VIEW},
        ).scalars().all()  # fmt: skip
    assert cols and not [col for col in cols if col == "id" or col.endswith("_id")]


def test_view_not_owned_by_the_platform_role(platform_engine):  # noqa: F811
    with platform_engine.connect() as c:
        owner = c.execute(
            text("SELECT viewowner FROM pg_views WHERE viewname = :v"), {"v": VIEW}
        ).scalar()
    assert owner and owner != ROLE


def test_platform_list_keeps_at_most_the_cap_per_tenant(papi, app_engine, tenants):  # noqa: F811
    rows = papi.get("/platform/channel-requests", headers=_platform_headers(papi)).json()
    per_tenant: dict[str, int] = {}
    for r in rows:
        per_tenant[r["tenant_slug"]] = per_tenant.get(r["tenant_slug"], 0) + 1
        assert "note" not in r
    assert all(n <= CHANNEL_REQUESTS_PER_TENANT for n in per_tenant.values())
