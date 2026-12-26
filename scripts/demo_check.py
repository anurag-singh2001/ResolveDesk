"""`make demo-check`: read-only preflight before a client demo.

    uv run python -m scripts.demo_check [--probe]

For every tenant folder (no tenant is named here) it reports, as PASS/WARN/FAIL with a one-line
fix hint: order data freshness, unused late and missing-item orders for the demo customers,
fair-use room for auto-approval, stuck cases and payments, and, for tenants whose `growth` feature
flag is on, whether the repeat-rate growth signal fires now (N/A when the flag is off). Once per
run: the database role, chaos and clock state, and LLM provider configuration. Exit code 1 on
any FAIL.

It writes nothing. Each tenant is read in a READ ONLY transaction as the app role (RLS on),
always rolled back (app.core.db.read_only_tenant_session). It prints counts only: no customer
names, emails, phones, order references, database URLs or keys. Without `--probe` it makes no
network call except to the database; `--probe` sends one tiny synthetic prompt per provider.
"""

import argparse
import dataclasses
import sys
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import exists, func, select, text
from sqlalchemy.orm import Session

from app.api.routes_insights import WINDOW_DAYS
from app.config import get_settings
from app.core.business_time import business_date
from app.core.db import get_engine, read_only_tenant_session
from app.core.models import (
    Case,
    Customer,
    FeatureFlag,
    Fulfilment,
    LineItem,
    RefundOperation,
    TenantSetting,
    Transaction,
    User,
)
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import load_tenant, tenant_dirs
from app.engine.eligibility import FairUse, fair_use, is_aggregator_order
from app.engine.graph import RUN_TTL
from app.engine.resolver import late_tier
from app.modules.growth import signals as growth_signals
from scripts.seed_missing_item_orders import REF_PREFIX

Status = Literal["PASS", "WARN", "FAIL", "N/A"]
_RANK = {"PASS": 0, "WARN": 1, "FAIL": 2}  # N/A (check does not apply) is counted apart
GLOBAL = "-"  # business column for checks that are not per tenant

# Freshness: the newest real order should be at most this old for "today" figures to look live.
FRESH_DAYS = 2
# Cases in these states should finish within one agent run; older means the run died.
RUNNING_STATUSES = ("investigating", "executing")
# Payment outcomes nobody has confirmed yet (the sweeper reconciles them by key).
UNSETTLED_REFUNDS = ("unknown", "pending_reconciliation")
# Unused orders: the script's flow uses one; keep a spare for a rehearsal.
SPARE_ORDERS = 2


@dataclass(frozen=True)
class Check:
    business: str
    name: str
    status: Status
    detail: str
    hint: str = ""


@dataclass(frozen=True)
class OrderRow:
    """One demo-customer order with no case on it (facts only, no names or references)."""

    customer_no: int
    settings: dict
    placed_at: datetime
    promised_at: datetime | None
    completed_at: datetime | None
    delay_cause: str | None
    short_items: bool
    source: str | None = None  # the order's channel; delivery-app orders are refunded by the app


@dataclass(frozen=True)
class GrowthFacts:
    """The repeat-rate signal as the growth job would see it now (counts only)."""

    enabled: bool  # the tenant's `growth` feature flag
    locations: int = 0
    flagged: int = 0


@dataclass(frozen=True)
class TenantFacts:
    business: str
    latest_order_at: datetime | None
    orders_window: int
    demo_customers: int  # listed in tenant.yaml
    customers_found: int  # of those, present in the database
    unused_late: list[int] = field(default_factory=list)  # per found customer
    unused_missing: list[int] = field(default_factory=list)
    unused_aggregator: list[int] = field(default_factory=list)  # delivery-app, not counted above
    fair_use: list[FairUse] = field(default_factory=list)
    stuck_cases: int = 0
    unsettled_refunds: int = 0
    growth: GrowthFacts | None = None  # None: not gathered (no growth check row)


# ---------------------------------------------------------------- pure check logic


def is_late_with_remedy(row: OrderRow) -> bool:
    """The resolver's own rule (app.engine.resolver late_tier): late enough, on the tiers in
    force on the order date, for a remedy beyond an apology, and no excluded delay cause."""
    if row.promised_at is None or row.completed_at is None:
        return False
    s = row.settings
    if row.delay_cause is not None and row.delay_cause in s.get(
        "late_delivery_excluded_causes", []
    ):
        return False
    minutes = int(max(timedelta(0), row.completed_at - row.promised_at).total_seconds() // 60)
    tier = late_tier(s.get("late_delivery_tiers") or [], minutes, business_date(row.placed_at, s))
    return tier is not None and tier["remedy"] != "apology"


def is_delivery_app(row: OrderRow) -> bool:
    """The refund rule's own test (app.engine.eligibility.is_aggregator_order, on the order's
    effective settings): such an order is refunded by the delivery app, never by us."""
    return is_aggregator_order(row, row.settings)  # duck-typed: it reads only `.source`


def count_unused(rows: Iterable[OrderRow], customers: int) -> tuple[list[int], list[int]]:
    """Per demo customer: unused late orders and unused missing-item orders. Delivery-app
    orders are left out: the refund demo flows cannot run on them."""
    late, missing = [0] * customers, [0] * customers
    for row in rows:
        if is_delivery_app(row):
            continue
        if is_late_with_remedy(row):
            late[row.customer_no] += 1
        if row.short_items:
            missing[row.customer_no] += 1
    return late, missing


def count_delivery_app(rows: Iterable[OrderRow], customers: int) -> list[int]:
    """Per demo customer: unused delivery-app orders (for the channel-label part of the demo)."""
    counts = [0] * customers
    for row in rows:
        if is_delivery_app(row):
            counts[row.customer_no] += 1
    return counts


def freshness_check(facts: TenantFacts, now: datetime) -> Check:
    name = "data freshness"
    if facts.latest_order_at is None:
        return Check(facts.business, name, "FAIL", "no orders", "run `make seed` on a demo DB")
    age = (now.date() - facts.latest_order_at.date()).days
    detail = f"newest order {age} day(s) ago; {facts.orders_window} in last {WINDOW_DAYS} days"
    if facts.orders_window == 0:
        return Check(
            facts.business, name, "FAIL", detail + f" ({WINDOW_DAYS}-day views will be empty)",
            "use a demo DB seeded with recent dates (owner decision); never reseed the shared one",
        )  # fmt: skip
    if age > FRESH_DAYS:
        return Check(
            facts.business, name, "WARN", detail,
            "say figures are from the seeded history, or use a freshly seeded demo DB",
        )  # fmt: skip
    return Check(facts.business, name, "PASS", detail)


def _per_customer(counts: list[int]) -> str:
    return ", ".join(f"c{i + 1}={n}" for i, n in enumerate(counts)) or "none"


def _orders_check(business: str, name: str, counts: list[int], hint: str) -> Check:
    best = max(counts, default=0)
    detail = f"per demo customer: {_per_customer(counts)}"
    if best == 0:
        return Check(business, name, "FAIL", detail, hint)
    if best < SPARE_ORDERS:
        return Check(business, name, "WARN", detail + " (no spare for a rehearsal)", hint)
    return Check(business, name, "PASS", detail)


def customers_check(facts: TenantFacts) -> Check | None:
    if facts.customers_found == facts.demo_customers:
        return None
    status: Status = "FAIL" if facts.customers_found == 0 else "WARN"
    return Check(
        facts.business, "demo customers", status,
        f"{facts.customers_found} of {facts.demo_customers} demo customers in the database",
        "run `make seed TENANT=<slug>` on a demo DB (not the shared one during a sprint)",
    )  # fmt: skip


def fair_use_check(facts: TenantFacts) -> Check:
    """Room under the fair-use limit (app.engine.eligibility.fair_use): at the limit nothing
    more is auto-approved for that customer, so a scripted auto-approved voucher would wait."""
    name = "fair use (30 days)"
    if not facts.fair_use:
        return Check(facts.business, name, "WARN", "no demo customer to check")
    parts = [f"c{i + 1}={u.grants_30d}/{u.max_grants_30d}" for i, u in enumerate(facts.fair_use)]
    detail = "grants per demo customer: " + ", ".join(parts)
    if any(u.grants_30d >= u.max_grants_30d for u in facts.fair_use):
        return Check(
            facts.business, name, "FAIL", detail + " (auto-approval stops)",
            "use another demo customer, or wait until grants age past 30 days",
        )  # fmt: skip
    if any(u.max_grants_30d - u.grants_30d == 1 for u in facts.fair_use):
        return Check(
            facts.business, name, "WARN", detail + " (one auto-approval left)",
            "do not rehearse auto-approved vouchers with that customer before the demo",
        )  # fmt: skip
    return Check(facts.business, name, "PASS", detail)


def stuck_check(facts: TenantFacts) -> Check:
    name = "stuck cases"
    detail = (
        f"{facts.stuck_cases} case(s) running past {int(RUN_TTL.total_seconds() // 60)} min; "
        f"{facts.unsettled_refunds} refund(s) unknown/pending reconciliation"
    )
    if facts.stuck_cases or facts.unsettled_refunds:
        return Check(facts.business, name, "FAIL", detail, "run `make sweep` (or Run sweeper)")
    return Check(facts.business, name, "PASS", detail)


def growth_check(business: str, growth: GrowthFacts) -> Check:
    """Does the repeat-rate signal fire now? The Growth demo starts from a flagged location;
    with none, the Growth page has nothing to diagnose or propose."""
    name = "growth signal"
    if not growth.enabled:
        return Check(business, name, "N/A", "growth feature flag off")
    detail = f"{growth.flagged} of {growth.locations} location(s) flagged by the repeat-rate signal"
    if growth.flagged == 0:
        return Check(
            business, name, "WARN", "no growth signal: " + detail, "run `make demo-refresh`"
        )  # fmt: skip
    return Check(business, name, "PASS", detail)


def tenant_checks(facts: TenantFacts, now: datetime) -> list[Check]:
    checks = [freshness_check(facts, now)]
    if (c := customers_check(facts)) is not None:
        checks.append(c)
    checks.append(
        _orders_check(
            facts.business,
            "unused late order",
            facts.unused_late,
            "use another demo customer's late order; no script adds late orders",
        )  # fmt: skip
    )
    checks.append(
        _orders_check(
            facts.business,
            "unused missing-item order",
            facts.unused_missing,
            "APP_ENV=dev uv run python -m scripts.seed_missing_item_orders",
        )  # fmt: skip
    )
    if any(facts.unused_aggregator):
        checks.append(
            Check(
                facts.business,
                "unused delivery-app orders",
                "PASS",
                f"per demo customer: {_per_customer(facts.unused_aggregator)} "
                "(not counted above: the delivery app refunds them)",
            )  # fmt: skip
        )
    checks.append(fair_use_check(facts))
    checks.append(stuck_check(facts))
    if facts.growth is not None:
        checks.append(growth_check(facts.business, facts.growth))
    return checks


def role_check(superuser: bool, bypass_rls: bool) -> Check:
    if superuser or bypass_rls:
        return Check(
            GLOBAL, "database role", "FAIL", "DATABASE_URL role can bypass RLS",
            "point DATABASE_URL at the non-owner app role",
        )  # fmt: skip
    return Check(GLOBAL, "database role", "PASS", "app role, RLS enforced")


def chaos_clock_check(app_env: str) -> Check:
    """Chaos rates and the clock offset live in the running API process (app.api.deps,
    mocks.registry) and are not saved, so a separate process cannot read them, and reading
    them over the API would need a login. Say how to reset them instead."""
    name = "chaos and clock"
    if app_env not in ("dev", "test"):
        return Check(GLOBAL, name, "PASS", f"APP_ENV={app_env}: no chaos or clock offset")
    return Check(
        GLOBAL, name, "WARN", "held in the API process; not readable from here",
        "Demo controls: Reset chaos and Reset clock (or restart the API, which clears both)",
    )  # fmt: skip


_KEY_FIELD = {"gemini": "gemini_api_key", "groq": "groq_api_key"}


def provider_roles(s: Any) -> list[tuple[str, str]]:
    """(role, provider) pairs as the app uses them; fallback serves the main role's model."""
    return [
        ("main", s.llm_provider),
        ("classifier", s.llm_classifier_provider),
        ("fallback", s.llm_fallback_provider),
    ]


def has_config(s: Any, provider: str) -> bool:
    key_field = _KEY_FIELD.get(provider)
    if key_field is None:  # ollama: a local URL, no key
        return bool(getattr(s, "ollama_base_url", None))
    key = getattr(s, key_field, None)
    return bool(key and key.get_secret_value())


def llm_config_check(s: Any) -> Check:
    """Config present yes/no per role. Never prints a key or URL."""
    name = "LLM config"
    pairs = provider_roles(s)
    detail = "; ".join(
        f"{role} {provider}: {'yes' if has_config(s, provider) else 'no'}"
        for role, provider in pairs
    )
    if s.engine_mode != "agents":
        return Check(
            GLOBAL, name, "WARN", f"ENGINE_MODE={s.engine_mode}; {detail}",
            "the AI steps of the script need ENGINE_MODE=agents",
        )  # fmt: skip
    missing_primary = [r for r, p in pairs[:2] if not has_config(s, p)]
    if missing_primary:
        return Check(
            GLOBAL, name, "FAIL", detail,
            "set the missing provider key in .env (see env.example)",
        )  # fmt: skip
    if not has_config(s, pairs[2][1]):
        return Check(GLOBAL, name, "WARN", detail, "no fallback: set its key in .env")
    return Check(GLOBAL, name, "PASS", detail + " (not probed; use --probe)")


def describe_failure(exc: BaseException) -> str:
    """Class name only: SDK errors can echo URLs, headers or keys."""
    return exc.__class__.__name__


def probe_checks(s: Any, call: Callable[[str, str], None]) -> list[Check]:
    """One tiny synthetic call per distinct (model role, provider). `call` raises on failure."""
    checks, seen = [], set()
    for role, provider in provider_roles(s):
        model_role = "classifier" if role == "classifier" else "main"
        if (model_role, provider) in seen or not has_config(s, provider):
            continue
        seen.add((model_role, provider))
        name = f"LLM probe {role} {provider}"
        try:
            call(model_role, provider)
        except Exception as exc:  # a preflight reports, no traceback
            checks.append(
                Check(
                    GLOBAL,
                    name,
                    "FAIL",
                    f"failed: {describe_failure(exc)}",
                    "retry later, switch provider in .env, or have the demo video ready",
                )  # fmt: skip
            )
        else:
            checks.append(Check(GLOBAL, name, "PASS", "answered"))
    return checks


def exit_code(checks: Iterable[Check]) -> int:
    return 1 if any(c.status == "FAIL" for c in checks) else 0


def render(checks: list[Check]) -> str:
    cols = (
        max([len("BUSINESS")] + [len(c.business) for c in checks]),
        max([len("CHECK")] + [len(c.name) for c in checks]),
    )
    lines = [f"{'STATUS':<6}  {'BUSINESS':<{cols[0]}}  {'CHECK':<{cols[1]}}  DETAIL"]
    for c in checks:
        lines.append(f"{c.status:<6}  {c.business:<{cols[0]}}  {c.name:<{cols[1]}}  {c.detail}")
        if c.status != "PASS" and c.hint:
            lines.append(f"{'':<6}  {'':<{cols[0]}}  fix: {c.hint}")
    counts = {k: sum(c.status == k for c in checks) for k in (*_RANK, "N/A")}
    summary = f"{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail"
    if counts["N/A"]:
        summary += f", {counts['N/A']} n/a"
    lines.append(summary)
    return "\n".join(lines)


# ---------------------------------------------------------------- database reads (no writes)


ROLE_QUERY = text(
    "SELECT r.rolsuper, r.rolbypassrls FROM pg_roles r WHERE r.rolname = current_user"
)


def _demo_customer_ids(session: Session, emails: list[str]) -> list[uuid.UUID]:
    ids = []
    for email in emails:
        cid = session.scalar(
            select(Customer.id).join(User, User.id == Customer.user_id).where(User.email == email)
        )
        if cid is not None:
            ids.append(cid)
    return ids


def _settings_lookup(session: Session) -> Callable[[uuid.UUID, uuid.UUID], dict]:
    pack, rows = tenant_pack(session), list(session.scalars(select(TenantSetting)))
    cache: dict[tuple, dict] = {}

    def lookup(brand_id: uuid.UUID | None, location_id: uuid.UUID | None) -> dict:
        key = (brand_id, location_id)
        if key not in cache:
            cache[key] = effective_settings(session, brand_id, location_id, pack=pack, rows=rows)
        return cache[key]

    return lookup


def gather_tenant(session: Session, business: str, emails: list[str], now: datetime):
    """Facts for one tenant, from the session's tenant only (RLS). Reads only."""
    real = ~Transaction.external_ref.startswith(REF_PREFIX)  # synthetic fixtures don't count
    latest = session.scalar(select(func.max(Transaction.placed_at)).where(real))
    window = session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(real, Transaction.placed_at > now - timedelta(days=WINDOW_DAYS))
    )
    settings_for = _settings_lookup(session)
    customer_ids = _demo_customer_ids(session, emails)
    number = {cid: i for i, cid in enumerate(customer_ids)}

    no_case = ~exists().where(Case.transaction_id == Transaction.id)
    short = exists().where(
        LineItem.transaction_id == Transaction.id, LineItem.quantity_fulfilled < LineItem.quantity
    )
    rows = []
    if customer_ids:
        query = (
            select(
                Transaction.customer_id,
                Transaction.brand_id,
                Transaction.location_id,
                Transaction.placed_at,
                Transaction.source,
                Fulfilment.promised_at,
                Fulfilment.completed_at,
                Fulfilment.attributes,
                short.label("short"),
            )
            .outerjoin(Fulfilment, Fulfilment.transaction_id == Transaction.id)
            .where(Transaction.customer_id.in_(customer_ids), no_case)
        )
        for r in session.execute(query):
            rows.append(
                OrderRow(
                    customer_no=number[r.customer_id],
                    settings=settings_for(r.brand_id, r.location_id),
                    placed_at=r.placed_at,
                    promised_at=r.promised_at,
                    completed_at=r.completed_at,
                    delay_cause=(r.attributes or {}).get("delay_cause"),
                    short_items=bool(r.short),
                    source=r.source,
                )
            )
    late, missing = count_unused(rows, len(customer_ids))
    aggregator = count_delivery_app(rows, len(customer_ids))

    # Fair use: the engine's own count; the limit is the lowest any brand/location applies.
    org = settings_for(None, None)
    limit = min(
        [org["fair_use_max_grants_30d"]]
        + [s["fair_use_max_grants_30d"] for s in (r.settings for r in rows)]
    )
    usage = [
        fair_use(session, cid, {**org, "fair_use_max_grants_30d": limit}, now)
        for cid in customer_ids
    ]

    stuck = session.scalar(
        select(func.count())
        .select_from(Case)
        .where(Case.status.in_(RUNNING_STATUSES), Case.updated_at < now - RUN_TTL)
    )
    unsettled = session.scalar(
        select(func.count())
        .select_from(RefundOperation)
        .where(RefundOperation.status.in_(UNSETTLED_REFUNDS))
    )
    return TenantFacts(
        business=business,
        latest_order_at=latest,
        orders_window=int(window or 0),
        demo_customers=len(emails),
        customers_found=len(customer_ids),
        unused_late=late,
        unused_missing=missing,
        unused_aggregator=aggregator,
        fair_use=usage,
        stuck_cases=int(stuck or 0),
        unsettled_refunds=int(unsettled or 0),
    )


def gather_growth(session: Session, tenant_id: uuid.UUID, now: datetime) -> GrowthFacts:
    """The growth job's own read path (app.modules.growth.signals: data_as_of, readings), which
    only reads; nothing is stored. The flag comes from the tenant's feature_flags rows, as the
    Growth API checks it, so no tenant is named here."""
    enabled = bool(session.scalar(select(FeatureFlag.enabled).where(FeatureFlag.key == "growth")))
    if not enabled:
        return GrowthFacts(enabled=False)
    as_of = growth_signals.data_as_of(session, tenant_id, now)
    found = growth_signals.readings(session, tenant_id, as_of)
    return GrowthFacts(
        enabled=True, locations=len(found), flagged=sum(1 for r in found if r.flagged)
    )


def db_checks(engine, folders: list[Path], now: datetime) -> list[Check]:
    checks: list[Check] = []
    role_done = False
    for folder in folders:
        cfg = load_tenant(folder)
        emails = [u.email for u in cfg.users if u.role == "customer"]
        tenant_id = tenant_id_for(cfg.slug)
        try:
            with read_only_tenant_session(tenant_id, engine) as session:
                if not role_done:
                    checks.append(role_check(*session.execute(ROLE_QUERY).one()))
                    role_done = True
                    if checks[-1].status == "FAIL":
                        # A role that can bypass RLS would make every count below span all
                        # tenants: stop before any tenant read.
                        return checks
                facts = gather_tenant(session, cfg.slug, emails, now)
                facts = dataclasses.replace(facts, growth=gather_growth(session, tenant_id, now))
        except Exception as exc:  # report and go on; never print the URL or the SQL
            checks.append(
                Check(
                    cfg.slug,
                    "database read",
                    "FAIL",
                    f"failed: {describe_failure(exc)}",
                    "run `make db-check`; seed the tenant if it is missing",
                )  # fmt: skip
            )
            continue
        checks.extend(tenant_checks(facts, now))
    return checks


def _probe_call(s) -> Callable[[str, str], None]:
    from app.llm.providers import get_chat_model

    def call(role: str, provider: str) -> None:
        get_chat_model(role, provider, s).invoke([("human", "Reply with the single word OK.")])

    return call


def run(
    argv: list[str] | None = None,
    *,
    engine=None,
    folders: list[Path] | None = None,
    now: datetime | None = None,
) -> tuple[int, list[Check]]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--probe", action="store_true", help="call each LLM provider once")
    args = parser.parse_args(argv)
    try:
        s = get_settings()
    except ValidationError as exc:
        # Only the messages: pydantic's own text could echo keys or URLs.
        msg = "; ".join(e["msg"] for e in exc.errors())
        checks = [Check(GLOBAL, "settings", "FAIL", f"invalid: {msg}", "fix .env")]
        return 1, checks
    now = now or datetime.now(UTC)
    checks: list[Check] = []
    if engine is None and not s.database_url:
        checks.append(Check(GLOBAL, "database", "FAIL", "DATABASE_URL not set", "set it in .env"))
    else:
        checks.extend(db_checks(engine or get_engine(), folders or tenant_dirs(), now))
    checks.append(chaos_clock_check(s.app_env))
    checks.append(llm_config_check(s))
    if args.probe:
        checks.extend(probe_checks(s, _probe_call(s)))
    return exit_code(checks), checks


def main(argv: list[str] | None = None) -> int:
    code, checks = run(argv)
    print(render(checks))
    return code


if __name__ == "__main__":
    sys.exit(main())
