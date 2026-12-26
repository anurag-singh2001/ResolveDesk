"""Remedy spend as a share of revenue, and window summaries for the ops view (S22).

Integer paise in, integer tenths of a percent out; no floats, and "no revenue" is never 0%.
"""

from datetime import date

import pytest

from app.api.routes_insights import MetricPoint, summarise
from app.core.eval_results import MIN_SAMPLE
from app.core.money import format_tenths_percent, share_tenths


@pytest.mark.parametrize(
    ("part", "whole", "tenths"),
    [
        (0, 100_00, 0),
        (2_30, 100_00, 23),  # 2.3%
        (1, 3, 333),  # 33.33% -> 33.3%
        (2, 3, 667),  # 66.67% -> 66.7%, rounded half up
        (1, 2000, 1),  # exactly 0.05% -> 0.1%, half rounds up
        (1, 2001, 0),  # just under half a tenth rounds down
        (100_00, 100_00, 1000),
        (150_00, 100_00, 1500),  # spend can exceed revenue in a window; shown, not clamped
        (123_456_789_00, 987_654_321_00, 125),  # large sums stay exact
    ],
)
def test_share_tenths_rounds_half_up_with_integers(part, whole, tenths):
    got = share_tenths(part, whole)
    assert got == tenths
    assert type(got) is int


def test_no_revenue_is_none_not_zero():
    assert share_tenths(0, 0) is None
    assert share_tenths(5_00, 0) is None


@pytest.mark.parametrize("bad", [1.5, "100", None, True, -1])
def test_share_tenths_rejects_non_paise(bad):
    with pytest.raises((TypeError, ValueError)):
        share_tenths(bad, 100)
    with pytest.raises((TypeError, ValueError)):
        share_tenths(100, bad)


@pytest.mark.parametrize(("tenths", "text"), [(0, "0.0%"), (23, "2.3%"), (1000, "100.0%")])
def test_format_tenths_percent(tenths, text):
    assert format_tenths_percent(tenths) == text


@pytest.mark.parametrize("bad", [-1, 2.5, "3"])
def test_format_tenths_percent_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        format_tenths_percent(bad)


def _point(day, **kw):
    base = dict(
        bucket_start=date(2026, 1, day),
        cases_opened=0,
        cases_by_category={},
        refunds_count=0,
        refunds_paise=0,
        vouchers_count=0,
        vouchers_paise=0,
        remedy_spend_paise=0,
        decisions=0,
        median_decision_minutes=None,
        sla_met_bp=None,
        orders=0,
        repeat_orders=0,
        repeat_rate_bp=None,
        revenue_paise=0,
        aov_paise=None,
        ai_decided=0,
        ai_overridden=0,
        ai_accuracy_bp=None,
    )
    base.update(kw)
    return MetricPoint(**base)


def test_empty_window_has_no_percentages():
    s = summarise([_point(1), _point(2)], sla_met=0)
    assert s.orders == 0 and s.revenue_paise == 0 and s.cases_by_category == {}
    assert s.remedy_share_tenths is None and s.remedy_share_label is None
    for m in (s.ai_accuracy, s.sla_met, s.repeat_rate):
        assert m.state == "unknown" and m.percent_tenths is None


def test_summary_sums_integers_and_recomputes_rates():
    pts = [
        _point(
            1,
            cases_opened=3,
            cases_by_category={"late": 2, "missing": 1},
            orders=20,
            repeat_orders=5,
            revenue_paise=40_000_00,
            remedy_spend_paise=500_00,
            decisions=10,
            ai_decided=20,
            ai_overridden=2,
        ),
        _point(
            2,
            cases_opened=2,
            cases_by_category={"late": 2},
            orders=20,
            repeat_orders=5,
            revenue_paise=60_000_00,
            remedy_spend_paise=1_800_00,
            decisions=10,
            ai_decided=20,
            ai_overridden=2,
        ),
    ]
    s = summarise(pts, sla_met=15)
    assert s.cases_opened == 5 and s.cases_by_category == {"late": 4, "missing": 1}
    assert s.revenue_paise == 100_000_00 and s.remedy_spend_paise == 2_300_00
    assert s.remedy_share_tenths == 23 and s.remedy_share_label == "2.3%"
    assert s.ai_accuracy.state == "measured"
    assert (s.ai_accuracy.numerator, s.ai_accuracy.denominator) == (36, 40)
    assert s.ai_accuracy.percent_tenths == 900
    assert s.repeat_rate.state == "measured" and s.repeat_rate.denominator == 40
    # 20 decisions is under the sample floor: a count, never a percentage.
    assert s.sla_met.state == "low_sample"
    assert s.sla_met.denominator == 20 and s.sla_met.percent_tenths is None


def test_sample_floor_matches_the_quality_view():
    under = summarise([_point(1, ai_decided=MIN_SAMPLE - 1)], sla_met=0)
    at = summarise([_point(1, ai_decided=MIN_SAMPLE)], sla_met=0)
    assert under.ai_accuracy.state == "low_sample" and under.ai_accuracy.percent_tenths is None
    assert at.ai_accuracy.state == "measured" and at.ai_accuracy.percent_tenths == 1000
