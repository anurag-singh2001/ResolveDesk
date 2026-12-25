"""Hand-run, dev only: bring demo history up to today without touching what is there.

    APP_ENV=dev uv run python -m scripts.seed_recent_activity      (or: make demo-refresh)

The seeded history ends on a fixed date (tenant.yaml `simulation.end_date`), so 30-day views
look empty in a live demo. Reseeding would wipe demo cases, and there is one shared database,
so this script only ADDS rows (owner decision 2026-12-25, docs/DECISIONS.md). For every tenant
folder (no tenant is named here):

1. Recent orders. From the day after the tenant's newest history order up to now (at most
   MAX_DAYS days), the simulator's own generator (simulator/generate.py, `Extension`) writes
   orders for EXISTING customers with the tenant's volumes, sources, late and missing-item
   rates and planted outlet problems. The planted repeat drop covers the final days, so the
   growth signal still fires after a refresh. Seed: SEED offset by the window's first date.
2. Delivery-app orders. A few orders for the demo customers through each source listed in the
   `aggregator_order_sources` setting (late, missing item, wrong item). The engine never
   refunds such an order: the remedy is a voucher or a person (app/engine/eligibility.py).

Idempotent: ids are uuid5 of the tenant and a label, order numbers start with RECENT_PREFIX or
AGG_PREFIX, rows that exist are skipped and nothing is updated or deleted. A second run the
same day inserts 0 rows. The window is tracked by date: once today has orders, the rest of
today is not filled by a later run, so refresh once on demo morning. The delivery-app orders
keep the dates of their first run. Writes only
transactions, line items, payments and fulfilments, through the app role (RLS on). No cases,
proposals or money movement. Refuses unless APP_ENV is dev, local or test, and when CI is set.
"""

import argparse
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, insert, select

from app.config import get_settings
from app.core.db import get_engine, tenant_session
from app.core.models import Customer, Fulfilment, LineItem, Payment, Transaction, User
from app.core.settings_resolver import effective_settings
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import TenantConfig, load_tenant, tenant_dirs
from app.core.verticals import VerticalPack, load_pack
from app.modules.growth.signals import data_as_of, read_location
from scripts.seed_missing_item_orders import Line, short_lines
from simulator.generate import LOCAL_TZ, Extension, History, generate
from simulator.load import load_refs

ALLOWED_ENVS = ("dev", "local", "test")
MAX_DAYS = 45
RECENT_PREFIX = "RCT"  # RCT<yymmdd of window start>-<n>: one namespace per refresh window
AGG_PREFIX = "AGG-"
AGG_COUNT = 6
AGG_KINDS = ("late", "missing_item", "wrong_item")
# Seeded history (simulator.generate) and earlier refreshes: what "the newest order" means.
# Hand-made fixtures (DMISS-, AGG-, growth SIM-) are dated now and must not move the window.
HISTORY_REF_RE = r"^(O[0-9]{7}|RCT[0-9]{6}-[0-9]{7})$"
BATCH = 1000

_NS = uuid.UUID("5d0a1c10-0000-4000-8000-00000000a661")


def refusal(app_env: str, ci: str | None) -> str | None:
    """Why the script must not run, or None."""
    if ci:
        return "refused: CI is set (demo data is written by hand, never in CI)"
    if app_env not in ALLOWED_ENVS:
        return f"refused: APP_ENV={app_env} (demo data is written in dev, local or test only)"
    return None


# -- recent orders (pure) ----------------------------------------------------------------------


def recent_window(history_end: date, today: date, max_days: int = MAX_DAYS) -> tuple[date, int]:
    """(first local date, number of days) to generate, ending today. 0 days when up to date."""
    start = max(history_end + timedelta(days=1), today - timedelta(days=max_days - 1))
    return start, max(0, (today - start).days + 1)


def window_key(start: date) -> tuple[str, str]:
    """(id namespace, order-number prefix) for a window. Same start, same keys: a rerun of the
    same window finds its rows already there."""
    return f"recent-{start:%Y%m%d}", f"{RECENT_PREFIX}{start:%y%m%d}-"


@dataclass(frozen=True)
class ExistingCustomer:
    id: uuid.UUID
    home: str  # location slug
    demo: bool
    ordered_at: frozenset[str]  # location slugs with an earlier order


def build_extension(
    customers: list[ExistingCustomer], start: date, days: int, now: datetime
) -> Extension:
    index = {c.id: i for i, c in enumerate(customers)}
    ordered_at: dict[str, set[int]] = {}
    for c in customers:
        for slug in c.ordered_at:
            ordered_at.setdefault(slug, set()).add(index[c.id])
    key, prefix = window_key(start)
    return Extension(
        start_day=start,
        days=days,
        customer_ids=[c.id for c in customers],
        home=[c.home for c in customers],
        demo=[c.demo for c in customers],
        ordered_at=ordered_at,
        key=key,
        ref_prefix=prefix,
        not_after=now,
    )


def history_scale(cfg: TenantConfig, seeded_orders: int) -> float:
    """The scale the history was seeded at, from its order count, so new days match its volume."""
    sim = cfg.simulation
    return seeded_orders / (sim.orders + sim.messy.orders_outside_window)


# -- delivery-app orders (pure) ---------------------------------------------------------------


@dataclass(frozen=True)
class AggSpec:
    n: int
    source: str
    kind: str  # late | missing_item | wrong_item
    customer: int  # index into the demo customers
    days_ago: int
    hour: int  # local


def aggregator_plan(
    sources: list[str], demo_customers: int, hours: tuple[int, int], count: int = AGG_COUNT
) -> list[AggSpec]:
    """Which delivery-app orders to add: sources, problems and customers in turn, placed over
    the last two days inside the ordering hours. Empty without sources or demo customers."""
    if not sources or demo_customers < 1:
        return []
    open_h, close_h = hours
    plan = []
    for n in range(count):
        hour = min(open_h + 2 + 3 * (n % 3), close_h - 1)
        plan.append(
            AggSpec(
                n=n + 1,
                source=sources[n % len(sources)],
                kind=AGG_KINDS[n % len(AGG_KINDS)],
                customer=n % demo_customers,
                days_ago=1 + n // 3,
                hour=hour,
            )
        )
    return plan


def _agg_id(tenant_id: uuid.UUID, label: str) -> uuid.UUID:
    return uuid.uuid5(_NS, f"{tenant_id}/{label}")


def aggregator_rows(
    tenant_id: uuid.UUID,
    spec: AggSpec,
    *,
    customer_id: uuid.UUID,
    brand_id: uuid.UUID,
    location_id: uuid.UUID,
    lines: list[Line],
    fulfilment_kind: str,
    promise_minutes: int,
    today: date,
) -> dict[str, list[dict]]:
    """The rows for one delivery-app order. Pure: no database, no clock."""
    n = spec.n
    order_id = _agg_id(tenant_id, f"order-{n}")
    local = datetime.combine(today - timedelta(days=spec.days_ago), time(spec.hour), LOCAL_TZ)
    placed = local.astimezone(UTC)
    promised = placed + timedelta(minutes=promise_minutes)
    late = spec.kind == "late"
    completed = promised + timedelta(minutes=65 if late else -2)
    if spec.kind == "missing_item":
        planned = short_lines(lines)
    else:
        planned = [(ln, ln.quantity) for ln in lines]
    total = sum(ln.unit_price_paise * ln.quantity for ln, _ in planned)
    ref = f"{AGG_PREFIX}{n:03d}"
    return {
        "transactions": [
            {
                "id": order_id,
                "tenant_id": tenant_id,
                "customer_id": customer_id,
                "brand_id": brand_id,
                "location_id": location_id,
                "source": spec.source,
                "external_ref": ref,
                "placed_at": placed,
                "total_paise": total,
                "status": "completed",
                "attributes": {"synthetic": "aggregator_demo"},
            }
        ],
        "line_items": [
            {
                "id": _agg_id(tenant_id, f"line-{n}-{k}"),
                "tenant_id": tenant_id,
                "transaction_id": order_id,
                "sku": ln.sku,
                "name": ln.name,
                "quantity": ln.quantity,
                "quantity_fulfilled": fulfilled,
                "unit_price_paise": ln.unit_price_paise,
                "total_paise": ln.unit_price_paise * ln.quantity,
            }
            for k, (ln, fulfilled) in enumerate(planned)
        ],
        "payments": [
            {
                "id": _agg_id(tenant_id, f"payment-{n}"),
                "tenant_id": tenant_id,
                "transaction_id": order_id,
                "method": "upi",
                "amount_paise": total,
                "status": "captured",
                "provider_reference": f"PAY-{ref}-{_agg_id(tenant_id, f'payref-{n}').hex[:12]}",
                "captured_at": placed,
            }
        ],
        "fulfilments": [
            {
                "id": _agg_id(tenant_id, f"fulfilment-{n}"),
                "tenant_id": tenant_id,
                "transaction_id": order_id,
                "kind": fulfilment_kind,
                "promised_at": promised,
                "completed_at": completed,
                "status": "completed",
                "attributes": {"wrong_item": True} if spec.kind == "wrong_item" else {},
            }
        ],
    }


# -- database ----------------------------------------------------------------------------------

MODELS = {
    "transactions": Transaction,
    "line_items": LineItem,
    "payments": Payment,
    "fulfilments": Fulfilment,
}


def history_tables(history: History) -> dict[str, list[dict]]:
    return {
        "transactions": history.transactions,
        "line_items": history.line_items,
        "payments": history.payments,
        "fulfilments": history.fulfilments,
    }


def insert_new(session, rows: dict[str, list[dict]]) -> dict[str, int]:
    """Insert the orders (and their children) whose id is not in the database yet. Never
    updates: an existing order keeps every column as it is."""
    ids = [r["id"] for r in rows["transactions"]]
    present: set[uuid.UUID] = set()
    for i in range(0, len(ids), BATCH):
        chunk = ids[i : i + BATCH]
        present |= set(session.scalars(select(Transaction.id).where(Transaction.id.in_(chunk))))
    counts = {}
    for table, model in MODELS.items():
        key = "id" if table == "transactions" else "transaction_id"
        new = [r for r in rows[table] if r[key] not in present]
        for i in range(0, len(new), BATCH):
            session.execute(insert(model), new[i : i + BATCH])
        counts[table] = len(new)
    return counts


def _read_tenant(session, cfg: TenantConfig, tenant_id: uuid.UUID):
    refs = load_refs(session, tenant_id)
    slug_of = {v: k for k, v in refs.location_ids.items()}
    latest = session.scalar(
        select(func.max(Transaction.placed_at)).where(
            Transaction.tenant_id == tenant_id,
            Transaction.external_ref.regexp_match(HISTORY_REF_RE),
        )
    )
    seeded = session.scalar(
        select(func.count()).where(
            Transaction.tenant_id == tenant_id,
            Transaction.external_ref.regexp_match(r"^O[0-9]{7}$"),
        )
    )
    ordered: dict[uuid.UUID, set[str]] = {}
    for cid, lid in session.execute(
        select(Transaction.customer_id, Transaction.location_id)
        .where(Transaction.tenant_id == tenant_id)
        .distinct()
    ):
        ordered.setdefault(cid, set()).add(slug_of.get(lid, ""))
    customers = [
        ExistingCustomer(
            id=c.id,
            home=slug_of.get(c.home_location_id, ""),
            demo=c.user_id is not None,
            ordered_at=frozenset(ordered.get(c.id, set()) - {""}),
        )
        for c in session.scalars(
            select(Customer)
            .where(Customer.tenant_id == tenant_id)
            .order_by(Customer.external_ref, Customer.id)
        )
    ]
    return refs, latest, int(seeded or 0), customers


def refresh_recent(engine, cfg: TenantConfig, pack: VerticalPack, seed: int, now: datetime) -> str:
    if cfg.simulation is None:
        return f"{cfg.slug}: recent orders skipped (no simulation config)"
    tenant_id = tenant_id_for(cfg.slug)
    with tenant_session(tenant_id, engine) as s:
        refs, latest, seeded, customers = _read_tenant(s, cfg, tenant_id)
    if latest is None or seeded == 0 or not customers:
        return f"{cfg.slug}: recent orders skipped (no seeded history; run make seed first)"
    today = now.astimezone(LOCAL_TZ).date()
    start, days = recent_window(latest.astimezone(LOCAL_TZ).date(), today)
    if days == 0:
        return f"{cfg.slug}: recent orders up to date (newest {latest:%Y-%m-%d})"
    ext = build_extension(customers, start, days, now)
    history = generate(
        cfg, pack, refs, seed=seed, scale=history_scale(cfg, seeded), extension=ext
    )  # no database or network while generating
    with tenant_session(tenant_id, engine) as s:
        counts = insert_new(s, history_tables(history))
    return f"{cfg.slug}: recent orders {start}..{today} ({days} days): " + ", ".join(
        f"{k} +{v}" for k, v in counts.items()
    )


def refresh_aggregator(engine, cfg: TenantConfig, pack: VerticalPack, now: datetime) -> str:
    tenant_id = tenant_id_for(cfg.slug)
    demo_emails = [u.email for u in cfg.users if u.role == "customer"]
    with tenant_session(tenant_id, engine) as s:
        sources = [
            str(x).strip().lower()
            for x in effective_settings(s).get("aggregator_order_sources") or []
        ]
        missing_kind = [src for src in sources if src not in pack.fulfilment_kinds]
        if missing_kind:
            return (
                f"{cfg.slug}: delivery-app orders skipped (no fulfilment kind for {missing_kind})"
            )
        demo = []
        for email in demo_emails:
            user = s.scalar(select(User).where(User.email == email))
            customer = user and s.scalar(select(Customer).where(Customer.user_id == user.id))
            if customer is not None:
                demo.append(customer)
        hours = cfg.simulation.hours if cfg.simulation else (10, 22)
        plan = aggregator_plan(sources, len(demo), hours)
        if not plan:
            return f"{cfg.slug}: delivery-app orders skipped (no sources or no demo customer)"
        refs = load_refs(s, tenant_id)
        items_by_brand: dict[str, list] = {}
        for item in sorted(cfg.catalogue, key=lambda i: i.sku):
            items_by_brand.setdefault(item.brand, []).append(item)
        promise = cfg.simulation.promise_minutes[1] if cfg.simulation else 30
        today = now.astimezone(LOCAL_TZ).date()
        rows: dict[str, list[dict]] = {t: [] for t in MODELS}
        for spec in plan:
            loc = cfg.locations[spec.n % len(cfg.locations)]
            brand = loc.brands[spec.n % len(loc.brands)]
            lines = [Line(i.sku, i.name, 1, i.price_paise) for i in items_by_brand[brand][:2]]
            one = aggregator_rows(
                tenant_id, spec, customer_id=demo[spec.customer].id,
                brand_id=refs.brand_ids[brand], location_id=refs.location_ids[loc.slug],
                lines=lines, fulfilment_kind=pack.fulfilment_kinds[spec.source],
                promise_minutes=promise, today=today,
            )  # fmt: skip
            for table in MODELS:
                rows[table] += one[table]
        counts = insert_new(s, rows)
    return (
        f"{cfg.slug}: delivery-app orders via {', '.join(sorted(set(sources)))}: "
        f"{counts['transactions']} added, {len(plan) - counts['transactions']} already present"
    )


def signal_check(engine, cfg: TenantConfig, now: datetime) -> list[str]:
    """Read-only: the repeat-rate reading for each location with a planted repeat drop."""
    drops = [
        p for p in (cfg.simulation.problems if cfg.simulation else []) if p.kind == "repeat_drop"
    ]
    if not drops:
        return []
    tenant_id = tenant_id_for(cfg.slug)
    out = []
    with tenant_session(tenant_id, engine) as s:
        refs = load_refs(s, tenant_id)
        as_of = data_as_of(s, tenant_id, now)
        for p in drops:
            r = read_location(s, tenant_id, refs.location_ids[p.location], as_of)
            out.append(
                f"{cfg.slug}: repeat rate at {p.location} {r.baseline_bp / 100:.1f}% -> "
                f"{r.recent_bp / 100:.1f}% ({r.baseline_n} -> {r.recent_n} orders); "
                f"signal {'fires' if r.flagged else 'does NOT fire'}"
            )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if reason := refusal(get_settings().app_env, os.environ.get("CI")):
        print(reason, file=sys.stderr)
        return 2
    engine = get_engine()
    now = datetime.now(UTC)
    for folder in tenant_dirs():
        cfg = load_tenant(folder)
        pack = load_pack(cfg.vertical_pack)
        print(refresh_recent(engine, cfg, pack, args.seed, now))
        print(refresh_aggregator(engine, cfg, pack, now))
        for line in signal_check(engine, cfg, now):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
