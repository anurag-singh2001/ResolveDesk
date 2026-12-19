"""Read-only policy documents for the caller's own organization (S8.1).

Policy text is untrusted (hard rule 9): it is returned as data and the web app shows it as
plain text. Any signed-in role may read; RLS confines the session to one organization, so
another tenant's document is simply absent (404, hard rule 8).
"""

import math
import re
import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_clock, get_tenant_context, not_found, tenant_db
from app.core.i18n import normalize
from app.core.models import EMBEDDING_DIMS, Brand, Location, PolicyChunk, PolicyDocument
from app.core.tenancy import TenantContext
from app.engine.remedy_choice import customer_language
from app.engine.rules_summary import RulesSummary, build_rules_summary
from app.rag.embeddings import FastEmbedder
from app.rag.pdf_policy import MAX_PDF_BYTES, PdfPolicyError, parse_policy_pdf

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
    page_count: int | None
    chunk_count: int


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
        page_count=doc.page_count,
        chunk_count=count,
    )


@router.get("/policies")
def list_policies(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
    now: datetime = Depends(get_clock),
) -> list[PolicyOut]:
    """Documents in force today, each with its sections."""
    today = now.date()
    docs = db.scalars(
        select(PolicyDocument)
        .where(
            PolicyDocument.status == "published",
            PolicyDocument.effective_from <= today,
            or_(PolicyDocument.effective_to.is_(None), PolicyDocument.effective_to > today),
        )
        .order_by(PolicyDocument.title, PolicyDocument.doc_key)
    ).all()
    brands, locations = _scope_names(db)
    visible = [d for d in docs if _visible(d, ctx)]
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


@router.get("/policies/{doc_key}/{section}")
def get_policy_section(
    doc_key: str,
    section: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> PolicySectionOut:
    """One section by document and number. Older versions resolve too, so a decision made under
    them can still link to its source."""
    doc = db.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
    if doc is None or doc.status != "published" or not _visible(doc, ctx):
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
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> list[ManagedPolicyOut]:
    """Tenant HQ owner sees draft, published and revoked document metadata."""
    _require_hq(ctx)
    docs = db.scalars(
        select(PolicyDocument).order_by(PolicyDocument.title, PolicyDocument.id)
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


@router.post("/policies/uploads", status_code=status.HTTP_201_CREATED)
def upload_policy_pdf(
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str, Form(min_length=2, max_length=200)],
    topic: Annotated[str, Form(min_length=2, max_length=64)],
    version: Annotated[int, Form(ge=1)],
    effective_from: Annotated[date, Form(...)],
    effective_to: Annotated[date | None, Form()] = None,
    scope: Annotated[str, Form()] = "org",
    scope_slug: Annotated[str | None, Form(max_length=100)] = None,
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
    if effective_to is not None and effective_to <= effective_from:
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
    key = _doc_key(title, version)
    doc_id = uuid.uuid4()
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
    db.add(doc)
    db.flush()  # Persist the parent row before inserting chunks under its composite FK.
    for chunk, vector in zip(parsed.chunks, vectors, strict=True):
        ref = f"{key}#{chunk.number}"
        db.add(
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
    db.flush()
    return _managed_docs(db, [doc])[0]


@router.post("/policies/{doc_key}/publish", response_model=ManagedPolicyOut)
def publish_policy(
    doc_key: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    _require_hq(ctx)
    doc = db.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
    if doc is None:
        raise not_found()
    if doc.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only draft policies can be published")
    doc.status = "published"
    db.flush()
    return _managed_docs(db, [doc])[0]


@router.post("/policies/{doc_key}/revoke", response_model=ManagedPolicyOut)
def revoke_policy(
    doc_key: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(tenant_db),
) -> ManagedPolicyOut:
    _require_hq(ctx)
    doc = db.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
    if doc is None:
        raise not_found()
    if doc.source_type != "pdf":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only uploaded PDF policies can be revoked")
    if doc.status == "revoked":
        raise HTTPException(status.HTTP_409_CONFLICT, "Policy is already revoked")
    doc.status = "revoked"
    db.flush()
    return _managed_docs(db, [doc])[0]
