"""Measure planted problems in generated rows (used by tests; generic over tenants)."""

import bisect
from collections import defaultdict
from datetime import timedelta

from app.core.tenant_config import ProblemCfg
from simulator.generate import LOCAL_TZ, History, problem_applies

REPEAT_LOOKBACK = timedelta(days=28)


def _orders(history: History, location_ids: dict, problem: ProblemCfg):
    """In-window orders the problem's filters select, with fulfilment and items."""
    fulfilment = {f["transaction_id"]: f for f in history.fulfilments}
    items = defaultdict(list)
    for li in history.line_items:
        items[li["transaction_id"]].append(li)
    slug_of = {v: k for k, v in location_ids.items()}
    for t in history.transactions:
        if t["placed_at"] < history.window_start:
            continue
        local = t["placed_at"].astimezone(LOCAL_TZ)
        if problem_applies(problem, slug_of[t["location_id"]], local):
            yield t, fulfilment[t["id"]], items[t["id"]]


def observed_rate(history: History, location_ids: dict, problem: ProblemCfg) -> tuple[float, int]:
    """(share of the problem's orders that show it, number of orders it applies to)."""
    hits = total = 0
    for _, f, items in _orders(history, location_ids, problem):
        total += 1
        if problem.kind == "late":
            late_by = f["completed_at"] - f["promised_at"]
            hits += late_by >= timedelta(minutes=problem.extra_minutes[0])
        elif problem.kind == "missing_item":
            hits += any(li["quantity_fulfilled"] < li["quantity"] for li in items)
        elif problem.kind == "wrong_item":
            hits += bool(f["attributes"].get("wrong_item"))
    return (hits / total if total else 0.0), total


def repeat_rate(history: History, location_id, start_day: int, end_day: int) -> float:
    """Share of orders at a location (window days [start_day, end_day)) placed by a customer
    who also ordered there in the previous 28 days."""
    last_order: dict = {}
    hits = total = 0
    lo = history.window_start + timedelta(days=start_day)
    hi = history.window_start + timedelta(days=end_day)
    for t in sorted(history.transactions, key=lambda t: t["placed_at"]):
        if t["location_id"] != location_id:
            continue
        prev = last_order.get(t["customer_id"])
        if lo <= t["placed_at"] < hi:
            total += 1
            hits += prev is not None and t["placed_at"] - prev <= REPEAT_LOOKBACK
        last_order[t["customer_id"]] = t["placed_at"]
    return hits / total if total else 0.0


def signal_reading(transactions: list[dict], location_id, as_of):
    """The growth job's repeat-rate reading (app/modules/growth/signals.py) for one location,
    computed over in-memory order rows instead of SQL: same windows, lookback and z-test."""
    from app.modules.growth import signals

    recent_start = as_of - timedelta(days=signals.RECENT_DAYS)
    baseline_start = recent_start - timedelta(days=signals.BASELINE_DAYS)
    lookback = timedelta(days=signals.LOOKBACK_DAYS)
    by_customer = defaultdict(list)
    for t in transactions:
        if t["location_id"] == location_id and t.get("status") != "cancelled":
            by_customer[t["customer_id"]].append(t["placed_at"])

    def counts(lo, hi) -> tuple[int, int]:
        n = hits = 0
        for times in by_customer.values():
            times = sorted(times)
            for at in times:
                if lo <= at < hi:
                    n += 1
                    i = bisect.bisect_left(times, at)  # orders strictly earlier
                    hits += i > 0 and times[i - 1] >= at - lookback
        return n, hits

    base_n, base_hits = counts(baseline_start, recent_start)
    recent_n, recent_hits = counts(recent_start, as_of)
    return signals.Reading(
        location_id=location_id,
        baseline_start=baseline_start,
        recent_start=recent_start,
        recent_end=as_of,
        baseline_n=base_n,
        recent_n=recent_n,
        baseline_bp=round(base_hits * 10000 / base_n) if base_n else 0,
        recent_bp=round(recent_hits * 10000 / recent_n) if recent_n else 0,
        z_x100=signals.drop_z_x100(base_hits, base_n, recent_hits, recent_n),
    )
