"""S24: simulated delivery-partner webhooks. Mounted only when APP_ENV is dev or test (elsewhere
every path here is a 404), and every handler checks the environment again.

- POST /webhooks/partners/{source_key}: the receiver. No login: the request is authenticated
  by its HMAC signature (app/engine/partner_inbox.py). Every auth failure is the same 401.
- GET /admin/partner-endpoints, GET /admin/partner-events, POST /admin/partner-sim/send: the
  demo controls, for the tenant's hq_owner only. The simulator builds a synthetic event from the
  tenant's own demo customers and catalogue, signs it and passes the raw bytes and headers to
  the same receiver function in-process (no HTTP call to itself).
"""

import json
import random
import secrets
import threading
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, and_, select
from sqlalchemy.orm import Session

from app.api.deps import get_clock, get_db_engine, get_tenant_context, not_found, tenant_db
from app.api.routes_admin import DEV_ENVS, _hq_ctx_no_session
from app.config import get_settings
from app.core import partner_webhooks as pw
from app.core.db import tenant_session
from app.core.models import (
    CatalogueItem,
    Customer,
    Fulfilment,
    Location,
    LocationBrand,
    PartnerEndpoint,
    PartnerEvent,
    Transaction,
)
from app.core.tenancy import TenantContext
from app.engine import partner_inbox

router = APIRouter(prefix="/webhooks/partners", tags=["partner webhooks (simulated)"])
admin_router = APIRouter(prefix="/admin", tags=["admin (dev only)"])


def _dev_only() -> None:
    if get_settings().app_env not in DEV_ENVS:
        raise not_found()


async def read_capped(request: Request, limit: int) -> bytes | None:
    """The body, read chunk by chunk; None as soon as it passes `limit` bytes, so a large or
    chunked body (no Content-Length) is never read in full before the check."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/{source_key}", dependencies=[Depends(_dev_only)])
async def receive_partner_event(
    source_key: str, request: Request, engine: Engine = Depends(get_db_engine)
) -> JSONResponse:
    """A signed partner event. 200 applied / duplicate / ignored; 401 rejected (no detail)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > pw.MAX_BODY_BYTES:
        return JSONResponse({"status": "rejected"}, status.HTTP_413_CONTENT_TOO_LARGE)
    raw = await read_capped(request, pw.MAX_BODY_BYTES)
    if raw is None:
        return JSONResponse({"status": "rejected"}, status.HTTP_413_CONTENT_TOO_LARGE)
    outcome = await run_in_threadpool(
        partner_inbox.receive, engine, source_key, raw, dict(request.headers)
    )
    return JSONResponse(outcome.body, outcome.http_status)


# --- admin and simulator -----------------------------------------------------------------------


def _hq_only(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    if ctx.role != "hq_owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner only")
    return ctx


class PartnerEndpointOut(BaseModel):
    endpoint_id: uuid.UUID
    source_key: str
    label: str
    location_name: str
    secret: str | None  # dev/test only (the routes do not exist elsewhere)


class PartnerEventOut(BaseModel):
    received_at: datetime
    source_key: str
    type: str | None
    event_id: str | None
    order_ref: str | None
    status: str
    reason: str | None
    order_id: uuid.UUID | None  # the order this event created or touched, when it exists


class SimSendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(pattern=pw.SOURCE_KEY_RE.pattern)
    scenario: pw.Scenario


class SimResult(BaseModel):
    status: str
    reason: str | None = None


class SimSendOut(BaseModel):
    sent: dict
    result: SimResult
    http_status: int


@admin_router.get("/partner-endpoints", dependencies=[Depends(_dev_only)])
def list_partner_endpoints(
    ctx: TenantContext = Depends(_hq_only), db: Session = Depends(tenant_db)
) -> list[PartnerEndpointOut]:
    settings = get_settings()
    rows = db.execute(
        select(PartnerEndpoint, Location.name)
        .join(Location, Location.id == PartnerEndpoint.location_id)
        .where(PartnerEndpoint.disabled_at.is_(None))
        .order_by(PartnerEndpoint.source_key, Location.name)
    )
    show = pw.secret_available(settings.app_env)
    return [
        PartnerEndpointOut(
            endpoint_id=ep.id,
            source_key=ep.source_key,
            label=ep.label,
            location_name=name,
            secret=pw.derive_secret(settings.jwt_secret, ep.id) if show else None,
        )
        for ep, name in rows
    ]


@admin_router.get("/partner-events", dependencies=[Depends(_dev_only)])
def list_partner_events(
    limit: int = Query(20, ge=1, le=100),
    ctx: TenantContext = Depends(_hq_only),
    db: Session = Depends(tenant_db),
) -> list[PartnerEventOut]:
    """The tenant's own newest events (RLS), newest first."""
    rows = db.execute(
        select(PartnerEvent, PartnerEndpoint.source_key, Transaction.id)
        .join(PartnerEndpoint, PartnerEndpoint.id == PartnerEvent.endpoint_id)
        .outerjoin(
            Transaction,
            and_(
                Transaction.source == PartnerEndpoint.source_key,
                Transaction.external_ref == PartnerEvent.order_ref,
            ),
        )
        .order_by(PartnerEvent.received_at.desc(), PartnerEvent.id.desc())
        .limit(limit)
    )
    return [
        PartnerEventOut(
            received_at=ev.received_at,
            source_key=source_key,
            type=ev.type,
            event_id=ev.event_id,
            order_ref=ev.order_ref,
            status=ev.status,
            reason=ev.reason,
            order_id=order_id,
        )
        for ev, source_key, order_id in rows
    ]


# The last raw event sent per (tenant, endpoint), for replay_last. Process memory only: the demo
# replays what it just sent; after a restart there is nothing to replay (409).
_last_sent: dict[tuple[uuid.UUID, uuid.UUID], bytes] = {}
_last_lock = threading.Lock()
_rng = random.Random(secrets.randbits(64))
_rng_lock = threading.Lock()


def _sim_inputs(s: Session, ep: PartnerEndpoint, scenario: str, now: datetime) -> dict:
    """What a scenario needs, read from the tenant's own data (RLS)."""
    out: dict = {}
    if scenario in ("new_order", "bad_signature"):
        refs = list(
            s.scalars(
                select(Customer.external_ref)
                .where(Customer.user_id.is_not(None))
                .order_by(Customer.external_ref)
            )
        ) or list(
            s.scalars(select(Customer.external_ref).order_by(Customer.external_ref).limit(20))
        )
        brands = list(
            s.scalars(
                select(LocationBrand.brand_id)
                .where(LocationBrand.location_id == ep.location_id)
                .order_by(LocationBrand.brand_id)
            )
        )
        with _rng_lock:
            out["customer_ref"] = _rng.choice(refs) if refs else None
            brand = _rng.choice(brands) if brands else None
        items = s.scalars(
            select(CatalogueItem).where(CatalogueItem.brand_id == brand).order_by(CatalogueItem.sku)
        )
        out["catalogue"] = [pw.CatalogueLine(i.sku, i.name, i.price_paise) for i in items]
    elif scenario in pw.FOLLOW_UP_SCENARIOS:
        query = (
            select(Transaction, Fulfilment.promised_at)
            .join(Fulfilment, Fulfilment.transaction_id == Transaction.id)
            .where(
                Transaction.source == ep.source_key,
                Transaction.location_id == ep.location_id,
                Transaction.attributes["partner_endpoint"].astext == str(ep.id),
            )
            .order_by(Transaction.placed_at.desc())
            .limit(1)
        )
        if scenario != "complaint":
            query = query.where(Transaction.status == "placed")
        row = s.execute(query).first()
        if row is not None:
            order, promised = row
            out["target"] = pw.TargetOrder(order.external_ref, order.placed_at, promised)
    return out


@admin_router.post("/partner-sim/send", dependencies=[Depends(_dev_only)])
def simulate_partner_send(
    body: SimSendIn,
    ctx: TenantContext = Depends(_hq_ctx_no_session),
    engine: Engine = Depends(get_db_engine),
    now: datetime = Depends(get_clock),
) -> SimSendOut:
    """Build, sign and deliver one synthetic event through the real receiver. The auth and read
    transactions are closed before the receiver opens its own."""
    settings = get_settings()
    with tenant_session(ctx.tenant_id, engine) as s:
        ep = s.scalar(
            select(PartnerEndpoint)
            .where(PartnerEndpoint.source_key == body.source_key)
            .where(PartnerEndpoint.disabled_at.is_(None))
            .order_by(PartnerEndpoint.created_at, PartnerEndpoint.id)
            .limit(1)
        )
        if ep is None:
            raise not_found()
        ep_id, source_key = ep.id, ep.source_key
        inputs = _sim_inputs(s, ep, body.scenario, now) if body.scenario != "replay_last" else {}
    secret = pw.derive_secret(settings.jwt_secret, ep_id)
    key = (ctx.tenant_id, ep_id)
    signature = "valid"
    if body.scenario == "replay_last":
        with _last_lock:
            raw = _last_sent.get(key)
        if raw is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "nothing to replay yet: send an event first"
            )
        event = json.loads(raw)
    else:
        if body.scenario in ("new_order", "bad_signature") and not (
            inputs.get("customer_ref") and inputs.get("catalogue")
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT, "no demo customer or catalogue item at this location"
            )
        with _rng_lock:
            event = pw.build_scenario_event(
                body.scenario, source_key=source_key, now=now, rng=_rng, **inputs
            )
        raw = pw.encode(event)
    # A partner retry re-signs the same body with a fresh timestamp: replay_last does the same.
    timestamp = int(time.time())
    if body.scenario == "bad_signature":
        signature = "invalid"
        headers = pw.signed_headers(ep_id, secrets.token_hex(32), timestamp, raw)
    else:
        headers = pw.signed_headers(ep_id, secret, timestamp, raw)
    outcome = partner_inbox.receive(engine, source_key, raw, headers)
    if body.scenario not in ("bad_signature", "replay_last"):
        with _last_lock:
            _last_sent[key] = raw
    return SimSendOut(
        sent=pw.sent_summary(
            event,
            endpoint_id=ep_id,
            source_key=source_key,
            scenario=body.scenario,
            signature=signature,
        ),
        result=SimResult(
            status=str(outcome.body.get("status", "rejected")), reason=outcome.body.get("reason")
        ),
        http_status=outcome.http_status,
    )
