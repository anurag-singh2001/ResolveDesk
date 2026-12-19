"""Bind an HQ review to an immutable snapshot of one extracted PDF version.

The manifest covers the stored, float32 index as well as the original byte digest.
Public text is copied only from a single unambiguous range on a reconstructed page.
"""

import hashlib
import hmac
import json
import struct
import unicodedata
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.config import get_settings
from app.core.models import EMBEDDING_DIMS, PolicyChunk, PolicyDocument
from app.core.tenancy import TenantContext
from app.rag.pdf_policy import MAX_PDF_CHUNKS, MAX_PDF_PAGES

_VECTOR = struct.Struct(f"!{EMBEDDING_DIMS}f")


class InvalidDraft(ValueError):
    """A draft no longer matches the complete, validated index at upload."""


class PublicPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str = Field(min_length=2, max_length=100)
    page: int = Field(ge=1, le=MAX_PDF_PAGES)
    excerpt: str = Field(min_length=1, max_length=1200)

    @field_validator("title")
    @classmethod
    def safe_title(cls, value: str) -> str:
        if (
            value.strip() != value
            or not any(ch.isalpha() for ch in value)
            or any(
                unicodedata.category(ch)[0] not in "LM"
                and unicodedata.category(ch) != "Nd"
                and ch not in " '’&(),-–—"
                for ch in value
            )
        ):
            raise ValueError("Use a plain public title without links or filenames")
        return value

    def locate(self, pages: list[str]) -> dict:
        if self.page > len(pages) or self.excerpt != self.excerpt.strip():
            raise ValueError("Invalid page or excerpt")
        text = pages[self.page - 1]
        start = text.find(self.excerpt)
        if start < 0 or text.find(self.excerpt, start + 1) != -1:
            raise ValueError("Select a unique passage on this page")
        end = start + len(self.excerpt)
        return {
            "title": self.title,
            "page": self.page,
            "start": start,
            "end": end,
            "excerpt": text[start:end],
        }


class PublishReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    review_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    category: Literal["policy", "sop", "catalogue"]
    confirmed_original: StrictBool
    public_passage: PublicPassage | None = None

    @field_validator("confirmed_original")
    @classmethod
    def confirm(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Compare the draft with the original before publication")
        return value


def _encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()


def draft_manifest(doc: PolicyDocument, chunks: list[PolicyChunk]) -> str:
    """Caller supplies validated upload chunks or the locked database rows."""
    metadata = [
        doc.tenant_id,
        doc.id,
        doc.doc_key,
        doc.source_type,
        doc.content_hash,
        doc.uploaded_by,
        doc.version,
        doc.title,
        doc.topic,
        doc.brand_id,
        doc.location_id,
        doc.effective_from,
        doc.effective_to,
        doc.page_count,
        len(chunks),
    ]
    digest = hashlib.sha256(_encode(metadata))
    for chunk in sorted(chunks, key=lambda c: c.section_ref):
        digest.update(_encode([chunk.section_ref, chunk.heading, chunk.content, chunk.meta]))
        digest.update(_VECTOR.pack(*chunk.embedding))
    return digest.hexdigest()


def review_pages(doc: PolicyDocument, chunks: list[PolicyChunk]) -> list[str]:
    if (
        not doc.review_manifest
        or not doc.page_count
        or not 1 <= doc.page_count <= MAX_PDF_PAGES
        or not 1 <= len(chunks) <= MAX_PDF_CHUNKS
        or draft_manifest(doc, chunks) != doc.review_manifest
    ):
        raise InvalidDraft
    pages = [""] * doc.page_count
    for chunk in sorted(chunks, key=lambda c: int(c.meta["number"])):
        meta = chunk.meta
        page = meta["page_start"] - 1
        start, end = meta["char_start"], meta["char_end"]
        if not 0 <= page < len(pages) or meta["page_end"] != page + 1:
            raise InvalidDraft
        previous = pages[page]
        if not (
            0 <= start <= len(previous) < end
            and end - start == len(chunk.content)
            and chunk.content.startswith(previous[start:])
        ):
            raise InvalidDraft
        pages[page] += chunk.content[len(previous) - start :]
    if not all(pages):
        raise InvalidDraft
    return pages


def review_token(doc: PolicyDocument, ctx: TenantContext, membership_version: datetime) -> str:
    """A review by another owner, even in the same tenant, cannot be reused."""
    message = _encode(
        [
            "pdf-review-v1",
            ctx.tenant_id,
            ctx.user_id,
            ctx.membership_id,
            membership_version.astimezone(UTC).isoformat(),
            doc.review_manifest,
        ]
    )
    return hmac.new(get_settings().jwt_secret.encode(), message, "sha256").hexdigest()


def publication_binding(doc: PolicyDocument) -> str:
    """Compare after revalidating the manifest and current authority before future use."""
    if not doc.reviewed_at or not doc.reviewed_by or not doc.review_manifest or not doc.category:
        raise InvalidDraft
    return hashlib.sha256(
        _encode(
            [
                "pdf-publication-v1",
                doc.review_manifest,
                doc.reviewed_by,
                doc.reviewed_at.astimezone(UTC).isoformat(),
                doc.category,
                "customer_case" if doc.public_passage else "staff",
                doc.public_passage,
            ]
        )
    ).hexdigest()


def approve(
    doc: PolicyDocument,
    pages: list[str],
    review: PublishReview,
    ctx: TenantContext,
    membership_version: datetime,
) -> None:
    if not hmac.compare_digest(review_token(doc, ctx, membership_version), review.review_token):
        raise InvalidDraft
    doc.public_passage = review.public_passage.locate(pages) if review.public_passage else None
    doc.category = review.category
    doc.reviewed_by = ctx.user_id
    doc.reviewed_at = datetime.now(UTC)  # Permanent evidence must ignore the demo clock.
    doc.review_binding = publication_binding(doc)
    doc.status = "published"
