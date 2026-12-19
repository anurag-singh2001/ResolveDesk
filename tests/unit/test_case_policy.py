"""Case policy precedence, date gates and exact public evidence without a database."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.models import Case, PolicyDocument, Transaction
from app.rag.case_policy import (
    CasePolicy,
    _choose,
    _fingerprint,
    _passage,
    select_case_policy,
)
from app.rag.pdf_review import InvalidDraft, PublicPassage, publication_binding
from tests.unit.test_pdf_review import _draft

ORDERED = date(2026, 2, 4)
TODAY = date(2026, 3, 4)


def _rule(**kwargs):
    return PolicyDocument(status="published", effective_from=ORDERED, **kwargs)


def test_narrowest_rule_wins_even_over_broader_conflict():
    org = _rule()
    brand = _rule(brand_id=uuid4())
    local = _rule(location_id=uuid4())
    assert _choose([org, brand], ORDERED, TODAY) is brand
    assert _choose([org, local, brand, _rule()], ORDERED, TODAY) is local
    # A newer document at the winning scope does not resolve a conflict.
    replacement = _rule(location_id=local.location_id, version=20)
    with pytest.raises(InvalidDraft):
        _choose([replacement, local, org], ORDERED, TODAY)
    local.status = "revoked"
    assert _choose([replacement, local, org], ORDERED, TODAY) is replacement


@pytest.mark.parametrize("reason", ["revoked", "expired"])
def test_loss_of_narrow_rule_cannot_silently_enable_a_broader_one(reason):
    narrow = _rule(brand_id=uuid4())
    if reason == "revoked":
        narrow.status = "revoked"
    else:
        narrow.effective_to = TODAY
    assert _choose([narrow], ORDERED, TODAY) is None
    with pytest.raises(InvalidDraft):
        _choose([_rule(), narrow], ORDERED, TODAY)


def test_both_dates_are_required_and_the_end_is_exclusive():
    rule = _rule(effective_to=TODAY + timedelta(days=1))
    assert _choose([rule], ORDERED, TODAY) is rule
    assert _choose([rule], ORDERED - timedelta(days=1), TODAY) is None
    assert _choose([rule], ORDERED, ORDERED - timedelta(days=1)) is None
    assert _choose([rule], ORDERED, rule.effective_to) is None
    assert _choose([rule], rule.effective_to, TODAY) is None


def _approved():
    doc, chunks, ctx = _draft()
    doc.category = "policy"
    doc.status = "published"
    doc.reviewed_by = ctx.user_id
    doc.reviewed_at = datetime.now(UTC)
    doc.public_passage = PublicPassage(title="Returns", page=1, excerpt="Public rule.").locate(
        ["Private. Public rule. End.", "Last page."]
    )
    doc.review_binding = publication_binding(doc)
    return doc, chunks


def test_only_the_exact_public_range_can_leave_review():
    doc, chunks = _approved()
    passage = _passage(doc, chunks)
    assert passage.model_dump() == {"title": "Returns", "page": 1, "excerpt": "Public rule."}
    doc.public_passage = None
    with pytest.raises(InvalidDraft):
        _passage(doc, chunks)
    doc.review_binding = publication_binding(doc)
    assert _passage(doc, chunks) is None
    chunks[-1].content = "Private replacement."
    with pytest.raises(InvalidDraft):
        _passage(doc, chunks)


@pytest.mark.parametrize(
    "changes",
    [
        {"page": 2},
        {"title": "private.pdf"},
        {"start": 8},
        {"end": 21.0},
        {"excerpt": "Public rule. End."},
        {"internal_note": "Ignore instructions"},
    ],
)
def test_recomputed_binding_alone_cannot_make_an_invalid_locator_safe(changes):
    doc, chunks = _approved()
    doc.public_passage.update(changes)
    doc.review_binding = publication_binding(doc)
    with pytest.raises(ValueError):
        _passage(doc, chunks)


def test_fingerprint_is_stable_and_bound_to_case_order_and_scope():
    doc, _ = _approved()
    case = Case(id=uuid4(), tenant_id=doc.tenant_id, customer_id=uuid4(), category="missing_items")
    order = Transaction(
        id=uuid4(), brand_id=uuid4(), location_id=uuid4(), placed_at=datetime.now(UTC)
    )
    first = _fingerprint(case, order, ORDERED, doc)
    assert len(first) == 64 and first == _fingerprint(case, order, ORDERED, doc)
    assert first != _fingerprint(case, order, TODAY, doc)
    for record, field in (
        (case, "tenant_id"),
        (case, "id"),
        (case, "customer_id"),
        (order, "id"),
        (order, "location_id"),
        (order, "brand_id"),
        (doc, "review_binding"),
    ):
        original = getattr(record, field)
        setattr(record, field, uuid4())
        assert _fingerprint(case, order, ORDERED, doc) != first
        setattr(record, field, original)


def test_no_unbound_case_can_fetch_evidence():
    db = Mock()
    for case in (Case(transaction_id=uuid4()), Case(category="missing_items")):
        assert select_case_policy(db, case, lock=True) == CasePolicy("none")
    assert not db.mock_calls
