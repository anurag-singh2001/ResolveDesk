"""Synthetic missing-item fixture orders: pure row building and the dev-only guard."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from scripts import seed_missing_item_orders as seed

TENANT = uuid.UUID("00000000-0000-4000-8000-000000000001")
NOW = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)
TEMPLATE = SimpleNamespace(
    customer_id=uuid.uuid4(), brand_id=uuid.uuid4(), location_id=uuid.uuid4(), source="app"
)
LINES = [
    seed.Line("a", "Cheap", 2, 14_900),
    seed.Line("b", "Priciest", 1, 42_900),
    seed.Line("c", "Mid", 1, 29_900),
]


@pytest.mark.parametrize("env", ["prod", "test", "", "staging"])
def test_refuses_outside_dev(env):
    assert seed.refusal(env) is not None


def test_allows_dev():
    assert seed.refusal("dev") is None


def test_priciest_line_is_one_unit_short_and_others_complete():
    planned = seed.short_lines(LINES)
    assert [f for _, f in planned] == [2, 0, 1]


def test_short_line_never_goes_negative_and_ties_pick_first():
    planned = seed.short_lines([seed.Line("x", "X", 2, 100), seed.Line("y", "Y", 1, 100)])
    assert [f for _, f in planned] == [1, 1]


def test_empty_template_is_rejected():
    with pytest.raises(ValueError):
        seed.short_lines([])


def test_rows_are_integer_paise_and_consistent():
    rows = seed.order_rows(TENANT, 1, TEMPLATE, LINES, "delivery", NOW)
    order = rows["transactions"][0]
    total = sum(li["total_paise"] for li in rows["line_items"])
    assert order["total_paise"] == total == rows["payments"][0]["amount_paise"]
    assert all(isinstance(li["total_paise"], int) for li in rows["line_items"])
    assert order["external_ref"] == "DMISS-001"
    assert order["customer_id"] == TEMPLATE.customer_id
    assert any(li["quantity_fulfilled"] < li["quantity"] for li in rows["line_items"])
    assert rows["fulfilments"][0]["completed_at"] <= rows["fulfilments"][0]["promised_at"]


def test_ids_are_stable_per_tenant_and_number():
    a = seed.order_rows(TENANT, 1, TEMPLATE, LINES, "delivery", NOW)
    b = seed.order_rows(TENANT, 1, TEMPLATE, LINES, "delivery", NOW)
    c = seed.order_rows(TENANT, 2, TEMPLATE, LINES, "delivery", NOW)
    other = seed.order_rows(uuid.uuid4(), 1, TEMPLATE, LINES, "delivery", NOW)
    first = a["transactions"][0]["id"]
    assert first == b["transactions"][0]["id"]
    assert first != c["transactions"][0]["id"]
    assert first != other["transactions"][0]["id"]
