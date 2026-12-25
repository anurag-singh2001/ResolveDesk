# ruff: noqa: F811, F401
"""GET /home (S23.H1-H3) against the seeded history: each section, a quiet day, growth off,
grouping from settings, totals equal to database sums, deductions never zero.

Runs for every tenant folder and never names one: grouping comes from the tenant's pack
settings, scope from each user's role, and what growth shows from the tenant's flag.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text, update

from app.api.deps import get_clock
from app.core.db import tenant_session
from app.core.models import Brand, FeatureFlag, Location
from app.core.settings_resolver import effective_settings
from app.core.tenancy import tenant_id_for
from tests.helpers import login
from tests.integration.test_growth import ctx_of, gt, make_signal, propose_for

URL = "/home"
COUNTS = ("orders", "late", "complaints", "refunds")
SECTIONS = ("needs_you", "yesterday", "money_lost", "fix_this_week")


def _users(cfg, role):
    return [u for u in cfg.users if u.role == role]


def _hdr(api, cfg, role):
    users = _users(cfg, role)
    if not users:
        pytest.skip(f"this tenant has no {role}")
    return login(api, cfg.slug, users[0].email)


def _at_history_end(api, cfg):
    """Clock just after the seeded history, so "yesterday" is its last day. Set after login:
    tokens are stamped in real time."""
    end = cfg.simulation.end_date + timedelta(days=1)
    api.app.dependency_overrides[get_clock] = lambda: datetime.combine(end, time(9), UTC)
    return cfg.simulation.end_date


@pytest.fixture(autouse=True)
def _reset_clock(api):
    yield
    api.app.dependency_overrides.pop(get_clock, None)


def _settings(app_engine, slug):
    with tenant_session(tenant_id_for(slug), app_engine) as s:
        return effective_settings(s)


def _db_orders(app_engine, slug, day, location_ids, tz):
    with tenant_session(tenant_id_for(slug), app_engine) as s:
        return s.execute(
            text(
                "SELECT count(*) FROM transactions WHERE status <> 'cancelled' "
                "AND location_id = ANY(CAST(:locs AS uuid[])) "
                "AND (placed_at AT TIME ZONE :tz)::date = :day"
            ),
            {"locs": [str(x) for x in location_ids], "tz": tz, "day": day},
        ).scalar_one()


def _db_refunds(app_engine, slug, first, last, location_ids, tz):
    with tenant_session(tenant_id_for(slug), app_engine) as s:
        return tuple(
            s.execute(
                text(
                    "SELECT count(*), COALESCE(sum(r.amount_paise), 0) FROM refund_operations r "
                    "JOIN transactions t ON t.id = r.transaction_id "
                    "WHERE r.status = 'succeeded' AND t.location_id = ANY(CAST(:locs AS uuid[])) "
                    "AND (r.updated_at AT TIME ZONE :tz)::date BETWEEN :a AND :b"
                ),
                {"locs": [str(x) for x in location_ids], "tz": tz, "a": first, "b": last},
            ).one()
        )


def test_needs_a_token(api):
    assert api.get(URL).status_code == 401


def test_only_hq_and_franchisee_owners_open_the_home(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    for role, want in (
        ("hq_owner", 200),
        ("franchisee_owner", 200),
        ("location_manager", 403),
        ("customer", 403),
    ):
        for user in _users(cfg, role)[:1]:
            resp = api.get(URL, headers=login(api, cfg.slug, user.email))
            assert resp.status_code == want, (role, resp.text)


def test_four_sections_with_integer_counts_and_paise(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    day = _at_history_end(api, cfg)
    body = api.get(URL, headers=hq).json()
    assert set(SECTIONS) <= set(body)
    y = body["yesterday"]
    assert y["date"] == day.isoformat()
    assert len(y["baseline_days"]) == 4
    assert all(date.fromisoformat(d).weekday() == day.weekday() for d in y["baseline_days"])
    assert y["total"]["orders"]["actual"] > 0  # the seeded history is visible
    for g in [*y["groups"], y["total"]]:
        for key in COUNTS:
            assert type(g[key]["actual"]) is int and g[key]["actual"] >= 0
            if g["baseline_orders"] < y["min_sample"]:
                assert g[key]["usual"]["state"] == "low_sample"
                assert g[key]["usual"]["change_percent_tenths"] is None
    for window in ("yesterday", "last_7_days"):
        m = body["money_lost"][window]
        for key in ("refunds_paise", "vouchers_paise", "total_paise"):
            assert type(m[key]) is int and m[key] >= 0
        assert m["total_paise"] == m["refunds_paise"] + m["vouchers_paise"]
        assert m["deductions"] == {"state": "unknown", "paise": None, "label": "No payout data yet"}


def test_grouping_follows_the_setting(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    _at_history_end(api, cfg)
    want = _settings(app_engine, cfg.slug).get("home_group_by", "location")
    y = api.get(URL, headers=hq).json()["yesterday"]
    assert y["group_by"] == want
    with tenant_session(tenant_id_for(cfg.slug), app_engine) as s:
        model = Brand if want == "brand" else Location
        ids = {str(x) for x in s.scalars(select(model.id))}
    assert {g["id"] for g in y["groups"]} == ids


def test_totals_equal_the_groups_and_the_database(api, app_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    day = _at_history_end(api, cfg)
    body = api.get(URL, headers=hq).json()
    y = body["yesterday"]
    for key in COUNTS:
        assert y["total"][key]["actual"] == sum(g[key]["actual"] for g in y["groups"]), key
    with tenant_session(tenant_id_for(cfg.slug), app_engine) as s:
        locs = list(s.scalars(select(Location.id)))
    tz = y["timezone"]
    assert y["total"]["orders"]["actual"] == _db_orders(app_engine, cfg.slug, day, locs, tz)
    week = body["money_lost"]["last_7_days"]
    n, paise = _db_refunds(app_engine, cfg.slug, day - timedelta(days=6), day, locs, tz)
    assert (week["refunds_count"], week["refunds_paise"]) == (n, int(paise))


def test_channel_filter_narrows_and_bad_values_are_422(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    _at_history_end(api, cfg)
    whole = api.get(URL, headers=hq).json()["yesterday"]
    assert whole["channels"]
    parts = 0
    for channel in whole["channels"]:
        one = api.get(URL, params={"channel": channel}, headers=hq).json()["yesterday"]
        assert one["channel"] == channel and one["channels"] == whole["channels"]
        parts += one["total"]["orders"]["actual"]
    assert parts == whole["total"]["orders"]["actual"]
    unknown = api.get(URL, params={"channel": "no_such_source"}, headers=hq).json()
    assert unknown["yesterday"]["total"]["orders"]["actual"] == 0
    for bad in ("DROP TABLE", "x" * 40, "a-b"):
        assert api.get(URL, params={"channel": bad}, headers=hq).status_code == 422


def test_a_quiet_day_invents_no_work(api, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    api.app.dependency_overrides[get_clock] = lambda: datetime(2000, 1, 8, 9, tzinfo=UTC)
    body = api.get(URL, headers=hq).json()
    y = body["yesterday"]
    for g in [*y["groups"], y["total"]]:
        for key in COUNTS:
            assert g[key]["actual"] == 0
            assert g[key]["usual"]["state"] == "low_sample"
        assert g["late_share"]["state"] == "unknown"
    for window in ("yesterday", "last_7_days"):
        assert body["money_lost"][window]["total_paise"] == 0
        assert body["money_lost"][window]["deductions"]["paise"] is None
    # Every listed item is a real record of its kind, never a placeholder.
    approvals = {a["proposal_id"] for a in api.get("/approvals", headers=hq).json()}
    privacy = {r["id"] for r in api.get("/data-requests/queue", headers=hq).json()["items"]}
    for item in body["needs_you"]["items"]:
        if item["kind"] == "approval":
            assert item["id"] in approvals
        elif item["kind"] == "privacy_request":
            assert item["id"] in privacy
    assert body["needs_you"]["total"] >= len(body["needs_you"]["items"])


def test_growth_items_follow_the_flag(api, app_engine, maint_engine, gt):
    cfg, tid, as_of = gt
    hq = _hdr(api, cfg, "hq_owner")
    if cfg.feature_flags.get("growth"):
        sid = make_signal(app_engine, tid, as_of)
        api.app.dependency_overrides[get_clock] = lambda: as_of
        on = api.get(URL, headers=hq).json()
        kinds = {i["kind"]: i for i in on["needs_you"]["items"]}
        assert "signal" in kinds
        assert on["fix_this_week"]["state"] == "signal"
        assert on["fix_this_week"]["signal"]["findings"]
        assert any(i["id"] == str(sid) for i in on["needs_you"]["items"])
        with tenant_session(tid, maint_engine) as s:
            s.execute(update(FeatureFlag).where(FeatureFlag.key == "growth").values(enabled=False))
        try:
            off = api.get(URL, headers=hq).json()
        finally:
            with tenant_session(tid, maint_engine) as s:
                s.execute(
                    update(FeatureFlag).where(FeatureFlag.key == "growth").values(enabled=True)
                )
    else:
        api.app.dependency_overrides[get_clock] = lambda: as_of
        off = api.get(URL, headers=hq).json()
    assert off["growth_enabled"] is False
    assert off["fix_this_week"] == {"state": "module_off", "signal": None}
    assert not {i["kind"] for i in off["needs_you"]["items"]} & {"signal", "campaign_approval"}


def test_a_picked_up_signal_leaves_the_list_and_its_campaign_waits_for_approval(
    api, app_engine, gt
):
    cfg, tid, as_of = gt
    if not cfg.feature_flags.get("growth"):
        pytest.skip("growth is off for this tenant")
    hq_user = _users(cfg, "hq_owner")[0]
    hq = login(api, cfg.slug, hq_user.email)
    sid = make_signal(app_engine, tid, as_of)
    proposer = next(
        (
            ctx_of(app_engine, tid, u.email)
            for u in cfg.users
            if u.role in ("franchisee_owner", "location_manager")
        ),
        None,
    )
    if proposer is None:
        pytest.skip("tenant has no second staff user to propose")
    cid, _ = propose_for(app_engine, tid, sid, proposer)
    api.app.dependency_overrides[get_clock] = lambda: datetime.now(UTC)
    items = api.get(URL, headers=hq).json()["needs_you"]["items"]
    assert not any(i["kind"] == "signal" and i["id"] == str(sid) for i in items)
    camp_item = next(i for i in items if i["kind"] == "campaign_approval" and i["id"] == str(cid))
    assert camp_item["signal_id"] == str(sid) and camp_item["due_at"]


def test_privacy_items_come_from_the_queue_within_the_window(api, app_engine, seeded, tenant):
    cfg = seeded[tenant.name]
    hq = _hdr(api, cfg, "hq_owner")
    window = _settings(app_engine, cfg.slug).get("privacy_due_soon_days", 7)
    queue = {r["id"]: r for r in api.get("/data-requests/queue", headers=hq).json()["items"]}
    items = [
        i
        for i in api.get(URL, headers=hq).json()["needs_you"]["items"]
        if i["kind"] == "privacy_request"
    ]
    for i in items:
        row = queue[i["id"]]
        assert row["overdue"] or row["days_left"] <= window
        assert i["days_left"] == row["days_left"] and i["customer_ref"] == row["customer_ref"]
    listed = {i["id"] for i in items}
    for rid, row in queue.items():
        if row["overdue"] or row["days_left"] <= window:
            assert rid in listed or len(items) == 0  # the list is capped, never padded


def test_demo_label_flag_comes_from_the_server(api, seeded, tenant):
    cfg = seeded[tenant.name]
    body = api.get(URL, headers=_hdr(api, cfg, "hq_owner")).json()
    assert body["demo_data"] is True  # the test app runs with APP_ENV=test
