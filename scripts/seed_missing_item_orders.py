"""Hand-run, dev only: add synthetic orders with one item short, so staff flows can be tested.

    APP_ENV=dev uv run python -m scripts.seed_missing_item_orders [--count 2]

For every tenant folder (no tenant is named here), takes the first demo customer, copies their
newest order's lines, and writes ``--count`` new completed orders placed two hours ago, with the
priciest line one unit short. A missing-item report on such an order leads to a refund proposal
that waits for a person, which browser scenarios B3 (reject, switch remedy) and B4 (payment
timeout) need. Existing seeded orders resolve to auto-approved vouchers instead.

Idempotent: ids are uuid5 of tenant and label and external refs start with ``DMISS-``; rows that
already exist are skipped. Writes only transactions, line items, payments and fulfilments through
the app role (RLS on). No cases, proposals or money movement. Refuses unless APP_ENV=dev.
"""

import argparse
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import get_settings
from app.core.db import get_engine, tenant_session
from app.core.models import Customer, Fulfilment, LineItem, Payment, Transaction, User
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import load_tenant, tenant_dirs

_NS = uuid.UUID("5d0a1c10-0000-4000-8000-00000000d155")
REF_PREFIX = "DMISS-"


def refusal(app_env: str) -> str | None:
    """Why the script must not run, or None."""
    if app_env != "dev":
        return f"refused: APP_ENV={app_env} (synthetic orders are written in dev only)"
    return None


def _id(tenant_id: uuid.UUID, label: str) -> uuid.UUID:
    return uuid.uuid5(_NS, f"{tenant_id}/{label}")


@dataclass(frozen=True)
class Line:
    sku: str
    name: str
    quantity: int
    unit_price_paise: int


def short_lines(lines: list[Line]) -> list[tuple[Line, int]]:
    """(line, quantity_fulfilled) with the priciest line one unit short. Pure."""
    if not lines:
        raise ValueError("a template order needs at least one line")
    short = max(range(len(lines)), key=lambda i: (lines[i].unit_price_paise, -i))
    return [(ln, ln.quantity - 1 if i == short else ln.quantity) for i, ln in enumerate(lines)]


def order_rows(
    tenant_id: uuid.UUID, n: int, template: Transaction, lines: list[Line], kind: str, now: datetime
) -> dict[str, list[dict]]:
    """The rows for synthetic order ``n``. Pure: no database."""
    order_id = _id(tenant_id, f"order-{n}")
    placed = now - timedelta(hours=2)
    planned = short_lines(lines)
    total = sum(ln.unit_price_paise * ln.quantity for ln, _ in planned)
    return {
        "transactions": [
            {
                "id": order_id,
                "tenant_id": tenant_id,
                "customer_id": template.customer_id,
                "brand_id": template.brand_id,
                "location_id": template.location_id,
                "source": template.source,
                "external_ref": f"{REF_PREFIX}{n:03d}",
                "placed_at": placed,
                "total_paise": total,
                "status": "completed",
                "attributes": {"synthetic": "missing_item_fixture"},
            }
        ],
        "line_items": [
            {
                "id": _id(tenant_id, f"line-{n}-{k}"),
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
                "id": _id(tenant_id, f"payment-{n}"),
                "tenant_id": tenant_id,
                "transaction_id": order_id,
                "method": "upi",
                "amount_paise": total,
                "status": "captured",
                "provider_reference": f"PAY-DMISS-{_id(tenant_id, f'payref-{n}').hex[:12]}",
                "captured_at": placed,
            }
        ],
        "fulfilments": [
            {
                "id": _id(tenant_id, f"fulfilment-{n}"),
                "tenant_id": tenant_id,
                "transaction_id": order_id,
                "kind": kind,
                "promised_at": placed + timedelta(minutes=35),
                "completed_at": placed + timedelta(minutes=32),
                "status": "completed",
                "attributes": {},
            }
        ],
    }


MODELS = {
    "transactions": Transaction,
    "line_items": LineItem,
    "payments": Payment,
    "fulfilments": Fulfilment,
}


def seed_tenant(engine, folder, count: int, now: datetime) -> str:
    cfg = load_tenant(folder)
    tenant_id = tenant_id_for(cfg.slug)
    customer_user = next((u for u in cfg.users if u.role == "customer"), None)
    if customer_user is None:
        return f"{cfg.slug}: skipped (no demo customer)"
    with tenant_session(tenant_id, engine) as s:
        user = s.scalar(select(User).where(User.email == customer_user.email))
        customer = user and s.scalar(select(Customer).where(Customer.user_id == user.id))
        if customer is None:
            return f"{cfg.slug}: skipped (demo customer not seeded)"
        template = s.scalar(
            select(Transaction)
            .where(
                Transaction.customer_id == customer.id,
                ~Transaction.external_ref.startswith(REF_PREFIX),
            )
            .order_by(Transaction.placed_at.desc())
            .limit(1)
        )
        if template is None:
            return f"{cfg.slug}: skipped (demo customer has no order to copy)"
        lines = [
            Line(li.sku, li.name, li.quantity, li.unit_price_paise)
            for li in s.scalars(select(LineItem).where(LineItem.transaction_id == template.id))
        ]
        kind = (
            s.scalar(select(Fulfilment.kind).where(Fulfilment.transaction_id == template.id))
            or "delivery"
        )
        added = 0
        for n in range(1, count + 1):
            rows = order_rows(tenant_id, n, template, lines, kind, now)
            if s.get(Transaction, rows["transactions"][0]["id"]) is not None:
                continue
            for table in ("transactions", "line_items", "payments", "fulfilments"):
                s.add_all(MODELS[table](**row) for row in rows[table])
                s.flush()
            added += 1
    return f"{cfg.slug}: {added} added, {count - added} already present ({customer_user.name})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=2)
    args = parser.parse_args(argv)
    if not 1 <= args.count <= 20:
        print("--count must be between 1 and 20", file=sys.stderr)
        return 2
    if reason := refusal(get_settings().app_env):
        print(reason, file=sys.stderr)
        return 2
    engine = get_engine()
    now = datetime.now(UTC)
    for folder in tenant_dirs():
        print(seed_tenant(engine, folder, args.count, now))
    return 0


if __name__ == "__main__":
    sys.exit(main())
