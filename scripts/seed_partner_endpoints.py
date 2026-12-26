"""Hand-run, dev only: add SIMULATED delivery-partner webhook endpoints (S24).

    APP_ENV=dev uv run python -m scripts.seed_partner_endpoints

For every tenant folder (no tenant is named here): one endpoint per delivery-app card in the
tenant's channel catalogue whose key is also an aggregator order source, at the tenant's first
location (by slug). Additive and idempotent: a source that already has an endpoint is skipped,
nothing is updated or deleted, and a second run adds 0 rows.

The app role may only read partner_endpoints, so this writes as the maintenance role
(MAINT_DATABASE_URL; RLS still applies to it). No secret is stored: GET
/admin/partner-endpoints derives it in dev and test. Refuses unless APP_ENV is dev, local or
test, and when CI is set.
"""

import os
import sys
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import select

from app.config import get_settings
from app.core import channels as ch
from app.core.db import get_engine, tenant_session
from app.core.models import Location, PartnerEndpoint
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import load_tenant, tenant_dirs
from app.core.verticals import ChannelCard
from app.engine.partner_inbox import partner_card
from scripts.seed_recent_activity import refusal

LABEL_SUFFIX = "test endpoint (simulated)"


@dataclass(frozen=True)
class PlannedEndpoint:
    source_key: str
    label: str


def plan_endpoints(
    cards: list[ChannelCard], settings: Mapping, existing: set[str]
) -> list[PlannedEndpoint]:
    """Which endpoints to add: a webhook-capable card (partner_card) with no endpoint yet."""
    out = []
    for card in cards:
        if card.key in existing or partner_card(cards, settings, card.key) is None:
            continue
        out.append(PlannedEndpoint(card.key, f"{card.name} {LABEL_SUFFIX}"[:80]))
    return out


def seed_tenant(engine, slug: str) -> str:
    tenant_id = tenant_id_for(slug)
    with tenant_session(tenant_id, engine) as s:
        location = s.scalar(select(Location).order_by(Location.slug).limit(1))
        if location is None:
            return f"{slug}: skipped (no location; run make seed first)"
        pack = tenant_pack(s)
        settings = effective_settings(s, location_id=location.id, pack=pack)
        cards = ch.visible_cards(pack.channels, ch.hidden_keys(settings.get("channels_hidden")))
        existing = set(s.scalars(select(PartnerEndpoint.source_key)))
        plan = plan_endpoints(cards, settings, existing)
        for p in plan:
            s.add(
                PartnerEndpoint(
                    id=uuid.uuid4(),  # opaque: never derived from the tenant or source
                    tenant_id=tenant_id,
                    source_key=p.source_key,
                    location_id=location.id,
                    label=p.label,
                )
            )
    added = ", ".join(p.source_key for p in plan) or "none"
    return f"{slug}: partner endpoints added: {added} ({len(existing)} already present)"


def main() -> int:
    settings = get_settings()
    if reason := refusal(settings.app_env, os.environ.get("CI")):
        print(reason, file=sys.stderr)
        return 2
    if not settings.maint_database_url:
        print(
            "refused: MAINT_DATABASE_URL is not set (the app role may not write)", file=sys.stderr
        )
        return 2
    engine = get_engine(settings.maint_database_url)
    for folder in tenant_dirs():
        print(seed_tenant(engine, load_tenant(folder).slug))
    return 0


if __name__ == "__main__":
    sys.exit(main())
