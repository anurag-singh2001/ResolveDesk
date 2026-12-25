"""scripts/seed_recent_activity.py and the simulator Extension, in memory (no database)."""

import math
import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.tenant_config import load_tenant, tenant_dirs
from app.core.verticals import load_pack
from app.engine.eligibility import is_aggregator_order
from scripts import seed_recent_activity as sra
from scripts.seed_missing_item_orders import Line
from simulator.generate import LOCAL_TZ, Refs, generate
from simulator.metrics import observed_rate, signal_reading

ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 25)  # fixed: the data must never depend on the day the test runs
NOW = datetime.combine(TODAY, time(15, 30), LOCAL_TZ).astimezone(UTC)


def _refs(cfg) -> Refs:
    tid = uuid.uuid5(uuid.NAMESPACE_URL, cfg.slug)
    return Refs(
        tenant_id=tid,
        brand_ids={b.slug: uuid.uuid5(tid, b.slug) for b in cfg.brands},
        location_ids={loc.slug: uuid.uuid5(tid, loc.slug) for loc in cfg.locations},
        user_ids={u.email: uuid.uuid5(tid, u.email) for u in cfg.users},
    )


def _existing(history, refs) -> list[sra.ExistingCustomer]:
    """What the script reads from the database, built from an in-memory seeded history."""
    slug_of = {v: k for k, v in refs.location_ids.items()}
    ordered: dict = {}
    for t in history.transactions:
        ordered.setdefault(t["customer_id"], set()).add(slug_of[t["location_id"]])
    return [
        sra.ExistingCustomer(
            id=c["id"],
            home=slug_of[c["home_location_id"]],
            demo=c["user_id"] is not None,
            ordered_at=frozenset(ordered.get(c["id"], set())),
        )
        for c in sorted(history.customers, key=lambda c: (c["external_ref"], c["id"]))
    ]


@cache
def _base(folder_name: str, scale: float):
    cfg = load_tenant(next(p for p in tenant_dirs() if p.name == folder_name))
    refs = _refs(cfg)
    return cfg, refs, generate(cfg, load_pack(cfg.vertical_pack), refs, scale=scale)


def _extend(folder_name: str, scale: float, start: date, days: int, now=NOW, seed=42):
    cfg, refs, base = _base(folder_name, scale)
    ext = sra.build_extension(_existing(base, refs), start, days, now)
    return generate(cfg, load_pack(cfg.vertical_pack), refs, seed=seed, scale=scale, extension=ext)


@pytest.fixture
def simulated(tenant):
    cfg = load_tenant(tenant)
    if cfg.simulation is None:
        pytest.skip("tenant has no simulation config")
    return tenant.name, cfg


def _window(cfg):
    return sra.recent_window(cfg.simulation.end_date, TODAY)


# -- guards and window ----------------------------------------------------------------------


@pytest.mark.parametrize("env", ["dev", "local", "test"])
def test_runs_only_in_dev_like_envs_and_never_in_ci(env):
    assert sra.refusal(env, None) is None
    assert "CI" in sra.refusal(env, "true")
    assert "APP_ENV=prod" in sra.refusal("prod", None)
    assert sra.refusal("staging", None) is not None


def test_window_is_capped_ends_today_and_is_empty_when_up_to_date():
    start, days = sra.recent_window(date(2026, 9, 30), TODAY)
    assert days == sra.MAX_DAYS and start + timedelta(days=days - 1) == TODAY
    assert sra.recent_window(TODAY - timedelta(days=10), TODAY) == (
        TODAY - timedelta(days=9),
        10,
    )
    assert sra.recent_window(TODAY, TODAY)[1] == 0
    assert sra.recent_window(TODAY + timedelta(days=3), TODAY)[1] == 0


def test_window_keys_are_stable_and_match_the_history_pattern():
    key, prefix = sra.window_key(date(2026, 11, 11))
    assert (key, prefix) == sra.window_key(date(2026, 11, 11))
    assert sra.window_key(date(2026, 11, 12)) != (key, prefix)
    assert re.match(sra.HISTORY_REF_RE, f"{prefix}{12:07d}")
    assert re.match(sra.HISTORY_REF_RE, "O0001234")
    for fixture_ref in ("DMISS-001", f"{sra.AGG_PREFIX}001", "SIM-abc-def"):
        assert not re.match(sra.HISTORY_REF_RE, fixture_ref)  # never moves the window


def test_history_scale_reads_the_seeded_volume(simulated):
    _, cfg = simulated
    sim = cfg.simulation
    assert sra.history_scale(cfg, sim.orders + sim.messy.orders_outside_window) == 1.0


# -- generated recent orders ------------------------------------------------------------------


def test_recent_orders_are_deterministic_new_and_inside_the_window(simulated):
    name, cfg = simulated
    start, days = _window(cfg)
    one = _extend(name, 0.05, start, days)
    assert one.checksum() == _extend(name, 0.05, start, days).checksum()
    assert one.checksum() != _extend(name, 0.05, start, days, seed=7).checksum()
    assert not (one.customers or one.tickets or one.consents)  # orders only

    _, refs, base = _base(name, 0.05)
    base_ids = {t["id"] for t in base.transactions}
    customers = {c["id"] for c in base.customers}
    _, prefix = sra.window_key(start)
    assert one.transactions
    for t in one.transactions:
        assert t["id"] not in base_ids
        assert t["customer_id"] in customers
        assert t["external_ref"].startswith(prefix)
        assert re.match(sra.HISTORY_REF_RE, t["external_ref"])
        assert start <= t["placed_at"].astimezone(LOCAL_TZ).date() <= TODAY
        assert t["placed_at"] <= NOW
    order_ids = {t["id"] for t in one.transactions}
    for rows in (one.line_items, one.payments, one.fulfilments):
        assert {r["transaction_id"] for r in rows} == order_ids
    for rows in (one.transactions, one.line_items, one.payments):
        for r in rows:
            for k, v in r.items():
                if k.endswith("_paise"):
                    assert type(v) is int and v >= 0


def test_a_rerun_later_the_same_day_only_adds_later_orders(simulated):
    name, cfg = simulated
    start, days = _window(cfg)
    early = _extend(name, 0.05, start, days, now=NOW - timedelta(hours=3))
    late = _extend(name, 0.05, start, days)
    early_rows = {t["id"]: t for t in early.transactions}
    assert early_rows and len(late.transactions) >= len(early_rows)
    for t in late.transactions:  # same keys, same rows; only orders after the first cut are new
        if t["id"] in early_rows:
            assert early_rows[t["id"]] == t
        else:
            assert t["placed_at"] > NOW - timedelta(hours=3)


def test_recent_volume_follows_the_seeded_daily_volume(simulated):
    name, cfg = simulated
    start, days = _window(cfg)
    history = _extend(name, 0.05, start, days, now=datetime.combine(TODAY, time(23, 59), UTC))
    expected = cfg.simulation.orders * 0.05 * days / cfg.simulation.days
    assert abs(len(history.transactions) - expected) <= 1


def test_planted_rates_carry_into_recent_orders(simulated):
    name, cfg = simulated
    start, days = _window(cfg)
    history = _extend(name, 1.0, start, days)
    _, refs, _ = _base(name, 1.0)
    for p in (p for p in cfg.simulation.problems if p.kind != "repeat_drop"):
        observed, n = observed_rate(history, refs.location_ids, p)
        assert n > 0
        assert abs(observed - p.rate) <= max(0.01, 3 * math.sqrt(p.rate * (1 - p.rate) / n))


@pytest.mark.parametrize("gap", ["capped", "continuous"])
def test_growth_signal_still_fires_after_a_refresh(simulated, gap):
    """The repeat-rate job (signals.py windows and z-test) flags each planted drop location on
    the seeded history plus the refresh, and flags no other location."""
    name, cfg = simulated
    drops = [p for p in cfg.simulation.problems if p.kind == "repeat_drop"]
    if not drops:
        pytest.skip("no repeat drop planted for this tenant")
    _, refs, base = _base(name, 1.0)
    if gap == "capped":
        start, days = _window(cfg)
    else:
        start, days = cfg.simulation.end_date + timedelta(days=1), sra.MAX_DAYS
    end = start + timedelta(days=days)
    recent = _extend(name, 1.0, start, days, now=datetime.combine(end, time(0), LOCAL_TZ))
    rows = base.transactions + recent.transactions
    as_of = datetime.combine(end, time(0), LOCAL_TZ)  # data_as_of: midnight after the newest
    planted = {refs.location_ids[p.location] for p in drops}
    for location_id in refs.location_ids.values():
        reading = signal_reading(rows, location_id, as_of)
        assert reading.flagged == (location_id in planted), reading


# -- delivery-app orders ------------------------------------------------------------------------


def test_aggregator_plan_cycles_sources_problems_and_customers():
    plan = sra.aggregator_plan(["one_app", "other_app"], 2, (9, 22))
    assert len(plan) == sra.AGG_COUNT
    assert [p.n for p in plan] == list(range(1, sra.AGG_COUNT + 1))
    assert {p.source for p in plan} == {"one_app", "other_app"}
    assert {p.kind for p in plan} == set(sra.AGG_KINDS)
    assert {p.customer for p in plan} == {0, 1}
    assert all(1 <= p.days_ago <= 2 and 9 <= p.hour < 22 for p in plan)
    assert sra.aggregator_plan([], 2, (9, 22)) == []
    assert sra.aggregator_plan(["one_app"], 0, (9, 22)) == []


def test_aggregator_rows_plant_the_problem_and_keep_stable_ids():
    tid = uuid.uuid4()
    lines = [Line("A", "Small", 1, 15000), Line("B", "Big", 1, 32000)]
    kw = dict(
        customer_id=uuid.uuid4(), brand_id=uuid.uuid4(), location_id=uuid.uuid4(),
        lines=lines, fulfilment_kind="delivery", promise_minutes=40, today=TODAY,
    )  # fmt: skip
    by_kind = {
        p.kind: sra.aggregator_rows(tid, p, **kw)
        for p in sra.aggregator_plan(["one_app"], 1, (11, 24))[:3]
    }
    late = by_kind["late"]
    f, t = late["fulfilments"][0], late["transactions"][0]
    assert f["completed_at"] - f["promised_at"] == timedelta(minutes=65)
    assert t["source"] == "one_app" and t["external_ref"].startswith(sra.AGG_PREFIX)
    assert t["total_paise"] == 47000 == late["payments"][0]["amount_paise"]
    assert t["placed_at"].astimezone(LOCAL_TZ).date() < TODAY
    short = [li for li in by_kind["missing_item"]["line_items"] if li["quantity_fulfilled"] < 1]
    assert [li["sku"] for li in short] == ["B"]
    assert by_kind["wrong_item"]["fulfilments"][0]["attributes"] == {"wrong_item": True}
    spec = sra.aggregator_plan(["one_app"], 1, (11, 24))[0]
    assert sra.aggregator_rows(tid, spec, **kw) == sra.aggregator_rows(tid, spec, **kw)


def test_every_configured_delivery_app_has_a_fulfilment_kind_and_counts_as_aggregator(tenant):
    """The script plants orders through the aggregator_order_sources setting; the engine must
    treat each as a delivery-app order (no refund, voucher or a person instead)."""
    pack = load_pack(load_tenant(tenant).vertical_pack)
    sources = pack.settings["aggregator_order_sources"].default
    assert sources
    settings = {"aggregator_order_sources": sources}
    for source in sources:
        assert source in pack.fulfilment_kinds
        assert is_aggregator_order(SimpleNamespace(source=source), settings)


def test_no_tenant_is_named_in_the_script_or_generator():
    names = set()
    for folder in tenant_dirs():
        cfg = load_tenant(folder)
        names |= {
            cfg.slug,
            cfg.name,
            *(b.slug for b in cfg.brands),
            *(loc.slug for loc in cfg.locations),
        }
    for path in (
        "scripts/seed_recent_activity.py",
        "simulator/generate.py",
        "simulator/metrics.py",
    ):
        text = (ROOT / path).read_text(encoding="utf-8").lower()
        assert not [n for n in names if n.lower() in text], path
