"""Scoped policy browsing and HQ-only PDF publication.

Policy text is untrusted (hard rule 9): it is returned as data and the web app shows it as
plain text. Any signed-in role may read; RLS confines the session to one organization, so
another tenant's document is simply absent (404, hard rule 8).
"""

import math
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_clock, get_tenant_context, not_found, tenant_db
from app.core import audit
from app.core.i18n import normalize
from app.core.models import (
    EMBEDDING_DIMS,
    Brand,
    Location,
    Membership,
    PolicyChunk,
    PolicyDocument,
    User,
)
from app.core.settings_resolver import effective_settings
from app.core.tenancy import TenantContext
from app.engine.remedy_choice import customer_language
from app.engine.rules_summary import RulesSummary, build_rules_summary
from app.rag import pdf_retention as retention
from app.rag.case_policy import lock_policy_changes
from app.rag.embeddings import FastEmbedder
from app.rag.pdf_policy import MAX_PDF_BYTES, PdfPolicyError, parse_policy_pdf
from app.rag.pdf_review import (
    InvalidDraft,
    PublishReview,
    approve,
    draft_manifest,
    review_pages,
    review_token,
)

router = APIRouter(tags=["policies"])


class SectionOut(BaseModel):
    id: str  # the section number, e.g. "2.1"; stable for a given document version
    anchor: str  # in-page anchor "<doc>-<id>", used as /policies#<anchor>
    title: str
    text: str
    page_start: int | None = None
    page_end: int | None = None


class PolicyOut(BaseModel):
    id: str  # doc_key, e.g. late_delivery_v3
    title: str
    topic: str
    version: int
    in_force_from: date
    in_force_to: date | None
    scope: str  # "org", or the brand/location name it applies to
    sections: list[SectionOut]


class PolicySectionOut(SectionOut):
    document_id: str
    document_title: str
    version: int
    in_force_from: date
    in_force_to: date | None


class ManagedPolicyOut(BaseModel):
    doc_key: str
    title: str
    topic: str
    version: int
    status: str
    source_type: str
    in_force_from: date
    in_force_to: date | None
    scope: str
    scope_key: str
    page_count: int | None
    chunk_count: int
    category: str | None
    reviewed_at: datetime | None
    has_public_passage: bool
    reviewable: bool


class DraftReviewOut(ManagedPolicyOut):
    content_hash: str
    review_token: str
    pages: list[str]


class PolicyScopeOption(BaseModel):
    slug: str
    name: str


class PolicyScopesOut(BaseModel):
    brands: list[PolicyScopeOption]
    locations: list[PolicyScopeOption]


def _number(section_ref: str) -> str:
    return section_ref.partition("#")[2]


def _order(number: str) -> tuple[int, ...]:
    return tuple(int(p) if p.isdigit() else 0 for p in number.split("."))


def anchor_for(doc_key: str, number: str) -> str:
    return f"{doc_key}-{number}"


def _scope_names(db: Session) -> tuple[dict, dict]:
    return (
        dict(db.execute(select(Brand.id, Brand.name)).all()),
        dict(db.execute(select(Location.id, Location.name)).all()),
    )


def _scope_label(doc: PolicyDocument, brands: dict, locations: dict) -> str:
    if doc.brand_id is not None:
        return brands.get(doc.brand_id, "brand")
    if doc.location_id is not None:
        return locations.get(doc.location_id, "location")
    return "org"


def _sections(db: Session, docs: list[PolicyDocument]) -> dict[uuid.UUID, list[SectionOut]]:
    """Load only the documents already authorized for this reader in one round trip."""
    keys = {d.id: d.doc_key for d in docs}
    sections: dict[uuid.UUID, list[SectionOut]] = {key: [] for key in keys}
    if not keys:
        return sections
    rows = db.execute(
        select(
            PolicyChunk.document_id,
            PolicyChunk.section_ref,
            PolicyChunk.heading,
            PolicyChunk.content,
            PolicyChunk.meta,
        )
        .join(PolicyDocument, PolicyDocument.id == PolicyChunk.document_id)
        .where(
            PolicyChunk.document_id.in_(list(keys)),
            PolicyChunk.tenant_id == PolicyDocument.tenant_id,
            PolicyDocument.status == "published",
        )
    )
    for doc_id, ref, heading, content, meta in rows:
        sections[doc_id].append(
            SectionOut(
                id=_number(ref),
                anchor=anchor_for(keys[doc_id], _number(ref)),
                title=heading,
                text=content,
                page_start=meta.get("page_start") if isinstance(meta, dict) else None,
                page_end=meta.get("page_end") if isinstance(meta, dict) else None,
            )
        )
    for group in sections.values():
        group.sort(key=lambda s: _order(s.id))
    return sections


def _visible(doc: PolicyDocument, ctx: TenantContext) -> bool:
    """Staff scoped to some locations do not see another outlet's own policy."""
    if doc.source_type == "pdf" and not ctx.is_staff:
        return False
    if doc.brand_id is not None and ctx.role != "hq_owner" and doc.brand_id not in ctx.brand_ids:
        return False
    if doc.location_id is None or not ctx.is_staff:
        return True
    return ctx.can_see_location(doc.location_id)


def _require_hq(ctx: TenantContext) -> None:
    if ctx.role != "hq_owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner only")


def _lock_hq(db: Session, ctx: TenantContext) -> datetime:
    """Recheck after any wait for a document lock or local indexing."""
    current = db.scalar(
        select(Membership.updated_at)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.tenant_id == ctx.tenant_id,
            User.tenant_id == ctx.tenant_id,
            Membership.id == ctx.membership_id,
            User.id == ctx.user_id,
            User.erased_at.is_(None),
            Membership.role == "hq_owner",
        )
        .with_for_update(read=True)
    )
    if current is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "hq_owner only")
    return current


def _locked_pdf(
    db: Session, ctx: TenantContext, key: str, *, preview: bool = False
) -> tuple[PolicyDocument, datetime]:
    _require_hq(ctx)
    if not preview:
        lock_policy_changes(db, ctx.tenant_id)
    doc = db.scalar(
        select(PolicyDocument)
        .where(
            PolicyDocument.tenant_id == ctx.tenant_id,
            PolicyDocument.doc_key == key,
        )
        .with_for_update(read=preview)
    )
    if doc is None or doc.purged_at is not None:
        raise not_found()
    membership_version = _lock_hq(db, ctx)
    if doc.source_type != "pdf":
        raise HTTPException(409, "Only uploaded PDF policies can be managed")
    return doc, membership_version


def _draft_pages(db: Session, doc: PolicyDocument) -> list[str]:
    if (
        doc.status != "draft"
        or not doc.review_manifest
        or retention.draft_expired(doc)
        or retention.pdf_expired(doc, effective_settings(db))
    ):
        raise HTTPException(409, "Review requires a current, fully indexed PDF draft.")
    chunks = list(
        db.scalars(
            select(PolicyChunk)
            .where(
                PolicyChunk.tenant_id == doc.tenant_id,
                PolicyChunk.document_id == doc.id,
            )
            .with_for_update(read=True)
        )
    )
    try:
        return review_pages(doc, chunks)
    except InvalidDraft:
        raise HTTPException(409, "Index or version changed. Upload a new draft.") from None


def _audit_transition(db: Session, ctx: TenantContext, doc: PolicyDocument) -> None:
    audit.record(
        db,
        ctx.tenant_id,
        actor_type="user",
        actor_id=ctx.user_id,
        event=f"policy_pdf.{doc.status}",
        entity_type="policy_document",
        entity_id=doc.id,
        payload={
            "version": doc.version,
            "category": doc.category,
            "reviewed_passage": doc.public_passage is not None,
        },
    )


def _doc_key(title: str, version: int) -> str:
    # Opaque IDs keep internal document titles out of customer-facing case citation URLs.
    return f"pdf_{uuid.uuid4().hex}"


def _managed_docs(db: Session, docs: list[PolicyDocument]) -> list[ManagedPolicyOut]:
    """Resolve names and count chunks once for the whole HQ list, including drafts."""
    brands, locations = _scope_names(db)
    counts = dict(
        db.execute(
            select(PolicyChunk.document_id, func.count())
            .where(PolicyChunk.document_id.in_([d.id for d in docs]))
            .group_by(PolicyChunk.document_id)
        ).all()
    )
    return [_managed_out(d, brands, locations, counts.get(d.id, 0)) for d in docs]


def _managed_out(
    doc: PolicyDocument, brands: dict, locations: dict, count: int
) -> ManagedPolicyOut:
    return ManagedPolicyOut(
        doc_key=doc.doc_key,
        title=doc.title,
        topic=doc.topic,
        version=doc.version,
        status=doc.status,
        source_type=doc.source_type,
        in_force_from=doc.effective_from,
        in_force_to=doc.effective_to,
        scope=_scope_label(doc, brands, locations),
        scope_key=f"brand:{doc.brand_id}"
        if doc.brand_id
        else (f"location:{doc.location_id}" if doc.location_id else "org"),
        page_count=doc.page_count,
        chunk_count=count,
        category=doc.category,
        reviewed_at=doc.reviewed_at,
        has_public_passage=doc.status == "published" and doc.public_passage is not None,
        reviewable=doc.source_type == "pdf" and doc.status == "draft" and bool(doc.review_manifest),
    )


@router.get("/policies")
def list_policies(
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[PolicyOut]:
    """Documents in force today, each with its sections."""
    response.headers["Cache-Control"] = "private, no-store"
    today = now.date()
    docs = db.scalars(
        select(PolicyDocument)
        .where(
            PolicyDocument.status == "published",
            or_(
                PolicyDocument.source_type == "pdf",
                (PolicyDocument.effective_from <= today)
                & or_(PolicyDocument.effective_to.is_(None), PolicyDocument.effective_to > today),
            ),
        )
        .order_by(PolicyDocument.title, PolicyDocument.doc_key)
    ).all()
    brands, locations = _scope_names(db)
    visible = [d for d in docs if _visible(d, ctx)]
    if any(d.source_type == "pdf" for d in visible):
        settings = effective_settings(db)
        visible = [
            d for d in visible if d.source_type != "pdf" or retention.pdf_effective(d, settings)
        ]
    sections = _sections(db, visible)
    return [
        PolicyOut(
            id=d.doc_key,
            title=d.title,
            topic=d.topic,
            version=d.version,
            in_force_from=d.effective_from,
            in_force_to=d.effective_to,
            scope=_scope_label(d, brands, locations),
            sections=sections[d.id],
        )
        for d in visible
        if sections[d.id]  # Do not show even the title if withdrawn during the read.
    ]


@router.get("/policies/rules-summary")
def rules_summary(
    language: str | None = Query(default=None, max_length=8),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> RulesSummary:
    """What a customer gets per issue category, in plain words, built in code from the tenant's
    pack and settings (S8.2). Staff also get each setting key and the level that set it. The
    language is the customer's own choice unless `language` names a supported one; unknown
    values fall back to English."""
    # Staff have no customer row: skip the lookup (one round trip) and use the default.
    chosen = language or (normalize(None) if ctx.is_staff else customer_language(db, ctx))
    return build_rules_summary(db, chosen, now, staff=ctx.is_staff)


class RetentionOut(retention.RetentionPreview):
    as_of: datetime
    enabled: Literal[False] = False


class RetentionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(strict=True, ge=1, le=30)


class HoldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hold: Literal["legal", "investigation"] | None
    expected_updated_at: AwareDatetime


def _retention_result(response: Response, report: retention.RetentionPreview) -> RetentionOut:
    response.headers["Cache-Control"] = "private, no-store"
    return RetentionOut(**report.model_dump(), as_of=datetime.now(UTC))


@router.get("/policies/retention")
def preview_retention(
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> RetentionOut:
    """Preview this business's PDF deadlines without retiring or deleting anything."""
    _require_hq(ctx)
    _lock_hq(db, ctx)
    return _retention_result(response, retention.preview(db, ctx.tenant_id))


@router.put("/policies/retention")
def configure_retention(
    body: RetentionIn,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> RetentionOut:
    """Change the delay for future PDF retirements only."""
    _require_hq(ctx)
    try:
        return _retention_result(response, retention.configure(db, ctx, body.days))
    except PermissionError:
        raise HTTPException(403, "hq_owner only") from None


@router.put("/policies/{doc_key}/hold")
def change_pdf_hold(
    doc_key: str,
    body: HoldIn,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> RetentionOut:
    """Hold deletion or release a hold. Never restore document access."""
    _require_hq(ctx)
    try:
        return _retention_result(
            response,
            retention.set_hold(
                db, ctx, doc_key, body.hold, expected_updated_at=body.expected_updated_at
            ),
        )
    except retention.StaleHold:
        raise HTTPException(
            409, "The PDF changed. Refresh the preview before changing its hold."
        ) from None
    except PermissionError:
        raise HTTPException(403, "hq_owner only") from None
    except LookupError:
        raise not_found() from None


@router.get("/policies/{doc_key}/review")
def review_policy(
    doc_key: str,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> DraftReviewOut:
    """HQ preview of the exact extracted draft. Never cache private review content."""
    response.headers["Cache-Control"] = "no-store"
    doc, membership_version = _locked_pdf(db, ctx, doc_key, preview=True)
    pages = _draft_pages(db, doc)
    info = _managed_docs(db, [doc])[0]
    if doc.brand_id or doc.location_id:
        kind = Brand if doc.brand_id else Location
        slug = db.scalar(select(kind.slug).where(kind.id == (doc.brand_id or doc.location_id)))
        info.scope = f"{kind.__name__} · {info.scope} ({slug})"
    return DraftReviewOut(
        **info.model_dump(),
        pages=pages,
        content_hash=doc.content_hash,
        review_token=review_token(doc, ctx, membership_version),
    )


def _upload_id(ctx: TenantContext, key: uuid.UUID) -> uuid.UUID:
    """One upload form is one document id, so the primary key refuses a second draft. The person
    and tenant are part of it: nobody can reach, or block, another person's upload."""
    return uuid.uuid5(key, f"policy-upload:{ctx.tenant_id}:{ctx.user_id}")


# Before /policies/{doc_key}/{section}, which would otherwise answer for this address.
@router.get("/policies/uploads/{key}")
def sent_policy_upload(
    key: uuid.UUID,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    """Did the caller's own upload with this key arrive? The page asks after a lost answer."""
    _require_hq(ctx)
    response.headers["Cache-Control"] = "private, no-store"
    doc = db.get(PolicyDocument, _upload_id(ctx, key))
    if doc is None or doc.purged_at is not None:  # purged: only a tombstone is left
        raise not_found()
    return _managed_docs(db, [doc])[0]


@router.get("/policies/{doc_key}/{section}")
def get_policy_section(
    doc_key: str,
    section: str,
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> PolicySectionOut:
    """Historical Markdown links remain valid. PDF references require current evidence."""
    response.headers["Cache-Control"] = "private, no-store"
    doc = db.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
    if doc is None or doc.status != "published" or not _visible(doc, ctx):
        raise not_found()
    if doc.source_type == "pdf" and not retention.pdf_effective(doc, effective_settings(db)):
        raise not_found()
    found = next((s for s in _sections(db, [doc])[doc.id] if s.id == section), None)
    if found is None:
        raise not_found()
    return PolicySectionOut(
        **found.model_dump(),
        document_id=doc.doc_key,
        document_title=doc.title,
        version=doc.version,
        in_force_from=doc.effective_from,
        in_force_to=doc.effective_to,
    )


@router.get("/policies/manage", response_model=list[ManagedPolicyOut])
def manage_policies(
    response: Response,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> list[ManagedPolicyOut]:
    """Tenant HQ owner sees draft, published and revoked document metadata."""
    _require_hq(ctx)
    response.headers["Cache-Control"] = "private, no-store"
    docs = db.scalars(
        select(PolicyDocument)
        .where(PolicyDocument.purged_at.is_(None))
        .order_by(PolicyDocument.title, PolicyDocument.id)
    ).all()
    return _managed_docs(db, list(docs))


@router.get("/policies/scopes", response_model=PolicyScopesOut)
def policy_scopes(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> PolicyScopesOut:
    """Scope choices come from the authenticated tenant's configuration, never the request."""
    _require_hq(ctx)
    brands = db.execute(select(Brand.slug, Brand.name).order_by(Brand.name)).all()
    locations = db.execute(select(Location.slug, Location.name).order_by(Location.name)).all()
    return PolicyScopesOut(
        brands=[PolicyScopeOption(slug=slug, name=name) for slug, name in brands],
        locations=[PolicyScopeOption(slug=slug, name=name) for slug, name in locations],
    )


def _repeat_upload(db: Session, doc: PolicyDocument, sent: PolicyDocument) -> ManagedPolicyOut:
    """The first draft again, or 409 when this form already saved something else."""
    fields = ("title", "topic", "version", "brand_id", "location_id",
              "effective_from", "effective_to", "content_hash")  # fmt: skip
    if any(getattr(doc, f) != getattr(sent, f) for f in fields):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This form already saved a document with other details."
        )
    return _managed_docs(db, [doc])[0]


@router.post("/policies/uploads", status_code=status.HTTP_201_CREATED)
def upload_policy_pdf(
    response: Response,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str, Form(min_length=2, max_length=200)],
    topic: Annotated[str, Form(min_length=2, max_length=64)],
    version: Annotated[int, Form(ge=1)],
    effective_from: Annotated[date, Form(...)],
    effective_to: Annotated[date | None, Form()] = None,
    scope: Annotated[str, Form()] = "org",
    scope_slug: Annotated[str | None, Form(max_length=100)] = None,
    idempotency_key: Annotated[uuid.UUID | None, Form()] = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    """Extract and embed a business policy PDF as a draft. Publishing is a separate action.

    The original bytes are never persisted. Metadata scope resolves against this authenticated
    tenant; the caller cannot supply tenant_id. Only text PDFs are supported in v1.
    """
    _require_hq(ctx)
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload must be a PDF")
    if effective_to is not None and (
        effective_to <= effective_from or effective_to > date.max - timedelta(days=31)
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid effective date range")
    if not re.fullmatch(r"[a-z0-9_ -]+", topic.lower()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid topic")
    if scope not in {"org", "brand", "location"}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid scope")
    if scope == "org":
        if scope_slug:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "Organization scope has no slug"
            )
        brand_id = location_id = None
    elif not scope_slug:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Scope slug is required")
    elif scope == "brand":
        brand_id = db.scalar(select(Brand.id).where(Brand.slug == scope_slug))
        location_id = None
        if brand_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown brand scope")
    else:
        location_id = db.scalar(select(Location.id).where(Location.slug == scope_slug))
        brand_id = None
        if location_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown location scope")

    # The request holds a tenant transaction. Never download a model here. Validate all
    # windows and vectors before inserting even the parent row.
    data = file.file.read(MAX_PDF_BYTES + 1)
    try:
        embedder = FastEmbedder(local_files_only=True)
        parsed = parse_policy_pdf(data, title=title, fits_input=embedder.fits_input)
        inputs = [chunk.embedding_text(title) for chunk in parsed.chunks]
        vectors = embedder.embed(inputs)
        if len(vectors) != len(inputs) or any(
            len(vector) != EMBEDDING_DIMS or not any(vector) or not all(map(math.isfinite, vector))
            for vector in vectors
        ):
            raise ValueError("Invalid PDF embedding batch")
    except PdfPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    except Exception:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "PDF indexing failed. No draft was saved. Ask an operator to check the local model.",
        ) from None
    _lock_hq(db, ctx)
    key = _doc_key(title, version)
    doc_id = _upload_id(ctx, idempotency_key) if idempotency_key else uuid.uuid4()
    doc = PolicyDocument(
        id=doc_id,
        tenant_id=ctx.tenant_id,
        doc_key=key,
        title=title.strip(),
        topic=topic.strip().lower().replace(" ", "_"),
        version=version,
        brand_id=brand_id,
        location_id=location_id,
        effective_from=effective_from,
        effective_to=effective_to,
        source_uri=f"upload:{doc_id}",
        content_hash=parsed.content_hash,
        source_type="pdf",
        status="draft",
        uploaded_by=ctx.user_id,
        page_count=parsed.page_count,
    )
    if idempotency_key and (saved := db.get(PolicyDocument, doc_id)) is not None:
        response.status_code = status.HTTP_200_OK
        return _repeat_upload(db, saved, doc)
    if retention.pdf_expired(doc, effective_settings(db)):
        raise HTTPException(422, "The policy end date has already passed.")
    chunks = []
    for chunk, vector in zip(parsed.chunks, vectors, strict=True):
        ref = f"{key}#{chunk.number}"
        chunks.append(
            PolicyChunk(
                tenant_id=ctx.tenant_id,
                document_id=doc_id,
                section_ref=ref,
                heading=chunk.heading,
                content=chunk.content,
                embedding=vector,
                meta={
                    "number": str(chunk.number),
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                    "char_start": chunk.char_start,
                    "char_end": chunk.char_start + len(chunk.content),
                    "model": embedder.model_id,
                },
            )
        )
    doc.review_manifest = draft_manifest(doc, chunks)
    try:
        with db.begin_nested():  # the same upload arriving twice at once
            db.add(doc)
            db.flush()  # Persist the parent before inserting chunks under its composite FK.
    except IntegrityError:
        saved = db.get(PolicyDocument, doc_id) if idempotency_key else None
        if saved is None:
            raise
        response.status_code = status.HTTP_200_OK
        return _repeat_upload(db, saved, doc)
    db.add_all(chunks)
    db.flush()
    return _managed_docs(db, [doc])[0]


@router.post("/policies/{doc_key}/publish", response_model=ManagedPolicyOut)
def publish_policy(
    doc_key: str,
    review: PublishReview,
    replaces: Annotated[str | None, Query(max_length=100)] = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    doc, membership_version = _locked_pdf(db, ctx, doc_key)
    pages = _draft_pages(db, doc)
    try:
        approve(doc, pages, review, ctx, membership_version)
    except InvalidDraft:
        raise HTTPException(409, "Review is stale. Open this draft again.") from None
    except ValueError:
        raise HTTPException(422, "Select an exact, unique excerpt on the stated page.") from None
    if replaces is not None:
        # Only an explicit HQ choice may supersede a live policy. Never infer a
        # replacement from overlapping dates or a higher version alone.
        old, _ = _locked_pdf(db, ctx, replaces)
        settings = effective_settings(db)
        if (
            old.status != "published"
            or old.version >= doc.version
            or (old.topic, old.brand_id, old.location_id, old.category)
            != (doc.topic, doc.brand_id, doc.location_id, doc.category)
            or not all(retention.pdf_effective(d, settings) for d in (old, doc))
        ):
            raise HTTPException(
                409, "Choose a current, older version with matching scope, topic and category."
            )
        retention.retire(db, old, reason="superseded")
    _audit_transition(db, ctx, doc)
    db.flush()
    return _managed_docs(db, [doc])[0]


@router.post("/policies/{doc_key}/revoke", response_model=ManagedPolicyOut)
def revoke_policy(
    doc_key: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    doc, _ = _locked_pdf(db, ctx, doc_key)
    if doc.status == "revoked":
        raise HTTPException(status.HTTP_409_CONFLICT, "Policy is already revoked")
    retention.retire(db, doc)
    _audit_transition(db, ctx, doc)
    db.flush()
    return _managed_docs(db, [doc])[0]
