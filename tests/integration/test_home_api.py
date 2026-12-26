# ruff: noqa: F811, F401
"""GET /home (S23.H1-H3) against the seeded history: each section, a quiet day, growth off,
grouping from settings, totals equal to database sums, deductions never zero.

Runs for every tenant folder and never names one: grouping comes from the tenant's pack
settings, scope from each user's role, and what growth shows from the tenant's flag.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import Engine, event, select, text, update

from app.api.deps import get_clock
from app.api.routes_home import NEEDS_LIMIT
from app.core.db import tenant_session
from app.core.models import Brand, FeatureFlag, Location, Signal
from app.core.settings_resolver import effective_settings
from app.core.tenancy import tenant_id_for
from tests.helpers import login
from tests.integration import home_seed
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


# Each database round trip costs ~60 ms on the hosted database, so the home page keeps a fixed
# budget: sign-in check, settings, flag, scope, the needs-you lists, the privacy queue and one
# query for every count and sum (S25). A new section must fit or raise this on purpose.
HOME_QUERY_BUDGET = 13


@pytest.mark.parametrize("role", ["hq_owner", "franchisee_owner"])
def test_home_stays_within_its_query_budget(api, seeded_history, tenant, role):
    cfg = seeded_history[tenant.name]
    hdr = _hdr(api, cfg, role)
    _at_history_end(api, cfg)
    statements: list[str] = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", count)
    try:
        resp = api.get(URL, headers=hdr)
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    assert resp.status_code == 200
    assert 0 < len(statements) <= HOME_QUERY_BUDGET, len(statements)
    # All the counts and sums arrive in one statement.
    assert sum("UNION ALL" in s for s in statements) == 1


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


def _today_as_yesterday(api):
    """Clock one day ahead, so rows written now fall on "yesterday". Set after login."""
    later = datetime.now(UTC) + timedelta(days=1)
    api.app.dependency_overrides[get_clock] = lambda: later


@pytest.fixture
def one_location(app_engine, maint_engine, seeded_history, tenant):
    """(cfg, location id) and a list the test appends Seeded records to; all removed after."""
    cfg = seeded_history[tenant.name]
    with tenant_session(tenant_id_for(cfg.slug), app_engine) as s:
        loc = s.scalars(select(Location.id).order_by(Location.slug)).first()
    made: list = []
    yield cfg, loc, made
    home_seed.cleanup(maint_engine, *made)


def test_seeded_activity_shows_with_exact_counts_and_paise(api, app_engine, one_location):
    """Real rows, compared before and after: one more order, two complaints (the status
    question is not one), one refund and one voucher in exact paise, and the pending proposal
    as an approval item that links to its case."""
    cfg, loc, made = one_location
    hq = _hdr(api, cfg, "hq_owner")
    _today_as_yesterday(api)
    before = api.get(URL, headers=hq).json()
    # Precondition, loudly: leftover pending work must not push the new item off the list.
    assert before["needs_you"]["total"] + 1 <= NEEDS_LIMIT, "clean up leftover pending work"
    seeded = home_seed.seed_location(app_engine, cfg, loc, "one")
    made.append(seeded)
    after = api.get(URL, headers=hq).json()

    def delta(path):
        a, b = after, before
        for key in path:
            a, b = a[key], b[key]
        return a - b

    t = ("yesterday", "total")
    assert delta((*t, "orders", "actual")) == 1
    assert delta((*t, "complaints", "actual")) == 2
    assert delta((*t, "refunds", "actual")) == 1
    for window in ("yesterday", "last_7_days"):
        m = ("money_lost", window)
        assert delta((*m, "refunds_count")) == 1
        assert delta((*m, "refunds_paise")) == seeded.refund_paise
        assert delta((*m, "vouchers_count")) == 1
        assert delta((*m, "vouchers_paise")) == seeded.voucher_paise
        assert delta((*m, "total_paise")) == seeded.refund_paise + seeded.voucher_paise
        assert after["money_lost"][window]["deductions"]["paise"] is None
    item = next(
        i
        for i in after["needs_you"]["items"]
        if i["kind"] == "approval" and i["id"] == str(seeded.pending_proposal_id)
    )
    assert item["case_id"] == str(seeded.pending_case_id)
    assert item["amount_paise"] == seeded.refund_paise and item["action"] == "refund"
    assert item["due_at"] and item["overdue"] is False
    # The executed proposals are decided, so they are not waiting for anyone.
    assert not any(
        i.get("case_id") == str(seeded.money_case_id) for i in after["needs_you"]["items"]
    )
    assert seeded.source in after["yesterday"]["channels"]
    only = api.get(URL, params={"channel": seeded.source}, headers=hq).json()
    assert only["yesterday"]["total"]["orders"]["actual"] == 1
    assert only["money_lost"]["yesterday"]["total_paise"] == 0  # money sits on another order


def test_a_refund_two_weeks_old_stays_out_of_the_money_windows(api, app_engine, one_location):
    """One query fetches refunds for both sections over the yesterday baseline (four weeks);
    the money windows must still keep only their own days (S25). A refund made 14 days before
    "yesterday" falls on a baseline day, inside that fetch, but in neither money window."""
    cfg, loc, made = one_location
    hq = _hdr(api, cfg, "hq_owner")
    later = datetime.now(UTC) + timedelta(days=15)  # yesterday = 14 days after today
    api.app.dependency_overrides[get_clock] = lambda: later
    before = api.get(URL, headers=hq).json()
    made.append(home_seed.seed_location(app_engine, cfg, loc, "old"))
    after = api.get(URL, headers=hq).json()
    assert after["money_lost"] == before["money_lost"]
    t = after["yesterday"]["total"]
    assert t["refunds"]["actual"] == before["yesterday"]["total"]["refunds"]["actual"]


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
        assert not on["needs_you"]["truncated"], "clean up leftover pending work"
        assert any(i["kind"] == "signal" and i["id"] == str(sid) for i in on["needs_you"]["items"])
        assert on["fix_this_week"]["state"] == "signal"
        assert on["fix_this_week"]["signal"]["id"] == str(sid)  # gt cleared every other signal
        assert on["fix_this_week"]["signal"]["findings"]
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
    with tenant_session(tid, app_engine) as s:
        loc = s.get(Signal, sid).location_id
    # The proposer must be able to act on the signal's location (as approvers() picks them).
    proposer = next(
        (
            c
            for c in (ctx_of(app_engine, tid, u.email) for u in cfg.users)
            if c.role in ("franchisee_owner", "location_manager") and c.can_see_location(loc)
        ),
        None,
    )
    if proposer is None:
        pytest.skip("no non-HQ staff user can act on this signal's location")
    cid, _ = propose_for(app_engine, tid, sid, proposer)
    api.app.dependency_overrides[get_clock] = lambda: datetime.now(UTC)
    body = api.get(URL, headers=hq).json()
    assert not body["needs_you"]["truncated"], "clean up leftover pending work"
    items = body["needs_you"]["items"]
    assert not any(i["kind"] == "signal" and i["id"] == str(sid) for i in items)
    camp_item = next(i for i in items if i["kind"] == "campaign_approval" and i["id"] == str(cid))
    assert camp_item["signal_id"] == str(sid) and camp_item["due_at"]


def test_privacy_items_come_from_the_queue_within_the_window(api, app_engine, one_location):
    cfg, loc, made = one_location
    hq = _hdr(api, cfg, "hq_owner")
    window = _settings(app_engine, cfg.slug).get("privacy_due_soon_days", 7)
    before = api.get(URL, headers=hq).json()
    assert before["needs_you"]["total"] + 1 <= NEEDS_LIMIT, "clean up leftover pending work"
    holder = home_seed.Seeded(tenant_id=tenant_id_for(cfg.slug), location_id=loc)
    made.append(holder)
    rid = home_seed.seed_privacy_request(app_engine, cfg, loc, holder)
    queue = {r["id"]: r for r in api.get("/data-requests/queue", headers=hq).json()["items"]}
    assert str(rid) in queue
    items = [
        i
        for i in api.get(URL, headers=hq).json()["needs_you"]["items"]
        if i["kind"] == "privacy_request"
    ]
    mine = next(i for i in items if i["id"] == str(rid))  # inside the window, so listed
    row = queue[str(rid)]
    assert not row["overdue"] and row["days_left"] <= window
    assert mine["days_left"] == row["days_left"] and mine["customer_ref"] == row["customer_ref"]
    for i in items:
        q = queue[i["id"]]
        assert q["overdue"] or q["days_left"] <= window  # nothing outside the window


def test_demo_label_flag_comes_from_the_server(api, seeded, tenant):
    cfg = seeded[tenant.name]
    body = api.get(URL, headers=_hdr(api, cfg, "hq_owner")).json()
    assert body["demo_data"] is True  # the test app runs with APP_ENV=test
