"""Isolation for the HQ home (S23.H1-H3): a franchisee sees only their own outlets, totals
included; location managers and customers cannot open it; another tenant's records never
appear and stay 404. Never names a tenant: scope comes from each user's role and membership.
"""

import uuid
from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import select, text

from app.api.deps import get_clock
from app.core.db import tenant_session
from app.core.models import Location
from app.core.tenancy import tenant_id_for
from tests.helpers import login

pytestmark = pytest.mark.isolation

URL = "/home"


@pytest.fixture(autouse=True)
def _reset_clock(api):
    yield
    api.app.dependency_overrides.pop(get_clock, None)


def _at_history_end(api, cfg):
    end = cfg.simulation.end_date + timedelta(days=1)
    api.app.dependency_overrides[get_clock] = lambda: datetime.combine(end, time(9), UTC)
    return cfg.simulation.end_date


def _ids(body):
    return {i["id"] for i in body["needs_you"]["items"]} | {
        i["case_id"] for i in body["needs_you"]["items"] if i.get("case_id")
    }


def test_location_managers_and_customers_cannot_open_the_home(api, seeded, tenant):
    cfg = seeded[tenant.name]
    for user in (u for u in cfg.users if u.role in ("location_manager", "customer")):
        resp = api.get(URL, headers=login(api, cfg.slug, user.email))
        assert resp.status_code == 403, user.email
        assert "needs_you" not in resp.text


def test_franchisee_sees_only_own_outlets_totals_included(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    franchisees = [u for u in cfg.users if u.role == "franchisee_owner"]
    if not franchisees:
        pytest.skip("this tenant has no franchisee_owner")
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as s:
        names = dict(s.execute(select(Location.id, Location.name)).all())
    for user in franchisees:
        headers = login(api, cfg.slug, user.email)
        own = set(api.get("/me", headers=headers).json()["location_ids"])
        day = _at_history_end(api, cfg)
        body = api.get(URL, headers=headers).json()
        y = body["yesterday"]
        if y["group_by"] == "location":
            assert {g["id"] for g in y["groups"]} == own
        with tenant_session(tid, app_engine) as s:
            orders = s.execute(
                text(
                    "SELECT count(*) FROM transactions WHERE status <> 'cancelled' "
                    "AND location_id = ANY(CAST(:locs AS uuid[])) "
                    "AND (placed_at AT TIME ZONE :tz)::date = :day"
                ),
                {"locs": sorted(own), "tz": y["timezone"], "day": day},
            ).scalar_one()
        assert y["total"]["orders"]["actual"] == orders
        own_names = {names[uuid.UUID(x)] for x in own}
        for item in body["needs_you"]["items"]:
            assert item["kind"] != "privacy_request"  # the privacy queue is HQ-only
            if item.get("location_name") is not None:
                assert item["location_name"] in own_names, item


def test_another_tenants_records_never_appear_and_stay_404(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    others = [c for name, c in seeded_history.items() if name != tenant.name]
    if not others:
        pytest.skip("only one tenant")
    mine_hq = next(u for u in cfg.users if u.role == "hq_owner")
    their_hq = next(u for u in others[0].users if u.role == "hq_owner")
    mine = login(api, cfg.slug, mine_hq.email)
    theirs = login(api, others[0].slug, their_hq.email)
    _at_history_end(api, cfg)
    my_body = api.get(URL, headers=mine).json()
    their_body = api.get(URL, headers=theirs).json()
    assert not _ids(my_body) & _ids(their_body)
    mine_groups = {g["id"] for g in my_body["yesterday"]["groups"]}
    assert not mine_groups & {g["id"] for g in their_body["yesterday"]["groups"]}
    for item in their_body["needs_you"]["items"]:
        if item["kind"] == "approval":
            assert api.get(f"/cases/{item['case_id']}", headers=mine).status_code == 404
        if item["kind"] == "privacy_request":
            assert api.get(f"/data-requests/{item['id']}/dry-run", headers=mine).status_code == 404
