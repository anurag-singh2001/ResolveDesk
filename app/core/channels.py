"""Channels page (S23.C1): the systems a business may already use, each with one honest status.

The catalogue (names, wording, which order sources and connectors serve a system) lives in the
vertical pack. This module only decides the status, from evidence:

- connected: a connector marked real, selected in the tenant's settings, with a last-received
  time. Never in dev, test or a demo-auth deployment (`live_status_allowed`), and no connector
  is real today, so it cannot appear at all yet.
- simulated (S24): a delivery app whose SIMULATED webhook endpoint (enabled, in the caller's
  scope) applied at least one event in the last 24 hours. Labelled as a test endpoint, never a
  live connection; computed only in dev and test, where the simulator exists.
- demo_data: the tenant has orders from this system, or its demo traffic runs through a mock
  connector that serves it. Everything today is seeded or mocked.
- needs_approval: the pack says the system's owner must also agree to live data.
- ready_to_set_up: a real connector exists but the tenant has not set it up. None exists today.
- available_on_request: anything else, including a system served only by a mock (owner
  decision 2026-12-25: never "Ready to set up" while the connector is only a mock).
"""

import logging
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from app.connectors.base import Connector
from app.core.verticals import ChannelCard

Status = Literal[
    "connected",
    "simulated",
    "demo_data",
    "needs_approval",
    "ready_to_set_up",
    "available_on_request",
]

log = logging.getLogger(__name__)

CONNECTOR_KINDS = ("payment", "messaging", "orders", "vouchers")
LIVE_ENVS = frozenset({"prod"})
# Shown on every delivery-app card, from code so a pack or tenant cannot drop it.
PARTNER_APP_NOTE = (
    "Refunds and complaints for orders placed in this app stay in the partner app. "
    "ResolveDesk does not refund those orders."
)


class DishonestStatus(RuntimeError):
    """A status that must never be shown here (e.g. connected in a demo deployment)."""


def live_status_allowed(app_env: str, demo_auth: bool) -> bool:
    """Only a production deployment without demo sign-in may ever say "Connected"."""
    return app_env in LIVE_ENVS and not demo_auth


def selected_connectors(settings: Mapping[str, Any]) -> set[str]:
    """Connector names the tenant's effective settings select (`<kind>_connector`)."""
    return {
        str(settings[f"{kind}_connector"])
        for kind in CONNECTOR_KINDS
        if settings.get(f"{kind}_connector")
    }


@dataclass(frozen=True)
class Evidence:
    order_sources_seen: frozenset[str]
    selected: frozenset[str]
    # connector name -> when it last received real data; empty while no connector is real.
    last_received: Mapping[str, datetime]
    live_allowed: bool
    # Delivery-app sources with a simulated endpoint that applied an event recently (S24).
    simulated_sources: frozenset[str] = frozenset()


SIMULATED_WINDOW = timedelta(hours=24)
SIMULATED_NOTE = "Receiving simulated events from a test endpoint. Not a live connection."


@dataclass(frozen=True)
class EndpointActivity:
    """One simulated partner endpoint, as the Channels page sees it."""

    source_key: str
    location_id: uuid.UUID
    enabled: bool
    last_applied_at: datetime | None


def simulated_sources(
    endpoints: Iterable[EndpointActivity], now: datetime, visible: Callable[[uuid.UUID], bool]
) -> frozenset[str]:
    """Sources with an enabled endpoint at a location the caller may see and an applied event
    in the last 24 hours (SIMULATED_WINDOW). Anything else is not "simulated"."""
    return frozenset(
        e.source_key
        for e in endpoints
        if e.enabled
        and e.last_applied_at is not None
        and now - SIMULATED_WINDOW <= e.last_applied_at <= now + timedelta(minutes=5)
        and visible(e.location_id)
    )


def channel_status(
    card: ChannelCard, registry: Mapping[str, type[Connector]], ev: Evidence
) -> tuple[Status, datetime | None]:
    """The card's status and, only when connected, the last time real data arrived."""
    known = [registry[n] for n in card.connectors if n in registry]
    real = [c for c in known if c.real]
    if ev.live_allowed:
        times = [
            ev.last_received[c.name]
            for c in real
            if c.name in ev.selected and ev.last_received.get(c.name) is not None
        ]
        if times:
            return "connected", max(times)
    if card.kind == "delivery_app" and card.key in ev.simulated_sources:
        return "simulated", None
    if set(card.order_sources) & ev.order_sources_seen or any(
        not c.real and c.name in ev.selected for c in known
    ):
        return "demo_data", None
    if card.platform_approval:
        return "needs_approval", None
    if real:
        return "ready_to_set_up", None
    return "available_on_request", None


def check_honest(status: Status, live_allowed: bool) -> Status:
    """Last guard before a status leaves the server: never "connected" outside live."""
    if status == "connected" and not live_allowed:
        raise DishonestStatus("connected is never shown in dev, test or demo")
    return status


def hidden_keys(value: Any) -> list[str]:
    """`channels_hidden` as a list of strings. Anything else (a bare string, a number, a list
    with a non-string) is ignored with a warning, so a bad setting shows every card, never a 500."""
    if value is None:
        return []
    if isinstance(value, list) and all(isinstance(k, str) for k in value):
        return value
    log.warning("channels_hidden ignored: expected a list of strings, got %s", type(value).__name__)
    return []


def visible_cards(cards: Collection[ChannelCard], hidden: Collection[str]) -> list[ChannelCard]:
    """The pack's cards minus those the tenant hid (channels_hidden); unknown keys are ignored."""
    gone = {str(k) for k in hidden}
    return [c for c in cards if c.key not in gone]
