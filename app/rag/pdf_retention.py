"""Tenant PDF lifecycle. Caller owns the transaction. No scheduler or production purge switch."""

import os
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import audit
from app.core.business_time import DEFAULT_TIMEZONE, business_date
from app.core.models import Membership, Organization, PolicyChunk, PolicyDocument, User
from app.core.settings_resolver import effective_settings
from app.core.tenancy import TenantContext

Hold = Literal["legal", "investigation"]
DRAFT_TTL = timedelta(days=30)
OVERDUE = timedelta(days=1)


class Deadline(BaseModel):
    doc_key: str
    updated_at: datetime
    version: int
    reason: str | None
    draft_expires_at: datetime | None
    cutoff: datetime | None
    due_at: datetime | None
    hold: Hold | None
    purged_at: datetime | None


class RetentionPreview(BaseModel):
    days: int
    due: int
    overdue: int
    held: int
    needs_review: int
    purged: int
    documents: list[Deadline]


def _now() -> datetime:
    # Never accept a simulated business clock or an HTTP time override.
    return datetime.now(UTC)


def draft_expired(doc: PolicyDocument) -> bool:
    return doc.status == "draft" and doc.created_at.astimezone(UTC) + DRAFT_TTL <= _now()


def pdf_expired(doc: PolicyDocument, settings: dict) -> bool:
    return doc.effective_to is not None and business_date(_now(), settings) >= doc.effective_to


def pdf_effective(doc: PolicyDocument, settings: dict) -> bool:
    day = business_date(_now(), settings)
    return doc.effective_from <= day and (doc.effective_to is None or day < doc.effective_to)


def _validate_days(days: int) -> int:
    if type(days) is not int or not 1 <= days <= 30:
        raise ValueError("PDF retention requires 1 to 30 whole days")
    return days


def _deadline(doc: PolicyDocument, days: int, settings: dict) -> Deadline:
    if doc.source_type != "pdf":
        raise ValueError("PDF required")
    draft = doc.created_at.astimezone(UTC) + DRAFT_TTL if doc.status == "draft" else None
    cutoff, due, reason = doc.retired_at, doc.purge_due_at, doc.retirement_reason
    if doc.status == "revoked":
        if not cutoff or not due or not reason:
            # No updated_at or file-age fallback for pre-migration revocations.
            reason = "quarantined" if reason == "quarantined" else "needs_review"
            cutoff = due = None
    else:
        if doc.effective_to:
            zone = ZoneInfo(settings.get("business_timezone") or DEFAULT_TIMEZONE)
            cutoff = datetime.combine(doc.effective_to, time.min, zone).astimezone(UTC)
            reason = "expired"
        if draft and (cutoff is None or draft < cutoff):
            cutoff, reason = draft, "draft_expired"
        try:
            due = cutoff + timedelta(days=_validate_days(days)) if cutoff else None
        except OverflowError:
            # An extreme legacy end date cannot support a safe automatic purge.
            reason, cutoff, due = "needs_review", None, None
    return Deadline(
        doc_key=doc.doc_key,
        updated_at=doc.updated_at,
        version=doc.version,
        reason=reason,
        draft_expires_at=draft,
        cutoff=cutoff,
        due_at=due,
        hold=doc.retention_hold,
        purged_at=doc.purged_at,
    )


def _snapshot(db: Session, tid: UUID, *, lock: bool = False):
    org = select(Organization).where(Organization.tenant_id == tid)
    docs = (
        select(PolicyDocument)
        .where(PolicyDocument.tenant_id == tid, PolicyDocument.source_type == "pdf")
        .order_by(PolicyDocument.id)
    )
    if lock:
        # The same tenant lock and document order used by publish, withdraw and dispatch.
        from app.rag.case_policy import lock_policy_changes

        lock_policy_changes(db, tid)
        org, docs = org.with_for_update(), docs.with_for_update()
    tenant = db.scalar(org.execution_options(populate_existing=True))
    if tenant is None:
        raise LookupError("Organization not found")
    days = _validate_days(tenant.pdf_retention_days)
    rows = list(db.scalars(docs.execution_options(populate_existing=True)))
    settings = effective_settings(db)
    return tenant, [(doc, _deadline(doc, days, settings)) for doc in rows]


def _summarize(days: int, documents: list[Deadline], now: datetime) -> RetentionPreview:
    due = [d for d in documents if d.due_at and d.due_at <= now and not d.hold and not d.purged_at]
    return RetentionPreview(
        days=days,
        due=len(due),
        overdue=sum(d.due_at <= now - OVERDUE for d in due),
        held=sum(d.hold is not None for d in documents),
        needs_review=sum(d.reason in ("needs_review", "quarantined") for d in documents),
        purged=sum(d.purged_at is not None for d in documents),
        documents=documents,
    )


def preview(db: Session, tenant_id: UUID) -> RetentionPreview:
    org, rows = _snapshot(db, tenant_id)
    return _summarize(org.pdf_retention_days, [d for _, d in rows], _now())


def _hq(db: Session, ctx: TenantContext) -> None:
    if ctx.role != "hq_owner" or not db.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.id == ctx.membership_id,
            Membership.tenant_id == ctx.tenant_id,
            Membership.role == "hq_owner",
            User.id == ctx.user_id,
            User.tenant_id == ctx.tenant_id,
            User.erased_at.is_(None),
        )
        .with_for_update(read=True)
    ):
        raise PermissionError("HQ owner required")


def _event(db: Session, doc: PolicyDocument, event: str, **extra) -> None:
    audit.record(
        db,
        doc.tenant_id,
        actor_type="system",
        actor_id=None,
        event="policy_pdf." + event,
        entity_type="policy_document",
        entity_id=doc.id,
        payload={
            "version": doc.version,
            "reason": doc.retirement_reason,
            "cutoff": doc.retired_at.isoformat(),
            "due_at": doc.purge_due_at.isoformat(),
            **extra,
        },
    )


def _freeze(db, doc, reason, cutoff, due):
    doc.status = "revoked"
    doc.retirement_reason, doc.retired_at, doc.purge_due_at = reason, cutoff, due
    _event(db, doc, "retired")


def retire(db: Session, doc: PolicyDocument, reason: str = "revoked") -> None:
    """Called under the route's tenant advisory and PDF row locks before changing status."""
    if reason not in ("revoked", "superseded") or doc.source_type != "pdf":
        raise ValueError("Invalid PDF retirement")
    if doc.status == "revoked":
        return
    days = _validate_days(
        db.scalar(
            select(Organization.pdf_retention_days).where(Organization.tenant_id == doc.tenant_id)
        )
    )
    deadline = _deadline(doc, days, effective_settings(db))
    now = _now()
    if deadline.cutoff and deadline.cutoff <= now:
        _freeze(db, doc, deadline.reason, deadline.cutoff, deadline.due_at)
    else:
        _freeze(db, doc, reason, now, now + timedelta(days=days))


def _freeze_elapsed(db, rows, now):
    for doc, deadline in rows:
        if doc.status != "revoked" and deadline.cutoff and deadline.cutoff <= now:
            _freeze(db, doc, deadline.reason, deadline.cutoff, deadline.due_at)


def configure(db: Session, ctx: TenantContext, days: int) -> RetentionPreview:
    _validate_days(days)
    org, rows = _snapshot(db, ctx.tenant_id, lock=True)
    _hq(db, ctx)
    # Freeze dates reached since the last sweep BEFORE replacing the old setting.
    _freeze_elapsed(db, rows, _now())
    if org.pdf_retention_days != days:
        org.pdf_retention_days = days
        audit.record(
            db,
            ctx.tenant_id,
            actor_type="user",
            actor_id=ctx.user_id,
            event="policy_pdf.retention_configured",
            entity_type="organization",
            entity_id=org.id,
            payload={"days": days},
        )
    db.flush()
    return preview(db, ctx.tenant_id)


class StaleHold(Exception):
    """A concurrent review, withdrawal or hold change requires a fresh preview."""


def set_hold(
    db: Session,
    ctx: TenantContext,
    doc_key: str,
    hold: Hold | None,
    *,
    expected_updated_at: datetime,
) -> RetentionPreview:
    if hold not in (None, "legal", "investigation"):
        raise ValueError("Invalid retention hold")
    _, rows = _snapshot(db, ctx.tenant_id, lock=True)
    _hq(db, ctx)
    doc = next((d for d, _ in rows if d.doc_key == doc_key and not d.purged_at), None)
    if doc is None:
        raise LookupError("PDF not found")
    if doc.updated_at != expected_updated_at:
        raise StaleHold
    if doc.retention_hold != hold:
        doc.retention_hold = hold
        audit.record(
            db,
            ctx.tenant_id,
            actor_type="user",
            actor_id=ctx.user_id,
            event="policy_pdf.hold_changed",
            entity_type="policy_document",
            entity_id=doc.id,
            payload={"version": doc.version, "hold": hold},
        )
    db.flush()
    return preview(db, ctx.tenant_id)


def _synthetic_target(db: Session) -> bool:
    url = db.get_bind().engine.url
    name = url.database or ""
    return (
        get_settings().app_env == "test"
        and os.getenv("RD_REHEARSAL") == "local-disposable"
        and not any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))
        and url.drivername == "postgresql+psycopg"
        and url.host == "127.0.0.1"
        and bool(url.port)
        and not url.query
        and re.fullmatch(
            r"resolvedesk_test|rd_focus|rd_rehearsal_[0-9a-f]{32}_(source|restored)", name
        )
        is not None
        and db.scalar(select(func.current_database())) == name
    )


def _purge(db, doc, now):
    db.execute(
        delete(PolicyChunk).where(
            PolicyChunk.tenant_id == doc.tenant_id, PolicyChunk.document_id == doc.id
        )
    )
    # Keep a revoked tombstone. Legacy keys may contain filenames or titles.
    if not re.fullmatch(r"pdf_[0-9a-f]{32}", doc.doc_key):
        doc.doc_key = f"purged_{doc.id.hex}"
    doc.title = doc.topic = doc.source_uri = doc.content_hash = ""
    doc.effective_from, doc.effective_to = date.min, None
    doc.location_id = doc.brand_id = doc.page_count = None
    doc.review_manifest = doc.review_binding = doc.public_passage = None
    doc.category = doc.uploaded_by = doc.reviewed_by = doc.reviewed_at = None
    doc.purged_at = now
    _event(db, doc, "purged", purged_at=now.isoformat())


def sweep(db: Session, tenant_id: UUID, *, activate: bool = False) -> RetentionPreview:
    """Materialize elapsed retirements. Purge is only for isolated synthetic tests."""
    if activate and (activate is not True or not _synthetic_target(db)):
        raise PermissionError("PDF purge is disabled outside isolated tests")
    org, rows = _snapshot(db, tenant_id, lock=True)
    now = _now()
    plan = _summarize(org.pdf_retention_days, [d for _, d in rows], now)
    _freeze_elapsed(db, rows, now)
    if activate and plan.due:
        for doc, deadline in rows:
            if (
                doc.tenant_id == tenant_id
                and doc.source_type == "pdf"
                and doc.status == "revoked"
                and doc.version == deadline.version
                and doc.retired_at == deadline.cutoff
                and doc.purge_due_at
                and doc.purge_due_at == deadline.due_at
                and doc.purge_due_at <= now
                and not doc.purged_at
                and not doc.retention_hold
            ):
                _purge(db, doc, now)
    db.flush()
    return preview(db, tenant_id)
