"""Deterministic PDF evidence for a case the caller has already authorized.

Only a reviewed policy with topic case_<configured issue> opts in. Never put this
result in model input, checkpoints, logs or audit payloads. Persist only its
fingerprint and compare against a fresh selection before using the evidence.
"""

import hashlib
import json
import struct
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.business_time import business_date
from app.core.models import Case, Membership, PolicyChunk, PolicyDocument, Transaction, User
from app.core.settings_resolver import effective_settings, tenant_pack
from app.rag.pdf_review import InvalidDraft, PublicPassage, publication_binding, review_pages


@dataclass(frozen=True, repr=False)
class CasePolicy:
    state: Literal["none", "valid", "blocked"]
    fingerprint: str = ""
    # The only display fields eligible for the customer's own case. Always untrusted.
    title: str | None = None
    page: int | None = None
    excerpt: str | None = None
    staff_title: str | None = None
    staff_key: str | None = None
    staff_version: int | None = None


_NONE = CasePolicy("none")
_BLOCKED = CasePolicy("blocked", "blocked")


def _tenant_lock(tenant_id: UUID):
    return func.hashtextextended(f"case-policy:{tenant_id}", 0)


def lock_policy_changes(db: Session, tenant_id: UUID) -> None:
    """Take before locking a PDF for publication or withdrawal, using the authenticated tenant."""
    db.execute(select(func.pg_advisory_xact_lock(_tenant_lock(tenant_id))))


def _rank(doc: PolicyDocument) -> int:
    if doc.location_id is not None:
        return 2
    return 1 if doc.brand_id is not None else 0


def _choose(scoped: list[PolicyDocument], ordered: date, today: date) -> PolicyDocument | None:
    """Keep a withdrawn narrower rule from silently yielding to a broader one."""
    applicable = [
        d
        for d in scoped
        if d.effective_from <= ordered and (d.effective_to is None or ordered < d.effective_to)
    ]
    current = [
        d
        for d in applicable
        if d.status == "published"
        and d.effective_from <= today
        and (d.effective_to is None or today < d.effective_to)
    ]
    if not current:
        return None
    best = max(map(_rank, applicable))
    winners = [d for d in current if _rank(d) == best]
    if len(winners) != 1:
        raise InvalidDraft
    return winners[0]


def _passage(doc: PolicyDocument, chunks: list[PolicyChunk]) -> PublicPassage | None:
    """Reconstruct every page even for a staff-only publication. Return no chunk text."""
    if not doc.review_binding or publication_binding(doc) != doc.review_binding:
        raise InvalidDraft
    pages = review_pages(doc, chunks)
    stored = doc.public_passage
    if stored is None:
        return None
    if not isinstance(stored, dict) or any(
        type(stored.get(k)) is not int for k in ("start", "end")
    ):
        raise InvalidDraft
    passage = PublicPassage.model_validate({k: stored[k] for k in ("title", "page", "excerpt")})
    if passage.locate(pages) != stored:
        raise InvalidDraft
    return passage


def _fingerprint(case: Case, order: Transaction, ordered: date, doc: PolicyDocument) -> str:
    # The publication binding includes the manifest, scope, dates, reviewer and audience.
    # Recheck today's validity on every read without invalidating approvals at midnight.
    material = [
        "case-policy-v1",
        case.tenant_id,
        case.id,
        case.category,
        case.customer_id,
        order.id,
        order.location_id,
        order.brand_id,
        order.placed_at.astimezone(UTC).isoformat(),
        ordered,
        doc.review_binding,
    ]
    encoded = json.dumps(material, default=str, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def select_case_policy(db: Session, case: Case, *, lock: bool = False) -> CasePolicy:
    """Use a tenant-scoped session. Lock through the caller's decision transaction if requested."""
    if not case.transaction_id or not case.category:
        return _NONE
    if lock:
        # An empty result has no row to lock. Take the shared lock in a separate
        # statement so the subsequent SELECT sees a just-committed publication.
        db.execute(select(func.pg_advisory_xact_lock_shared(_tenant_lock(case.tenant_id))))
    rule = (
        PolicyDocument.tenant_id == case.tenant_id,
        PolicyDocument.source_type == "pdf",
        PolicyDocument.category == "policy",
        PolicyDocument.topic == f"case_{case.category}",
    )
    # One round trip for the common case where no PDF has opted in. Re-read the
    # case/order relationship even if a caller has kept an older ORM instance.
    published = select(PolicyDocument.id).where(*rule, PolicyDocument.status == "published")
    match = db.execute(
        select(Transaction, published.exists())
        .join(Case, Case.transaction_id == Transaction.id)
        .where(
            Case.tenant_id == case.tenant_id,
            Case.id == case.id,
            Case.category == case.category,
            Case.customer_id == case.customer_id,
            Transaction.tenant_id == case.tenant_id,
            Transaction.id == case.transaction_id,
            Transaction.customer_id == Case.customer_id,
        )
        .execution_options(populate_existing=True)
    ).one_or_none()
    if match is None:
        return _BLOCKED
    order, has_policy = match
    if not has_policy:
        return _NONE
    pack = tenant_pack(db)
    if case.category not in pack.issue_categories:
        return _NONE
    settings = effective_settings(db, order.brand_id, order.location_id, pack=pack)
    ordered = business_date(order.placed_at, settings)
    candidates = (
        select(PolicyDocument)
        .where(
            *rule,
            PolicyDocument.status.in_(("published", "revoked")),
            or_(
                and_(PolicyDocument.location_id.is_(None), PolicyDocument.brand_id.is_(None)),
                PolicyDocument.brand_id == order.brand_id,
                PolicyDocument.location_id == order.location_id,
            ),
        )
        .order_by(PolicyDocument.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        # Same parent-first order as publish/revoke. Never lock cases or orders here.
        candidates = candidates.with_for_update(read=True)
    scoped = list(db.scalars(candidates))
    try:
        # The order uses outlet settings. Retirement uses the tenant-wide clock.
        today = business_date(datetime.now(UTC), effective_settings(db, pack=pack))
        doc = _choose(scoped, ordered, today)
        if doc is None:
            return _NONE
        # Recheck publication and reviewer authority as we fetch the index. A
        # withdrawal, edit or loss of HQ rights yields no verifiable pages.
        indexed = (
            select(PolicyChunk)
            .join(PolicyDocument, PolicyDocument.id == PolicyChunk.document_id)
            .join(User, User.id == PolicyDocument.reviewed_by)
            .join(Membership, Membership.user_id == User.id)
            .where(
                PolicyChunk.tenant_id == case.tenant_id,
                PolicyDocument.tenant_id == case.tenant_id,
                PolicyDocument.id == doc.id,
                PolicyDocument.status == "published",
                PolicyDocument.review_binding == doc.review_binding,
                PolicyDocument.updated_at == doc.updated_at,
                User.tenant_id == case.tenant_id,
                User.erased_at.is_(None),
                Membership.tenant_id == case.tenant_id,
                Membership.role == "hq_owner",
                Membership.updated_at <= PolicyDocument.reviewed_at,
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            indexed = indexed.with_for_update(read=True)
        passage = _passage(doc, list(db.scalars(indexed)))
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error):
        # Malformed stored data fails closed. Database errors still abort the transaction.
        return _BLOCKED
    return CasePolicy(
        "valid",
        _fingerprint(case, order, ordered, doc),
        title=passage.title if passage else None,
        page=passage.page if passage else None,
        excerpt=passage.excerpt if passage else None,
        staff_title=doc.title,
        staff_key=doc.doc_key,
        staff_version=doc.version,
    )
