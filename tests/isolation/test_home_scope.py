"""Isolation for the HQ home (S23.H1-H3), on real rows: a franchisee sees only their own
outlets in every section, totals included; HQ sees all of its own tenant; another tenant never
appears and its records stay 404; location managers and customers cannot open the home.

The simulator makes orders only, so the test seeds cases, a pending proposal, a confirmed refund
and voucher and a privacy request (tests/integration/home_seed.py) at an own outlet, a foreign
outlet and in another tenant. Never names a tenant: scope comes from roles and memberships.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.api.deps import get_clock
from app.api.routes_home import NEEDS_LIMIT
from app.core.db import tenant_session
from app.core.models import Location, User
from app.core.tenancy import load_context, tenant_id_for
from tests.helpers import login
from tests.integration import home_seed

pytestmark = pytest.mark.isolation

URL = "/home"


@pytest.fixture(autouse=True)
def _reset_clock(api):
    yield
    api.app.dependency_overrides.pop(get_clock, None)


def _today_as_yesterday(api):
    later = datetime.now(UTC) + timedelta(days=1)
    api.app.dependency_overrides[get_clock] = lambda: later


def _ids(body):
    items = body["needs_you"]["items"]
    return {i["id"] for i in items} | {i["case_id"] for i in items if i.get("case_id")}


def _money(body):
    w = body["money_lost"]["yesterday"]
    return (w["refunds_count"], w["refunds_paise"], w["vouchers_count"], w["vouchers_paise"])


def _counts(body):
    t = body["yesterday"]["total"]
    return {k: t[k]["actual"] for k in ("orders", "complaints", "refunds")}


def _minus(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def test_location_managers_and_customers_cannot_open_the_home(api, seeded, tenant):
    cfg = seeded[tenant.name]
    for user in (u for u in cfg.users if u.role in ("location_manager", "customer")):
        resp = api.get(URL, headers=login(api, cfg.slug, user.email))
        assert resp.status_code == 403, user.email
        assert "needs_you" not in resp.text


@pytest.fixture
def scoped_activity(app_engine, maint_engine, seeded_history, tenant):
    """A franchisee of this tenant, with activity seeded at one of their outlets, at an outlet
    outside their scope, and at an outlet of another tenant. Everything is removed after."""
    cfg = seeded_history[tenant.name]
    tid = tenant_id_for(cfg.slug)
    franchisee = next((u for u in cfg.users if u.role == "franchisee_owner"), None)
    if franchisee is None:
        pytest.skip("this tenant has no franchisee_owner")
    others = [c for name, c in seeded_history.items() if name != tenant.name]
    if not others:
        pytest.skip("only one tenant")
    with tenant_session(tid, app_engine) as s:
        ctx = load_context(s, tid, s.scalar(select(User.id).where(User.email == franchisee.email)))
        locations = list(s.scalars(select(Location.id).order_by(Location.slug)))
    own = sorted(ctx.location_ids)[0]
    foreign = next((loc for loc in locations if loc not in ctx.location_ids), None)
    if foreign is None:
        pytest.skip("the franchisee can see every outlet, so there is no foreign one")
    other = others[0]
    with tenant_session(tenant_id_for(other.slug), app_engine) as s:
        other_loc = s.scalars(select(Location.id).order_by(Location.slug)).first()
    made: list = []
    yield {
        "cfg": cfg,
        "franchisee": franchisee.email,
        "other": other,
        "own": own,
        "foreign": foreign,
        "other_loc": other_loc,
        "made": made,
        "brands": ctx.brand_ids,
    }
    home_seed.cleanup(maint_engine, *made)


def test_every_section_follows_scope_on_real_rows(api, app_engine, scoped_activity):
    a = scoped_activity
    cfg, other = a["cfg"], a["other"]
    fr = login(api, cfg.slug, a["franchisee"])
    hq = login(api, cfg.slug, next(u.email for u in cfg.users if u.role == "hq_owner"))
    other_hq = login(api, other.slug, next(u.email for u in other.users if u.role == "hq_owner"))
    _today_as_yesterday(api)
    before = {k: api.get(URL, headers=h).json() for k, h in (("fr", fr), ("hq", hq))}
    for body in before.values():
        assert body["needs_you"]["total"] + 2 <= NEEDS_LIMIT, "clean up leftover pending work"

    own = home_seed.seed_location(app_engine, cfg, a["own"], "own", a["brands"])
    a["made"].append(own)
    foreign = home_seed.seed_location(app_engine, cfg, a["foreign"], "foreign")
    a["made"].append(foreign)
    request = home_seed.seed_privacy_request(app_engine, cfg, a["own"], own)
    theirs = home_seed.seed_location(app_engine, other, a["other_loc"], "other")
    a["made"].append(theirs)

    fr_after = api.get(URL, headers=fr).json()
    hq_after = api.get(URL, headers=hq).json()
    one = (1, own.refund_paise, 1, own.voucher_paise)
    both = (
        2,
        own.refund_paise + foreign.refund_paise,
        2,
        own.voucher_paise + foreign.voucher_paise,
    )

    # Franchisee: own outlet only, in needs-you, yesterday's totals, money and channels.
    fr_ids = _ids(fr_after)
    assert str(own.pending_proposal_id) in fr_ids
    assert str(foreign.pending_proposal_id) not in fr_ids
    assert str(foreign.pending_case_id) not in fr_ids
    assert str(request) not in fr_ids  # the privacy queue is HQ-only
    assert all(i["kind"] != "privacy_request" for i in fr_after["needs_you"]["items"])
    assert _minus(_money(fr_after), _money(before["fr"])) == one
    fr_delta = {k: v - _counts(before["fr"])[k] for k, v in _counts(fr_after).items()}
    assert fr_delta == {"orders": 1, "complaints": 2, "refunds": 1}
    assert own.source in fr_after["yesterday"]["channels"]
    assert foreign.source not in fr_after["yesterday"]["channels"]
    foreign_only = api.get(URL, params={"channel": foreign.source}, headers=fr).json()
    assert foreign_only["yesterday"]["total"]["orders"]["actual"] == 0

    # HQ: both outlets of its own tenant, and the privacy request.
    hq_ids = _ids(hq_after)
    assert {str(own.pending_proposal_id), str(foreign.pending_proposal_id), str(request)} <= hq_ids
    assert _minus(_money(hq_after), _money(before["hq"])) == both
    hq_delta = {k: v - _counts(before["hq"])[k] for k, v in _counts(hq_after).items()}
    assert hq_delta == {"orders": 2, "complaints": 4, "refunds": 2}
    assert {own.source, foreign.source} <= set(hq_after["yesterday"]["channels"])

    # The other tenant never appears, and its records are 404 here.
    for body in (fr_after, hq_after):
        assert str(theirs.pending_proposal_id) not in _ids(body)
        assert str(theirs.pending_case_id) not in _ids(body)
        assert theirs.source not in body["yesterday"]["channels"]
    assert api.get(f"/cases/{theirs.pending_case_id}", headers=hq).status_code == 404
    assert api.get(f"/cases/{theirs.pending_case_id}", headers=fr).status_code == 404
    # ...and this tenant's never appear there.
    other_after = api.get(URL, headers=other_hq).json()
    assert str(theirs.pending_proposal_id) in _ids(other_after)
    for x in (own, foreign):
        assert str(x.pending_proposal_id) not in _ids(other_after)
        assert x.source not in other_after["yesterday"]["channels"]
    assert str(request) not in _ids(other_after)
    assert api.get(f"/data-requests/{request}/dry-run", headers=other_hq).status_code == 404


def test_franchisee_groups_are_only_their_outlets(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    for user in (u for u in cfg.users if u.role == "franchisee_owner"):
        headers = login(api, cfg.slug, user.email)
        own = set(api.get("/me", headers=headers).json()["location_ids"])
        y = api.get(URL, headers=headers).json()["yesterday"]
        if y["group_by"] == "location":
            assert {g["id"] for g in y["groups"]} == own
        for g in y["groups"]:
            uuid.UUID(g["id"])  # real ids, never a placeholder row
