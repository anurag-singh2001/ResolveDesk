"""S23.C1/C2: the Channels page. GET /channels and POST /channels/{key}/requests.

hq_owner and franchisee_owner read the catalogue (any other role gets 403, as on Insights). The
catalogue comes from the tenant's vertical pack minus the cards hidden by the channels_hidden
setting; each card's status is computed in app/core/channels.py from evidence the caller may see
(orders in their scope, the connectors the tenant's settings select). Only an hq_owner may send
a "we use this" request; it is saved and audited (contact redacted) and nothing is sent anywhere.
The list of requests is read only by the platform owner (GET /platform/channel-requests).
"""

import re
import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_clock, get_tenant_context, not_found, tenant_db
from app.config import get_settings
from app.connectors.base import registered_connectors
from app.core import audit
from app.core import channels as ch
from app.core import partner_webhooks as pw
from app.core.business_time import business_date
from app.core.models import ChannelRequest, PartnerEndpoint, PartnerEvent, Transaction
from app.core.settings_resolver import effective_settings, tenant_pack
from app.core.tenancy import TenantContext

router = APIRouter(prefix="/channels", tags=["channels"])

CHANNEL_ROLES = frozenset({"hq_owner", "franchisee_owner"})
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{6,18}$")
# Control characters (C0, DEL, C1). The note may keep line breaks and tabs; nothing else may.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CONTROL_IN_NOTE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def require_channels(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
    if ctx.role not in CHANNEL_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner or franchisee_owner only")
    return ctx


class ChannelOut(BaseModel):
    key: str
    name: str
    kind: str
    status: ch.Status
    reads: list[str]
    can_do: list[str]
    cannot_do: list[str]
    business_provides: list[str]
    platform_approval: bool
    partner_app_note: str | None
    last_received_at: datetime | None  # only when connected
    requested_at: datetime | None  # hq_owner only: when this business last asked for it


class ChannelsOut(BaseModel):
    demo: bool  # true wherever "Connected" is impossible (dev, test, demo sign-in)
    channels: list[ChannelOut]


class ChannelRequestIn(BaseModel):
    """No other field is accepted: the page never asks for a password, key or token."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    contact_name: str = Field(min_length=1, max_length=120)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=20)
    note: str = Field(default="", max_length=500)

    @field_validator("contact_name", "contact_email", "contact_phone")
    @classmethod
    def _no_control_characters(cls, v: str | None) -> str | None:
        if v is not None and _CONTROL.search(v):
            raise ValueError("must not contain control characters")
        return v

    @field_validator("note")
    @classmethod
    def _note_has_no_control_characters(cls, v: str) -> str:
        if _CONTROL_IN_NOTE.search(v):
            raise ValueError("must not contain control characters")
        return v

    @model_validator(mode="after")
    def _one_way_to_reach(self) -> "ChannelRequestIn":
        self.contact_email = self.contact_email or None
        self.contact_phone = self.contact_phone or None
        if self.contact_email is None and self.contact_phone is None:
            raise ValueError("give an email or a phone number")
        if self.contact_email is not None and not _EMAIL.match(self.contact_email):
            raise ValueError("email does not look right")
        if self.contact_phone is not None and not _PHONE.match(self.contact_phone):
            raise ValueError("phone number does not look right")
        return self


class ChannelRequestOut(BaseModel):
    channel_key: str
    requested_at: datetime


def _catalogue(db: Session) -> tuple[list, dict]:
    pack = tenant_pack(db)
    settings = effective_settings(db, pack=pack)
    hidden = ch.hidden_keys(settings.get("channels_hidden"))
    return ch.visible_cards(pack.channels, hidden), settings


@router.get("")
def list_channels(
    ctx: TenantContext = Depends(require_channels),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> ChannelsOut:
    cards, settings = _catalogue(db)
    app_settings = get_settings()
    live = ch.live_status_allowed(app_settings.app_env, app_settings.demo_auth)
    seen = db.scalars(select(Transaction.source).where(ctx.visible_orders()).distinct())
    ev = ch.Evidence(
        order_sources_seen=frozenset(seen),
        selected=frozenset(ch.selected_connectors(settings)),
        last_received={},  # no connector is real, so nothing has ever been received
        live_allowed=live,
        simulated_sources=_simulated(db, ctx, app_settings.app_env, now),
    )
    requested: dict[str, datetime] = {}
    if ctx.role == "hq_owner":
        rows = db.execute(
            select(ChannelRequest.channel_key, func.max(ChannelRequest.created_at)).group_by(
                ChannelRequest.channel_key
            )
        )
        requested = {key: at for key, at in rows}
    registry = registered_connectors()
    out = []
    for card in cards:
        state, last = ch.channel_status(card, registry, ev)
        out.append(
            ChannelOut(
                key=card.key,
                name=card.name,
                kind=card.kind,
                status=ch.check_honest(state, live),
                reads=card.reads,
                can_do=card.can_do,
                cannot_do=card.cannot_do,
                business_provides=card.business_provides,
                platform_approval=card.platform_approval,
                partner_app_note=ch.PARTNER_APP_NOTE if card.kind == "delivery_app" else None,
                last_received_at=last,
                requested_at=requested.get(card.key),
            )
        )
    return ChannelsOut(demo=not live, channels=out)


def _simulated(db: Session, ctx: TenantContext, app_env: str, now: datetime) -> frozenset[str]:
    """S24: delivery apps whose simulated endpoint applied an event in the last 24 hours, at a
    location the caller may see. Only in dev and test, where the simulator exists."""
    if not pw.secret_available(app_env):
        return frozenset()
    last = func.max(PartnerEvent.received_at).filter(PartnerEvent.status == "applied")
    rows = db.execute(
        select(
            PartnerEndpoint.source_key,
            PartnerEndpoint.location_id,
            PartnerEndpoint.disabled_at,
            last,
        )
        .outerjoin(PartnerEvent, PartnerEvent.endpoint_id == PartnerEndpoint.id)
        .group_by(PartnerEndpoint.id)
    )
    activity = [
        ch.EndpointActivity(source, location, disabled is None, at)
        for source, location, disabled, at in rows
    ]
    return ch.simulated_sources(activity, max(now, datetime.now(UTC)), ctx.can_see_location)


@router.post("/{key}/requests", status_code=status.HTTP_201_CREATED)
def request_channel(
    key: str,
    body: ChannelRequestIn,
    response: Response,
    ctx: TenantContext = Depends(require_channels),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> ChannelRequestOut:
    """One request per channel per business day: a repeat returns the saved one (200) and
    stores nothing, so the form cannot be used to flood the platform list."""
    if ctx.role != "hq_owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner only")
    cards, settings = _catalogue(db)
    if key not in {c.key for c in cards}:
        raise not_found()
    day = business_date(now, settings)
    existing = _request_on(db, key, day)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return ChannelRequestOut(channel_key=key, requested_at=existing.created_at)
    row = ChannelRequest(
        id=uuid.uuid4(),
        tenant_id=ctx.tenant_id,
        channel_key=key,
        contact_name=body.contact_name,
        contact_email=body.contact_email,
        contact_phone=body.contact_phone,
        note=body.note,
        request_day=day,
        created_by=ctx.user_id,
    )
    try:
        with db.begin_nested():  # a concurrent repeat hits the unique (channel, day) key
            db.add(row)
            db.flush()
    except IntegrityError:
        existing = _request_on(db, key, day)
        if existing is None:
            raise
        response.status_code = status.HTTP_200_OK
        return ChannelRequestOut(channel_key=key, requested_at=existing.created_at)
    # The redactor replaces every name, email, phone and note value before it is stored.
    audit.record(
        db,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event="channel.requested",
        entity_type="channel_request",
        entity_id=row.id,
        payload={
            "channel_key": key,
            "contact_name": body.contact_name,
            "contact_email": body.contact_email,
            "contact_phone": body.contact_phone,
            "note": body.note,
        },
    )
    db.flush()
    db.refresh(row)
    return ChannelRequestOut(channel_key=key, requested_at=row.created_at)


def _request_on(db: Session, key: str, day: date) -> ChannelRequest | None:
    return db.scalar(
        select(ChannelRequest).where(
            ChannelRequest.channel_key == key, ChannelRequest.request_day == day
        )
    )
