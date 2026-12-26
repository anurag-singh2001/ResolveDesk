"""S24 simulated partner webhooks: isolation against the database. WRITTEN BUT NOT RUN when it
was built (shared test database busy; migration 0042 must be applied first).

- Both tables have RLS enabled and forced; the app role cannot write endpoints at all.
- partner_endpoint_lookup() returns four columns for one endpoint and works with no tenant set.
- Another tenant's endpoint cannot touch this tenant's data: its tenant comes from its own row,
  so naming this tenant's customer is `ignored` and nothing of this tenant changes.
- One tenant's HQ owner never sees the other's endpoints or events.
Tenants are taken from the tenant folders, never named.
"""

import time
import uuid

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.core import partner_webhooks as pw
from app.core.db import tenant_session
from app.core.models import (
    CatalogueItem,
    Customer,
    Location,
    LocationBrand,
    PartnerEndpoint,
    PartnerEvent,
    Transaction,
)
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.tenancy import tenant_id_for
from app.engine.partner_inbox import partner_card
from tests.helpers import login

pytestmark = pytest.mark.isolation


def test_rls_forced_on_both_tables(app_engine):
    with app_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('partner_endpoints', 'partner_events')"
            )
        ).all()
    assert {r.relname for r in rows} == {"partner_endpoints", "partner_events"}
    assert all(r.relrowsecurity and r.relforcerowsecurity for r in rows)


def _endpoints(maint_engine, seeded) -> dict:
    """One endpoint per tenant folder, at its first location, for its first webhook source."""
    out = {}
    for name, cfg in seeded.items():
        tid = tenant_id_for(cfg.slug)
        with tenant_session(tid, maint_engine) as s:
            location = s.scalar(select(Location).order_by(Location.slug).limit(1))
            pack = tenant_pack(s)
            settings = effective_settings(s, location_id=location.id, pack=pack)
            source = next(
                c.key for c in pack.channels if partner_card(pack.channels, settings, c.key)
            )
            s.execute(delete(PartnerEvent))
            s.execute(delete(PartnerEndpoint))
            ep = PartnerEndpoint(
                id=uuid.uuid4(), tenant_id=tid, source_key=source, location_id=location.id,
                label="Isolation endpoint (simulated)",
            )  # fmt: skip
            s.add(ep)
            out[name] = {
                "id": ep.id, "tid": tid, "source": source, "cfg": cfg,
                "location_id": location.id,
            }  # fmt: skip
    return out


@pytest.fixture
def endpoints(maint_engine, seeded_history):
    seeded = seeded_history
    if len(seeded) < 2:
        pytest.skip("needs two tenant folders")
    eps = _endpoints(maint_engine, seeded)
    yield eps
    for ep in eps.values():
        with tenant_session(ep["tid"], maint_engine) as s:
            s.execute(delete(PartnerEvent))
            s.execute(delete(PartnerEndpoint))


def test_app_role_cannot_write_endpoints(app_engine, endpoints, tenant):
    ep = endpoints[tenant.name]
    for sql in ("UPDATE partner_endpoints SET label = 'x'", "DELETE FROM partner_events"):
        with (
            pytest.raises(DBAPIError, match="permission denied"),
            tenant_session(ep["tid"], app_engine) as s,
        ):
            s.execute(text(sql))


def test_lookup_returns_only_four_columns_without_a_tenant(app_engine, endpoints, tenant):
    ep = endpoints[tenant.name]
    with app_engine.connect() as conn:
        result = conn.execute(text("SELECT * FROM partner_endpoint_lookup(:e)"), {"e": ep["id"]})
        assert list(result.keys()) == ["tenant_id", "source_key", "location_id", "disabled"]
        row = result.one()
        assert row.tenant_id == ep["tid"] and row.disabled is False
        assert conn.execute(
            text("SELECT count(*) FROM partner_endpoint_lookup(:e)"), {"e": uuid.uuid4()}
        ).scalar() == 0  # fmt: skip


def test_other_tenants_endpoint_cannot_touch_this_tenants_data(api, app_engine, endpoints, tenant):
    mine = endpoints[tenant.name]
    other = next(ep for name, ep in endpoints.items() if name != tenant.name)
    # The customer exists only in this tenant; the item is valid at the other endpoint's
    # location. So the only reason to refuse is that the other endpoint's tenant (from its own
    # row) has no such customer: proof the tenant never comes from the body.
    with tenant_session(other["tid"], app_engine) as s:
        other_refs = set(s.scalars(select(Customer.external_ref)))
        brand = s.scalar(
            select(LocationBrand.brand_id)
            .where(LocationBrand.location_id == other["location_id"])
            .order_by(LocationBrand.brand_id)
        )
        item = s.scalar(
            select(CatalogueItem).where(CatalogueItem.brand_id == brand).order_by(CatalogueItem.sku)
        )
        sku, name, price = item.sku, item.name, item.price_paise
        other_before = s.scalar(select(func.count()).select_from(Transaction))
    with tenant_session(mine["tid"], app_engine) as s:
        only_mine = [
            r for r in s.scalars(select(Customer.external_ref).order_by(Customer.external_ref))
            if r not in other_refs
        ]  # fmt: skip
        before = s.scalar(select(func.count()).select_from(Transaction))
    if not only_mine:
        pytest.skip("no customer reference exists in this tenant alone")
    my_customer = only_mine[0]
    ref = f"SIM-X-{uuid.uuid4().hex[:8]}"
    event = {
        "event_id": f"evt_{uuid.uuid4().hex[:12]}",
        "type": "order.placed",
        "occurred_at": "2026-12-26T10:00:00+00:00",
        "order": {
            "ref": ref, "customer_ref": my_customer,
            "items": [{"sku": sku, "name": name, "qty": 1, "unit_paise": price}],
            "total_paise": price, "promised_at": "2026-12-26T10:30:00+00:00",
        },
    }  # fmt: skip
    raw = pw.encode(event)
    secret = pw.derive_secret(get_settings().jwt_secret, other["id"])
    headers = pw.signed_headers(other["id"], secret, int(time.time()), raw)
    resp = api.post(f"/webhooks/partners/{other['source']}", content=raw, headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored", "reason": "unknown_customer"}
    with tenant_session(other["tid"], app_engine) as s:
        assert s.scalar(select(func.count()).select_from(Transaction)) == other_before
    with tenant_session(mine["tid"], app_engine) as s:
        assert s.scalar(select(func.count()).select_from(Transaction)) == before
        assert s.scalar(select(func.count()).select_from(PartnerEvent)) == 0
    # The other endpoint's secret cannot sign for this tenant's endpoint either.
    forged = pw.signed_headers(mine["id"], secret, int(time.time()), raw)
    resp = api.post(f"/webhooks/partners/{mine['source']}", content=raw, headers=forged)
    assert resp.status_code == 401 and resp.json() == {"status": "rejected"}
    with tenant_session(mine["tid"], app_engine) as s:
        assert s.scalar(select(func.count()).select_from(Transaction)) == before


def test_hq_sees_only_own_endpoints_and_events(api, endpoints, tenant):
    mine = endpoints[tenant.name]
    others = {str(ep["id"]) for name, ep in endpoints.items() if name != tenant.name}
    cfg = mine["cfg"]
    headers = login(api, cfg.slug, next(u for u in cfg.users if u.role == "hq_owner").email)
    listed = {e["endpoint_id"] for e in api.get("/admin/partner-endpoints", headers=headers).json()}
    assert listed == {str(mine["id"])} and not listed & others
    api.post(
        "/admin/partner-sim/send",
        json={"source_key": mine["source"], "scenario": "bad_signature"},
        headers=headers,
    )
    for name, ep in endpoints.items():
        if name == tenant.name:
            continue
        h = login(
            api, ep["cfg"].slug, next(u for u in ep["cfg"].users if u.role == "hq_owner").email
        )
        assert api.get("/admin/partner-events", headers=h).json() == []
