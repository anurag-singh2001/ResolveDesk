"""scripts/seed_recent_activity.py against the TEST database: additive and idempotent.

Runs the refresh twice with one fixed clock. The second run must insert 0 rows, and no row that
existed before the first run may change. The tenant's history is reloaded afterwards, so later
tests in the session see the usual seeded rows (orders dated today would move data_as_of).
"""

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.core.db import tenant_session
from app.core.models import Fulfilment, LineItem, Payment, Transaction
from app.core.tenancy import tenant_id_for
from app.core.verticals import load_pack
from scripts import seed_recent_activity as sra
from simulator.load import load_history
from tests.helpers import HISTORY_SCALE, login

TABLES = (Transaction, LineItem, Payment, Fulfilment)


def _snapshot(engine, slug) -> dict[str, dict]:
    """Every commerce row of the tenant, id -> all columns."""
    out = {}
    with tenant_session(tenant_id_for(slug), engine) as s:
        for model in TABLES:
            cols = [c.key for c in model.__table__.columns]
            out[model.__tablename__] = {
                row.id: tuple(getattr(row, c) for c in cols) for row in s.scalars(select(model))
            }
    return out


@pytest.fixture
def fresh_history(app_engine, maint_engine, seeded_history, tenant):
    cfg = seeded_history[tenant.name]
    pack = load_pack(cfg.vertical_pack)
    load_history(maint_engine, cfg, pack, scale=HISTORY_SCALE)
    yield cfg, pack
    load_history(maint_engine, cfg, pack, scale=HISTORY_SCALE)


def test_refresh_twice_adds_once_and_never_changes_existing_rows(app_engine, fresh_history):
    cfg, pack = fresh_history
    # One fixed clock, late in a day well after the history ends: with the fixed seed the windows
    # are deterministic and hold whole days, so the second run has nothing new to add.
    day = cfg.simulation.end_date + timedelta(days=10)
    now = datetime.combine(day, time(16, 30), tzinfo=UTC)  # 22:00 India time
    before = _snapshot(app_engine, cfg.slug)

    first = sra.refresh_recent(app_engine, cfg, pack, 42, now)
    first_agg = sra.refresh_aggregator(app_engine, cfg, pack, now)
    middle = _snapshot(app_engine, cfg.slug)
    second = sra.refresh_recent(app_engine, cfg, pack, 42, now)
    second_agg = sra.refresh_aggregator(app_engine, cfg, pack, now)
    after = _snapshot(app_engine, cfg.slug)

    assert len(middle["transactions"]) > len(before["transactions"]), (first, first_agg)
    assert after == middle, (second, second_agg)  # the second run inserted 0 rows
    assert "up to date" in second or "+0" in second
    assert "0 added" in second_agg or "skipped" in second_agg
    for table, rows in before.items():  # additive: every earlier row is still there, unchanged
        assert {k: after[table][k] for k in rows} == rows


def test_delivery_app_orders_show_their_channel(api, app_engine, fresh_history):
    cfg, pack = fresh_history
    now = datetime.now(UTC)
    sra.refresh_aggregator(app_engine, cfg, pack, now)
    customer = next(u for u in cfg.users if u.role == "customer")
    orders = api.get("/orders?limit=200", headers=login(api, cfg.slug, customer.email)).json()
    planted = [o for o in orders if o["external_ref"].startswith(sra.AGG_PREFIX)]
    if not planted:
        pytest.skip("this tenant configures no delivery-app source")
    assert all(o["via_delivery_app"] for o in planted)
    own = [o for o in orders if not o["external_ref"].startswith(sra.AGG_PREFIX)]
    assert own and not any(o["via_delivery_app"] for o in own)
    detail = api.get(f"/orders/{planted[0]['id']}", headers=login(api, cfg.slug, customer.email))
    assert detail.json()["source"] == planted[0]["source"]
    assert detail.json()["via_delivery_app"] is True
