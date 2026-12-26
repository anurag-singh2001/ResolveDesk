"""HQ home rules (S23.H1-H3) without a database: urgency ranking, the weekday-median baseline,
counts that stay visible while comparisons say "too few to judge", the late rule taken from the
late tiers, and the settings the page reads. Runs for every tenant; never names one."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.api.routes_home import (
    _Y_CASES,
    NO_PAYOUT_DATA,
    Deductions,
    HomeResponse,
    MoneyWindow,
    NeedsItem,
    _group,
    _opened_within_week,
    _rank_key,
)
from app.core import home as rules
from app.core.eval_results import MIN_SAMPLE
from app.core.settings_resolver import resolve
from app.core.tenant_config import load_tenant
from app.core.verticals import load_pack
from app.engine.resolver import late_tier

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)


def _item(kind, *, since_h=0, due_h=None, drop=None, **extra) -> NeedsItem:
    return NeedsItem(
        kind=kind,
        id=uuid.uuid4(),
        since=NOW - timedelta(hours=since_h),
        due_at=None if due_h is None else NOW + timedelta(hours=due_h),
        drop_bp=drop,
        **extra,
    )


# --- ranking -------------------------------------------------------------------------------


def test_overdue_comes_first_then_nearest_deadline_then_undated():
    approval_later = _item("approval", since_h=1, due_h=3)
    overdue_privacy = _item("privacy_request", since_h=500, due_h=-24, overdue=True)
    campaign_soon = _item("campaign_approval", since_h=2, due_h=1)
    signal = _item("signal", since_h=400, drop=900)
    ranked = rules.rank_needs([signal, approval_later, campaign_soon, overdue_privacy], _rank_key)
    assert ranked == [overdue_privacy, campaign_soon, approval_later, signal]


def test_oldest_approval_first_when_deadlines_follow_age():
    # An approval's deadline is its decision SLA after it was proposed, so older = sooner.
    old = _item("approval", since_h=5, due_h=-1)
    new = _item("approval", since_h=1, due_h=3)
    assert rules.rank_needs([new, old], _rank_key) == [old, new]


def test_undated_signals_rank_by_size_of_drop_then_age():
    small = _item("signal", since_h=10, drop=300)
    big = _item("signal", since_h=1, drop=1200)
    big_older = _item("signal", since_h=20, drop=1200)
    assert rules.rank_needs([small, big, big_older], _rank_key) == [big_older, big, small]


def test_same_deadline_ties_break_by_age_then_kind_then_id():
    due = 2
    a = _item("approval", since_h=1, due_h=due)
    p = _item("privacy_request", since_h=1, due_h=due)
    older = _item("approval", since_h=3, due_h=due)
    ranked = rules.rank_needs([a, p, older], _rank_key)
    assert ranked[0] is older
    assert ranked[1:] == [p, a]
    assert rules.rank_needs(list(reversed(ranked)), _rank_key) == ranked  # stable for same data


def test_empty_list_ranks_to_empty():
    assert rules.rank_needs([], _rank_key) == []


# --- baseline and comparison ---------------------------------------------------------------


def test_baseline_is_the_same_weekday_over_four_weeks():
    day = date(2026, 12, 24)
    base = rules.baseline_days(day)
    assert base == [date(2026, 12, 17), date(2026, 12, 10), date(2026, 12, 3), date(2026, 11, 26)]
    assert {d.weekday() for d in base} == {day.weekday()}


@pytest.mark.parametrize(
    ("values", "tenths"),
    [([], None), ([4], 40), ([1, 9, 5], 50), ([3, 4, 10, 1], 35), ([0, 0, 0, 0], 0)],
)
def test_median_in_tenths(values, tenths):
    assert rules.median_tenths(values) == tenths


def test_low_baseline_sample_hides_usual_and_percent():
    out = rules.compare(12, [10, 10, 10, 10], MIN_SAMPLE - 1)
    assert out["state"] == "low_sample"
    assert out["label"] == rules.TOO_FEW
    assert out["usual_tenths"] is None and out["change_percent_tenths"] is None


def test_measured_comparison_is_integer_tenths():
    up = rules.compare(12, [10, 8, 12, 10], MIN_SAMPLE)
    assert up["state"] == "measured" and up["usual_tenths"] == 100
    assert up["change_percent_tenths"] == 200 and up["direction"] == "up"
    assert up["label"] == "+20% vs usual 10"
    down = rules.compare(7, [8, 9, 10, 11], 100)  # usual 9.5
    assert down["usual_tenths"] == 95 and down["direction"] == "down"
    assert down["change_percent_tenths"] == -263  # -26.3%
    assert isinstance(down["change_percent_tenths"], int)
    same = rules.compare(5, [5, 5, 5, 5], 100)
    assert same["direction"] == "same" and same["label"] == "Same as usual"


def test_usual_of_zero_never_shows_a_percent():
    out = rules.compare(3, [0, 0, 0, 0], 200)
    assert out["state"] == "measured" and out["change_percent_tenths"] is None
    assert out["direction"] == "up" and "%" not in out["label"]


def test_counts_stay_visible_while_comparisons_say_too_few():
    day = date(2026, 12, 24)
    base = rules.baseline_days(day)
    per_day = {day: {"orders": 6, "late": 2, "complaints": 1, "refunds": 1}}
    per_day |= {d: {"orders": 5} for d in base}  # 20 baseline orders: under the floor
    row = _group(None, "Small outlet", per_day, day, base, base[-1])
    assert (row.orders.actual, row.late.actual, row.complaints.actual, row.refunds.actual) == (
        6,
        2,
        1,
        1,
    )
    for c in (row.orders, row.late, row.complaints, row.refunds):
        assert c.usual.state == "low_sample" and c.usual.label == rules.TOO_FEW
    assert row.late_share.state == "low_sample" and row.late_share.percent_tenths is None
    assert row.baseline_orders == 20


def test_a_quiet_day_is_zero_not_missing():
    day = date(2026, 12, 24)
    base = rules.baseline_days(day)
    row = _group(None, "Quiet", {d: {"orders": 40} for d in base}, day, base, base[-1])
    assert row.orders.actual == 0 and row.orders.usual.state == "measured"
    assert row.late_share.state == "unknown"  # no orders yesterday: no rate, never 0%


def test_weeks_before_the_history_began_are_unknown_not_zero():
    """Two weeks of history: the two older baseline weeks have no data at all. They must not
    count as zero days (the median would halve), so the comparison says too few to judge,
    while the counts stay visible."""
    day = date(2026, 12, 24)
    base = rules.baseline_days(day)  # newest first
    first_day = base[1]  # orders exist from two weeks back only
    per_day = {day: {"orders": 50}, base[0]: {"orders": 50}, base[1]: {"orders": 50}}
    assert not rules.history_complete(base, first_day)
    row = _group(None, "New outlet", per_day, day, base, first_day)
    assert row.orders.actual == 50 and row.baseline_orders == 100  # above the floor
    assert row.orders.usual.state == "low_sample" and row.orders.usual.usual_tenths is None
    assert row.orders.usual.label == rules.TOO_FEW
    full = _group(
        None, "Old outlet", per_day | {d: {"orders": 50} for d in base}, day, base, base[-1]
    )
    assert full.orders.usual.state == "measured" and full.orders.usual.usual_tenths == 500


def test_history_is_complete_only_when_every_baseline_week_is_inside_it():
    base = rules.baseline_days(date(2026, 12, 24))
    assert rules.history_complete(base, base[-1])
    assert rules.history_complete(base, base[-1] - timedelta(days=30))
    assert not rules.history_complete(base, base[-1] + timedelta(days=1))
    assert not rules.history_complete(base, None)  # no orders ever: nothing to compare with
    assert rules.compare(5, [5, 5, 5, 5], 100, complete=False)["state"] == "low_sample"


def test_status_questions_are_not_complaints(tenant):
    pack, _ = _org_settings(tenant)
    for category in rules.NOT_COMPLAINTS:
        assert category in pack.issue_categories  # a real pack category, not a guess
    assert "<> ALL(CAST(:not_complaints AS text[]))" in _Y_CASES


def test_fix_this_week_takes_only_signals_opened_in_the_last_seven_days():
    class S:
        def __init__(self, days_ago):
            self.created_at = NOW - timedelta(days=days_ago)

    assert _opened_within_week(S(0), NOW)
    assert _opened_within_week(S(rules.FIX_WINDOW_DAYS), NOW)
    assert not _opened_within_week(S(rules.FIX_WINDOW_DAYS + 0.01), NOW)
    assert _opened_within_week(S(-1), NOW)  # stored in real time, dev clock behind it


def test_fix_this_week_window_uses_real_time_by_default():
    """The route passes no clock: a signal opened just now stays recent even when the dev
    clock has been moved weeks ahead."""
    from types import SimpleNamespace  # noqa: PLC0415

    assert _opened_within_week(SimpleNamespace(created_at=datetime.now(UTC)))
    assert not _opened_within_week(
        SimpleNamespace(created_at=datetime.now(UTC) - timedelta(days=rules.FIX_WINDOW_DAYS + 1))
    )


# --- late rule -----------------------------------------------------------------------------


def test_late_threshold_is_the_first_tier_that_earns_a_remedy():
    tiers = [
        {"min_minutes_late": 0, "remedy": "apology"},
        {"min_minutes_late": 61, "remedy": "voucher", "effective_to": "2026-09-01"},
        {"min_minutes_late": 20, "remedy": "voucher", "effective_from": "2026-09-01"},
        {"min_minutes_late": 45, "remedy": "refund_percent", "percent": 25},
    ]
    assert rules.late_threshold_minutes(tiers, date(2026, 8, 31)) == 45
    assert rules.late_threshold_minutes(tiers, date(2026, 9, 1)) == 20


def test_without_a_remedy_tier_any_delay_counts():
    assert (
        rules.late_threshold_minutes([{"min_minutes_late": 0, "remedy": "apology"}], NOW.date())
        == 1
    )
    assert rules.late_threshold_minutes([], NOW.date()) == 1


def _org_settings(tenant):
    cfg = load_tenant(tenant)
    pack = load_pack(cfg.vertical_pack)
    return pack, resolve(pack.settings, cfg.settings.org)


def test_late_threshold_agrees_with_the_resolver_for_each_tenant(tenant):
    """An order exactly at the threshold earns a remedy tier; one minute less earns at most an
    apology. So "late" on the home page is the resolver's own line."""
    _, s = _org_settings(tenant)
    tiers = s["late_delivery_tiers"]
    day = NOW.date()
    m = rules.late_threshold_minutes(tiers, day)
    assert m >= 1
    at = late_tier(tiers, m, day)
    below = late_tier(tiers, m - 1, day)
    if any(t["remedy"] != "apology" for t in tiers):
        assert at is not None and at["remedy"] != "apology"
    assert below is None or below["remedy"] == "apology"


# --- settings ------------------------------------------------------------------------------


def test_every_pack_sets_the_home_settings(tenant):
    pack, s = _org_settings(tenant)
    assert pack.settings["home_group_by"].default in rules.GROUP_BY_VALUES
    assert rules.group_by_setting(s) == pack.settings["home_group_by"].default
    assert rules.due_soon_days(s) == pack.settings["privacy_due_soon_days"].default


def test_settings_fall_back_safely():
    assert rules.group_by_setting({}) == rules.DEFAULT_GROUP_BY
    assert rules.group_by_setting({"home_group_by": "city"}) == rules.DEFAULT_GROUP_BY
    assert rules.group_by_setting({"home_group_by": "brand"}) == "brand"
    for bad in (None, True, -1, rules.MAX_DUE_SOON_DAYS + 1, "7"):
        assert rules.due_soon_days({"privacy_due_soon_days": bad}) == rules.DEFAULT_DUE_SOON_DAYS
    assert rules.due_soon_days({"privacy_due_soon_days": 3}) == 3


# --- response shape ------------------------------------------------------------------------


def test_deductions_are_unknown_never_zero():
    d = Deductions()
    assert d.state == "unknown" and d.paise is None and d.label == NO_PAYOUT_DATA
    w = MoneyWindow(
        start=NOW.date(),
        end=NOW.date(),
        refunds_count=1,
        refunds_paise=34900,
        vouchers_count=1,
        vouchers_paise=10000,
        total_paise=44900,
        deductions=d,
    )
    assert w.model_dump()["deductions"]["paise"] is None


def test_money_fields_are_integers():
    for name, field in MoneyWindow.model_fields.items():
        if name.endswith("_paise"):
            assert field.annotation is int, name
    assert NeedsItem.model_fields["amount_paise"].annotation == int | None


def test_response_has_the_four_sections():
    assert {"needs_you", "yesterday", "money_lost", "fix_this_week"} <= set(
        HomeResponse.model_fields
    )
