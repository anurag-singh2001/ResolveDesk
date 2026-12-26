"""S24: the simulated delivery-partner webhook receiver, shared by the HTTP route and the
in-process simulator (POST /admin/partner-sim/send), so the demo runs the very same checks.

Order of checks, each answered without detail:

1. Not dev/test: 404 (the signing secret exists only there).
2. Body over 32 KB: 413. A source key that is not a slug: 404.
3. Headers missing or malformed, endpoint unknown or disabled: 401, nothing logged.
4. Endpoint's source differs from the path, bad signature, timestamp skew over 300 s: 401, logged
   for that endpoint with a reason code (source_mismatch, bad_signature, stale_timestamp).
5. The source is not a delivery-app card in the tenant's catalogue that also counts as an
   aggregator source: 404 (so a case on these orders is always refused a refund).
6. Body is not a valid event: 422, logged as `invalid`.
7. One short transaction: a known event key gives `duplicate` (logged, nothing changes); else
   the event is applied or ignored with a reason, logged, and audited when applied.

The tenant always comes from the endpoint row (through partner_endpoint_lookup), never from the
body. No network call is made anywhere here.
"""

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import audit
from app.core import channels as ch
from app.core import partner_webhooks as pw
from app.core.db import tenant_session
from app.core.models import (
    CatalogueItem,
    Customer,
    Fulfilment,
    LineItem,
    LocationBrand,
    PartnerEvent,
    Payment,
    Transaction,
)
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.verticals import ChannelCard, VerticalPack
from app.engine.eligibility import PARTNER_COLLECTED_METHOD, aggregator_sources

log = logging.getLogger(__name__)

REJECTED = {"status": "rejected"}
DEFAULT_FULFILMENT_KIND = "delivery"
PARTNER_PAYMENT_METHOD = PARTNER_COLLECTED_METHOD  # collected by the partner app, never by us
SIM_MARKER = "partner_sim"


@dataclass(frozen=True)
class Endpoint:
    id: uuid.UUID
    tenant_id: uuid.UUID
    source_key: str
    location_id: uuid.UUID


@dataclass(frozen=True)
class Outcome:
    http_status: int
    body: dict


def _rejected() -> Outcome:
    return Outcome(401, dict(REJECTED))


def lookup_endpoint(engine: Engine, endpoint_id: uuid.UUID) -> Endpoint | None:
    """The endpoint's tenant, before any tenant is set: only through the narrow SECURITY DEFINER
    function (migration 0042). Disabled endpoints count as unknown."""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT tenant_id, source_key, location_id, disabled "
                "FROM partner_endpoint_lookup(:endpoint)"
            ),
            {"endpoint": endpoint_id},
        ).first()
        conn.rollback()
    if row is None or row.disabled:
        return None
    return Endpoint(endpoint_id, row.tenant_id, row.source_key, row.location_id)


def partner_card(
    cards: list[ChannelCard], settings: Mapping, source_key: str
) -> ChannelCard | None:
    """The catalogue card a webhook source must match: a visible delivery-app card whose key is
    also an aggregator order source (so the engine never refunds these orders). Else None."""
    if source_key not in aggregator_sources(dict(settings)):
        return None
    for card in cards:
        if card.key == source_key and card.kind == "delivery_app":
            return card
    return None


def _catalogue(s: Session, ep: Endpoint) -> tuple[VerticalPack, ChannelCard | None]:
    pack = tenant_pack(s)
    settings = effective_settings(s, location_id=ep.location_id, pack=pack)
    cards = ch.visible_cards(pack.channels, ch.hidden_keys(settings.get("channels_hidden")))
    return pack, partner_card(cards, settings, ep.source_key)


def _log(
    s: Session,
    ep: Endpoint,
    status: str,
    *,
    reason: str | None = None,
    event=None,
    summary: dict | None = None,
) -> PartnerEvent:
    row = PartnerEvent(
        id=uuid.uuid4(),
        tenant_id=ep.tenant_id,
        endpoint_id=ep.id,
        event_id=event.event_id if event is not None else None,
        type=event.type if event is not None else None,
        status=status,
        reason=reason,
        order_ref=event.order.ref if event is not None else None,
        summary=summary or {},
    )
    s.add(row)
    s.flush()
    return row


# Log caps: unauthenticated requests and repeated copies must not grow the log without bound.
REJECT_LOG_PER_MINUTE = 20  # rejected rows per endpoint per minute; past it, 401 without a row
DUPLICATE_LOG_MAX = 3  # duplicate rows per (endpoint, event_id); later copies are not logged
# Unique constraints an event's transaction can hit when a concurrent request wins the race.
EVENT_KEY_CONSTRAINT = "uq_partner_events_event"
ORDER_REF_CONSTRAINT = "uq_transactions_source_ref"


def _recent_rejections(s: Session, ep: Endpoint) -> int:
    return int(
        s.scalar(
            select(func.count())
            .select_from(PartnerEvent)
            .where(
                PartnerEvent.endpoint_id == ep.id,
                PartnerEvent.status == "rejected",
                PartnerEvent.received_at >= func.now() - timedelta(minutes=1),
            )
        )
    )


def _duplicates_logged(s: Session, ep: Endpoint, event_id: str) -> int:
    return int(
        s.scalar(
            select(func.count())
            .select_from(PartnerEvent)
            .where(
                PartnerEvent.endpoint_id == ep.id,
                PartnerEvent.event_id == event_id,
                PartnerEvent.status == "duplicate",
            )
        )
    )


def _log_rejection(engine: Engine, ep: Endpoint, reason: str) -> None:
    """Log a rejection for a known endpoint, at most REJECT_LOG_PER_MINUTE a minute. Never
    raises: the caller answers the same 401 whether or not the row was written."""
    try:
        with tenant_session(ep.tenant_id, engine) as s:
            if _recent_rejections(s, ep) < REJECT_LOG_PER_MINUTE:
                _log(s, ep, "rejected", reason=reason)
    except Exception as exc:  # a log failure must never turn a 401 into a 500
        log.warning("partner rejection not logged: %s", type(exc).__name__)


def _lock_duplicates(s: Session, ep: Endpoint, event_id: str) -> None:
    """Serialise duplicate logging for one (endpoint, event id) until this transaction ends, so
    copies that arrive together count each other's committed rows and the cap holds."""
    s.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"partner-dup:{ep.id}:{event_id}"}
    )


def _log_duplicate(s: Session, ep: Endpoint, event, summary: dict) -> None:
    _lock_duplicates(s, ep, event.event_id)
    if _duplicates_logged(s, ep, event.event_id) < DUPLICATE_LOG_MAX:
        _log(s, ep, "duplicate", event=event, summary=summary)


def _constraint(exc: IntegrityError) -> str | None:
    """The violated constraint's name (psycopg diagnostics), or None."""
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    return getattr(diag, "constraint_name", None)


def _known_event(s: Session, ep: Endpoint, event_id: str) -> bool:
    return (
        s.scalar(
            select(func.count())
            .select_from(PartnerEvent)
            .where(
                PartnerEvent.endpoint_id == ep.id,
                PartnerEvent.event_id == event_id,
                PartnerEvent.status.in_(("applied", "ignored")),
            )
        )
        > 0
    )


def _ref_taken(s: Session, ep: Endpoint, ref: str) -> bool:
    """Any order of the tenant already has this source and ref (the unique key)."""
    return (
        s.scalar(
            select(func.count())
            .select_from(Transaction)
            .where(Transaction.source == ep.source_key, Transaction.external_ref == ref)
        )
        > 0
    )


def order_query(ep: Endpoint, ref: str):
    """The order a follow-up event may touch: created by THIS endpoint's webhook, at its
    location, locked FOR UPDATE so concurrent follow-ups (delivered vs cancelled) serialise.
    Seeded orders and other locations' orders are never matched."""
    return (
        select(Transaction)
        .where(
            Transaction.source == ep.source_key,
            Transaction.external_ref == ref,
            Transaction.location_id == ep.location_id,
            Transaction.attributes["partner_endpoint"].astext == str(ep.id),
        )
        .with_for_update()
    )


def _order(s: Session, ep: Endpoint, ref: str) -> Transaction | None:
    return s.scalar(order_query(ep, ref))


def _fulfilment(s: Session, order: Transaction) -> Fulfilment | None:
    return s.scalar(select(Fulfilment).where(Fulfilment.transaction_id == order.id))


# --- applying one event (inside the event's transaction) -------------------------------------


def _apply_placed(s: Session, ep: Endpoint, pack: VerticalPack, event) -> tuple[str, str | None]:
    o = event.order
    if _ref_taken(s, ep, o.ref):
        return "ignored", "order_exists"
    customer = s.scalar(select(Customer).where(Customer.external_ref == o.customer_ref))
    if customer is None:
        return "ignored", "unknown_customer"
    skus = {i.sku for i in o.items}
    by_sku = select(CatalogueItem.sku, CatalogueItem.brand_id).where(CatalogueItem.sku.in_(skus))
    brand_of = {sku: brand for sku, brand in s.execute(by_sku)}
    if set(brand_of) != skus:
        return "ignored", "unknown_item"
    # One order belongs to one brand: the first item's. A partner order may mix brands that one
    # kitchen serves (a terminal demo picks SKUs freely); every brand must be served here.
    brand_id = brand_of[o.items[0].sku]
    served = set(
        s.scalars(
            select(LocationBrand.brand_id).where(
                LocationBrand.location_id == ep.location_id,
                LocationBrand.brand_id.in_(set(brand_of.values())),
            )
        )
    )
    if served != set(brand_of.values()):
        return "ignored", "brand_not_at_location"
    order_id = uuid.uuid4()
    s.add(
        Transaction(
            id=order_id,
            tenant_id=ep.tenant_id,
            customer_id=customer.id,
            brand_id=brand_id,
            location_id=ep.location_id,
            source=ep.source_key,
            external_ref=o.ref,
            placed_at=event.occurred_at,
            total_paise=o.total_paise,
            status="placed",
            attributes={"synthetic": SIM_MARKER, "partner_endpoint": str(ep.id)},
        )
    )
    s.flush()  # children reference the order (composite foreign keys)
    for item in o.items:
        s.add(
            LineItem(
                tenant_id=ep.tenant_id,
                transaction_id=order_id,
                sku=item.sku,
                name=item.name,
                quantity=item.qty,
                quantity_fulfilled=item.qty,
                unit_price_paise=item.unit_paise,
                total_paise=item.unit_paise * item.qty,
            )
        )
    if o.total_paise > 0:
        s.add(
            Payment(
                tenant_id=ep.tenant_id,
                transaction_id=order_id,
                method=PARTNER_PAYMENT_METHOD,
                amount_paise=o.total_paise,
                status="captured",
                provider_reference=f"{ep.source_key}:{o.ref}"[:64],
                captured_at=event.occurred_at,
            )
        )
    s.add(
        Fulfilment(
            tenant_id=ep.tenant_id,
            transaction_id=order_id,
            kind=pack.fulfilment_kinds.get(ep.source_key, DEFAULT_FULFILMENT_KIND),
            promised_at=o.promised_at,
            completed_at=None,
            status="pending",
            attributes={},
        )
    )
    return "applied", None


def _apply_follow_up(s: Session, ep: Endpoint, event) -> tuple[str, str | None]:
    order = _order(s, ep, event.order.ref)
    if order is None:
        return "ignored", "unknown_order"
    if isinstance(event, pw.ComplaintRaised):
        return "applied", None  # recorded only: the partner app handles refunds and replies
    if order.status == "cancelled":
        return "ignored", "order_cancelled"
    fulfilment = _fulfilment(s, order)
    if order.status == "completed" or (fulfilment and fulfilment.status == "completed"):
        return "ignored", "already_delivered"
    if isinstance(event, pw.OrderDelivered):
        if event.order.delivered_at < order.placed_at:
            return "ignored", "out_of_order"
        order.status = "completed"
        if fulfilment is not None:
            fulfilment.status = "completed"
            fulfilment.completed_at = event.order.delivered_at
        return "applied", None
    order.status = "cancelled"
    if fulfilment is not None:
        fulfilment.status = "cancelled"
    return "applied", None


def _apply(s: Session, ep: Endpoint, pack: VerticalPack, event) -> tuple[str, str | None]:
    if isinstance(event, pw.OrderPlaced):
        return _apply_placed(s, ep, pack, event)
    return _apply_follow_up(s, ep, event)


def _audit(s: Session, ep: Endpoint, row: PartnerEvent, event) -> None:
    audit.record(
        s,
        ep.tenant_id,
        actor_type="system",
        actor_id=f"partner_endpoint:{ep.id}",
        event="partner_event.applied",
        entity_type="partner_event",
        entity_id=row.id,
        payload={
            "simulated": True,
            "source_key": ep.source_key,
            "type": event.type,
            "event_id": event.event_id,
            "order_ref": event.order.ref,
        },
    )


def _record(engine: Engine, ep: Endpoint, pack: VerticalPack, event) -> Outcome:
    summary = pw.event_summary(event)
    with tenant_session(ep.tenant_id, engine) as s:
        if _known_event(s, ep, event.event_id):
            _log_duplicate(s, ep, event, summary)
            return Outcome(200, {"status": "duplicate"})
        try:
            with s.begin_nested():
                status, reason = _apply(s, ep, pack, event)
                row = _log(s, ep, status, reason=reason, event=event, summary=summary)
                if status == "applied":
                    _audit(s, ep, row, event)
                    s.flush()
        except IntegrityError as exc:
            # A concurrent request won the event key or the order ref; nothing of ours was kept.
            # Any other integrity error is a bug and is raised.
            name = _constraint(exc)
            if name == EVENT_KEY_CONSTRAINT and _known_event(s, ep, event.event_id):
                _log_duplicate(s, ep, event, summary)
                return Outcome(200, {"status": "duplicate"})
            if name != ORDER_REF_CONSTRAINT:
                raise
            # The order ref was taken by a request that has committed. If that request carried this
            # same event, this copy is a duplicate; logging it as `ignored` would hit the event key.
            if _known_event(s, ep, event.event_id):
                _log_duplicate(s, ep, event, summary)
                return Outcome(200, {"status": "duplicate"})
            status, reason = "ignored", "conflict"  # two different events raced for one order ref
            try:
                with s.begin_nested():
                    _log(s, ep, status, reason=reason, event=event, summary=summary)
            except IntegrityError as log_exc:
                # A copy of this event committed between the check and the log write.
                if _constraint(log_exc) != EVENT_KEY_CONSTRAINT:
                    raise
                _log_duplicate(s, ep, event, summary)
                return Outcome(200, {"status": "duplicate"})
    body = {"status": status}
    if reason:
        body["reason"] = reason
    return Outcome(200, body)


# --- entry point -------------------------------------------------------------------------------


def receive(
    engine: Engine,
    source_key: str,
    raw: bytes,
    headers: Mapping[str, str],
    *,
    now: datetime | None = None,
) -> Outcome:
    """Handle one webhook request. `raw` is the exact body that was signed."""
    settings = get_settings()
    if not pw.secret_available(settings.app_env):
        return Outcome(404, {"detail": "not found"})
    if len(raw) > pw.MAX_BODY_BYTES:
        return Outcome(413, dict(REJECTED))
    if not pw.SOURCE_KEY_RE.match(source_key):
        return Outcome(404, {"detail": "not found"})
    signed = pw.read_headers(headers)
    if signed is None:
        return _rejected()
    ep = lookup_endpoint(engine, signed.endpoint_id)
    if ep is None:
        return _rejected()  # unknown endpoints are not logged
    if ep.source_key != source_key:
        _log_rejection(engine, ep, "source_mismatch")
        return _rejected()
    secret = pw.derive_secret(settings.jwt_secret, ep.id)
    if not pw.signature_valid(secret, signed.timestamp, raw, signed.signature):
        _log_rejection(engine, ep, "bad_signature")
        return _rejected()
    now_unix = int((now or datetime.now(UTC)).timestamp())
    if not pw.timestamp_fresh(signed.timestamp, now_unix):
        _log_rejection(engine, ep, "stale_timestamp")
        return _rejected()
    with tenant_session(ep.tenant_id, engine) as s:
        pack, card = _catalogue(s, ep)
    if card is None:
        return Outcome(404, {"detail": "not found"})
    try:
        event = pw.parse_event(raw)
    except pw.InvalidEvent:
        try:
            with tenant_session(ep.tenant_id, engine) as s:
                _log(s, ep, "invalid", reason="schema")
        except Exception as exc:  # the caller still gets the 422
            log.warning("partner invalid event not logged: %s", type(exc).__name__)
        return Outcome(422, {"status": "invalid", "reason": "schema"})
    return _record(engine, ep, pack, event)
