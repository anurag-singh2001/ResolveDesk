"""Publication invariants independent of a live database or embedding model."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.models import EMBEDDING_DIMS, PolicyChunk, PolicyDocument
from app.core.tenancy import TenantContext
from app.rag.pdf_review import (
    InvalidDraft,
    PublicPassage,
    PublishReview,
    approve,
    draft_manifest,
    publication_binding,
    review_pages,
    review_token,
)


def _draft():
    ctx = TenantContext(uuid4(), uuid4(), uuid4(), "hq_owner", frozenset(), frozenset())
    doc = PolicyDocument(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        doc_key="synthetic",
        title="Returns",
        topic="refund",
        status="draft",
        source_type="pdf",
        uploaded_by=ctx.user_id,
        content_hash="f" * 64,
        page_count=2,
        version=1,
        effective_from=date(2025, 1, 1),
    )
    chunks = [
        PolicyChunk(
            section_ref=f"synthetic#{i}",
            heading="Returns",
            content=text,
            embedding=[1.0] * EMBEDDING_DIMS,
            meta={
                "number": str(i),
                "page_start": page,
                "page_end": page,
                "char_start": start,
                "char_end": start + len(text),
                "model": "test",
            },
        )
        for i, (page, start, text) in enumerate(
            [(1, 0, "Private. Public"), (1, 12, "lic rule. End."), (2, 0, "Last page.")], 1
        )
    ]
    doc.review_manifest = draft_manifest(doc, chunks)
    return doc, chunks, ctx


def test_overlap_has_one_copy_and_no_neighbours_in_approval():
    doc, chunks, ctx = _draft()
    pages = review_pages(doc, list(reversed(chunks)))
    assert pages == ["Private. Public rule. End.", "Last page."]
    membership = datetime.now(UTC)
    approval = PublishReview(
        category="policy",
        confirmed_original=True,
        review_token=review_token(doc, ctx, membership),
        public_passage=PublicPassage(page=1, title="Returns", excerpt="Public rule."),
    )
    with pytest.raises(InvalidDraft):
        approve(doc, pages, approval, ctx, membership + timedelta(seconds=1))
    assert doc.status == "draft"
    approve(doc, pages, approval, ctx, membership)
    assert doc.public_passage == {
        "page": 1,
        "title": "Returns",
        "start": 9,
        "end": 21,
        "excerpt": "Public rule.",
    }
    assert publication_binding(doc) == doc.review_binding
    doc.reviewed_by = uuid4()
    assert publication_binding(doc) != doc.review_binding


def test_real_review_time_does_not_follow_the_demo_clock(monkeypatch):
    from app.api import deps

    monkeypatch.setattr(deps, "_clock_offset", timedelta(days=30))
    doc, chunks, ctx = _draft()
    before = datetime.now(UTC)
    review = PublishReview(
        category="sop", confirmed_original=True, review_token=review_token(doc, ctx, before)
    )
    approve(doc, review_pages(doc, chunks), review, ctx, before)
    assert before <= doc.reviewed_at <= datetime.now(UTC)
    assert doc.public_passage is None


@pytest.mark.parametrize("change", ["tail", "embedding", "heading", "model", "location", "dates"])
def test_incomplete_or_changed_index_fails_closed(change):
    doc, chunks, _ = _draft()
    if change == "tail":
        del chunks[1]
    elif change == "embedding":
        chunks[1].embedding[-1] = 0.25
    elif change == "heading":
        chunks[0].heading = "Changed"
    elif change == "model":
        chunks[1].meta["model"] = "new"
    elif change == "location":
        doc.location_id = uuid4()
    else:
        doc.effective_to = date(2030, 1, 1)
    with pytest.raises(InvalidDraft):
        review_pages(doc, chunks)


@pytest.mark.parametrize("title", ["SOP ½", "123", "Returns.pdf", "Hi\u202e", "x@internal", "🔗"])
def test_public_title_rejects_unsafe_or_non_decimal_input(title):
    with pytest.raises(ValidationError):
        PublicPassage(page=1, title=title, excerpt="Exact")


def test_public_title_accepts_local_language_and_decimal_digits():
    assert PublicPassage(page=1, title="वापसी २", excerpt="Exact").title == "वापसी २"


def test_confirmation_is_explicit():
    for value in (False, "true", 1):
        with pytest.raises(ValidationError):
            PublishReview(review_token="f" * 64, confirmed_original=value, category="policy")
