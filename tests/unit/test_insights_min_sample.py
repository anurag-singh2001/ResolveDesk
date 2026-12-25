"""/insights/outlets rows carry the server's sample floor (S22), the same constant /metrics uses."""

import uuid

from app.api.routes_insights import MetricsResponse, OutletInsight
from app.core.eval_results import MIN_SAMPLE


def _row(**extra) -> OutletInsight:
    return OutletInsight(
        location_id=uuid.uuid4(),
        name="Outlet",
        cases_opened=0,
        refunds_confirmed_count=0,
        refunds_confirmed_paise=0,
        vouchers_issued_count=0,
        vouchers_issued_paise=0,
        median_decision_minutes=None,
        orders=0,
        repeat_rate_bp=None,
        **extra,
    )


def test_outlet_row_defaults_to_the_shared_floor():
    assert _row().min_sample == MIN_SAMPLE
    assert _row().model_dump()["min_sample"] == MIN_SAMPLE


def test_outlet_floor_is_an_integer_field_like_the_metrics_one():
    assert OutletInsight.model_fields["min_sample"].annotation is int
    assert MetricsResponse.model_fields["min_sample"].annotation is int
