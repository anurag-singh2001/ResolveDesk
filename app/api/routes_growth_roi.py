"""Offer ROI (S11.3b). Everything here is read only except POST /growth/spend, the one manual
entry (hq_owner, audited). Scope follows the campaign routes: a campaign outside the caller's
locations, or in another tenant (RLS), is a 404. Revenue is aggregate per arm; no customer ids,
names or phones leave this route.
"""

import re
import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_clock, not_found, tenant_db
from app.api.routes_growth import require_growth
from app.core import audit
from app.core.models import Campaign, CampaignMember, ManualSpend, PlaybookEntry
from app.core.settings_resolver import effective_settings
from app.core.tenancy import TenantContext
from app.modules.growth import campaigns as camp
from app.modules.growth.roi import roi_report

router = APIRouter(prefix="/growth", tags=["growth"])

UNVERIFIED = "entered by hand, not verified"
MAX_SPEND_PAISE = 10**12  # Rs 10,000 crore: far above any real spend, far below bigint
SPEND_YEARS = 5  # dates must be within this many years of today
_CHANNEL = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


@router.get("/campaigns/{campaign_id}/roi")
def campaign_roi(
    campaign_id: uuid.UUID,
    ctx: TenantContext = Depends(require_growth),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> dict:
    try:
        c = camp.load_campaign(db, ctx, campaign_id)
    except camp.NotFound:
        raise not_found() from None
    entry = db.scalar(select(PlaybookEntry).where(PlaybookEntry.campaign_id == c.id))
    settings = effective_settings(db, location_id=c.location_id)
    return roi_report(db, c, settings, now, entry.verdict if entry else None)


class SpendIn(BaseModel):
    channel: str
    amount_paise: int = Field(gt=0, le=MAX_SPEND_PAISE, strict=True)
    period_start: date
    period_end: date
    # One per filled-in form: a second click or a retry with the same key is the same entry.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)

    @field_validator("period_start", "period_end")
    @classmethod
    def _period_near_now(cls, v: date) -> date:
        today = datetime.now(UTC).date()
        if abs((v - today).days) > SPEND_YEARS * 366:
            raise ValueError(f"date must be within {SPEND_YEARS} years of today")
        return v

    @field_validator("channel")
    @classmethod
    def _channel_ok(cls, v: str) -> str:
        v = v.strip().lower()
        if not _CHANNEL.match(v) or v == "whatsapp":
            raise ValueError(
                "Use a short name with lowercase letters and underscores, like aggregator_ads"
            )
        return v


class SpendOut(BaseModel):
    id: uuid.UUID
    channel: str
    amount_paise: int
    period_start: date
    period_end: date
    entered_by: uuid.UUID
    entered_at: datetime
    # Lets the page recognise its own entry after a lost answer. Never identifies a person.
    idempotency_key: str | None = None
    verification: str = UNVERIFIED


def _spend_out(s: ManualSpend) -> SpendOut:
    return SpendOut(
        id=s.id,
        channel=s.channel,
        amount_paise=s.amount_paise,
        period_start=s.period_start,
        period_end=s.period_end,
        entered_by=s.entered_by,
        entered_at=s.created_at,
        idempotency_key=s.idempotency_key,
    )


def _hq(ctx: TenantContext) -> None:
    if ctx.role != "hq_owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner only")


def _spend_with_key(db: Session, ctx: TenantContext, key: str) -> ManualSpend | None:
    """The caller's own entry with this key (RLS keeps it inside the tenant)."""
    return db.scalar(
        select(ManualSpend).where(
            ManualSpend.entered_by == ctx.user_id, ManualSpend.idempotency_key == key
        )
    )


def _replay(saved: ManualSpend, body: SpendIn, response: Response) -> SpendOut:
    """The first entry again (200), or 409 when the same key now carries other details."""
    fields = ("channel", "amount_paise", "period_start", "period_end")
    if any(getattr(saved, f) != getattr(body, f) for f in fields):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This form already saved an entry with other details."
        )
    response.status_code = status.HTTP_200_OK
    return _spend_out(saved)


@router.post("/spend", status_code=status.HTTP_201_CREATED)
def enter_spend(
    body: SpendIn,
    response: Response,
    ctx: TenantContext = Depends(require_growth),
    db: Session = Depends(tenant_db),
) -> SpendOut:
    """The only write in the ROI feature: a typed-in spend amount, kept as entered. A repeat with
    the same idempotency_key returns the first entry (200) and stores nothing."""
    _hq(ctx)
    if body.period_end < body.period_start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "period_end is before start")
    key = body.idempotency_key
    if key and (saved := _spend_with_key(db, ctx, key)) is not None:
        return _replay(saved, body, response)
    row = ManualSpend(
        id=uuid.uuid4(),
        tenant_id=ctx.tenant_id,
        channel=body.channel,
        amount_paise=body.amount_paise,
        period_start=body.period_start,
        period_end=body.period_end,
        entered_by=ctx.user_id,
        idempotency_key=key,
    )
    try:
        with db.begin_nested():  # a repeat arriving at the same time hits the unique key
            db.add(row)
            db.flush()
    except IntegrityError:
        saved = _spend_with_key(db, ctx, key) if key else None
        if saved is None:
            raise
        return _replay(saved, body, response)
    audit.record(
        db,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event="growth.spend_entered",
        entity_type="growth_manual_spend",
        entity_id=row.id,
        payload={
            "channel": row.channel,
            "amount_paise": row.amount_paise,
            "period_start": row.period_start.isoformat(),
            "period_end": row.period_end.isoformat(),
        },
    )
    db.flush()
    db.refresh(row)
    return _spend_out(row)


@router.get("/channel-mix")
def channel_mix(
    ctx: TenantContext = Depends(require_growth), db: Session = Depends(tenant_db)
) -> dict:
    """WhatsApp spend and sends from in-scope campaigns (spend is the budget cap, an upper
    bound), plus hand-entered aggregator spend for hq_owner only (it belongs to no location)."""
    scoped = [c for c in db.scalars(select(Campaign)) if camp.in_scope(ctx, c.location_id)]
    sent = [c for c in scoped if c.status in ("sent", "measured")]
    budget = sum(c.budget_paise for c in sent)
    sends = {"treatment": 0, "succeeded": 0}
    if sent:
        rows = db.execute(
            select(CampaignMember.send_status).where(
                CampaignMember.campaign_id.in_([c.id for c in sent]),
                CampaignMember.arm == "treatment",
            )
        )
        for (state,) in rows:
            sends["treatment"] += 1
            sends["succeeded"] += 1 if state == "succeeded" else 0
    manual: list[SpendOut] = []
    if ctx.role == "hq_owner":
        manual = [
            _spend_out(s)
            for s in db.scalars(
                select(ManualSpend).order_by(ManualSpend.period_start.desc(), ManualSpend.id)
            )
        ]
    return {
        "whatsapp": {
            "campaigns": len(sent),
            "budget_cap_paise": budget,
            "treatment_sends": sends["treatment"],
            "succeeded_sends": sends["succeeded"],
            "note": "Budget cap is an upper bound; redemptions are not tracked.",
        },
        "manual_spend": [m.model_dump(mode="json") for m in manual],
        "manual_spend_note": UNVERIFIED,
    }
