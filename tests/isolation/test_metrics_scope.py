"""Isolation matrix for the dashboard metrics and their ops summary (S22 demo dashboard).

Every staff user of each tenant sees exactly the locations in their scope; another tenant's
location, or one out of scope, is a 404 with no detail; customers are refused. Never names a
tenant: scope comes from each user's role and membership.
"""

import pytest
from sqlalchemy import select

from app.core.db import tenant_session
from app.core.models import Location
from app.core.tenancy import tenant_id_for
from tests.helpers import login

pytestmark = pytest.mark.isolation

URL = "/insights/metrics"


def _location_ids(engine, slug):
    with tenant_session(tenant_id_for(slug), engine) as s:
        return dict(s.execute(select(Location.slug, Location.id)).all())


def test_customers_cannot_read_metrics(api, seeded, tenant):
    cfg = seeded[tenant.name]
    customer = next((u for u in cfg.users if u.role == "customer"), None)
    if customer is None:
        pytest.skip("this tenant has no customer user")
    headers = login(api, cfg.slug, customer.email)
    assert api.get(URL, params={"group_by": "location"}, headers=headers).status_code == 403


def test_staff_summaries_cover_exactly_their_locations(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    own = _location_ids(app_engine, cfg.slug)
    for user in (u for u in cfg.users if u.role != "customer"):
        headers = login(api, cfg.slug, user.email)
        resp = api.get(URL, params={"group_by": "location"}, headers=headers)
        if user.role not in ("hq_owner", "franchisee_owner", "location_manager"):
            assert resp.status_code == 403, user.email
            continue
        assert resp.status_code == 200, (user.email, resp.text)
        body = resp.json()
        allowed = set(own) if user.role == "hq_owner" else set(user.locations)
        assert {str(g["id"]) for g in body["groups"]} == {str(own[s]) for s in allowed}
        # The scope-wide summary is exactly the sum over the caller's own locations.
        whole = api.get(URL, headers=headers).json()["groups"][0]["summary"]
        for key in ("orders", "revenue_paise", "remedy_spend_paise", "cases_opened"):
            assert whole[key] == sum(g["summary"][key] for g in body["groups"]), (user.email, key)
        cats: dict[str, int] = {}
        for g in body["groups"]:
            for k, v in g["summary"]["cases_by_category"].items():
                cats[k] = cats.get(k, 0) + v
        assert whole["cases_by_category"] == cats, user.email
        for slug, location_id in own.items():
            r = api.get(URL, params={"location_id": str(location_id)}, headers=headers)
            assert r.status_code == (200 if slug in allowed else 404), (user.email, slug)
            if r.status_code == 404:
                assert r.json() == {"detail": "not found"}


def test_other_tenant_locations_are_404_for_every_staff_role(api, app_engine, seeded, tenant):
    cfg = seeded[tenant.name]
    others = [name for name in seeded if name != tenant.name]
    assert others, "isolation tests need at least two tenants"
    foreign = [
        lid for other in others for lid in _location_ids(app_engine, seeded[other].slug).values()
    ]
    staff = [u for u in cfg.users if u.role in ("hq_owner", "franchisee_owner", "location_manager")]
    for user in staff:
        headers = login(api, cfg.slug, user.email)
        for location_id in foreign:
            r = api.get(URL, params={"location_id": str(location_id)}, headers=headers)
            assert r.status_code == 404, (user.email, location_id)
            assert r.json() == {"detail": "not found"}
