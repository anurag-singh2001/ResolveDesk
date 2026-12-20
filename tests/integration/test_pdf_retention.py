"""Lifecycle tests use rollback-only organizations and no application clock."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.models import AuditEvent, PolicyChunk, PolicyDocument
from app.core.tenancy import load_context
from app.rag import pdf_retention as retention
from app.rag.case_policy import lock_policy_changes, select_case_policy
from tests.integration import test_case_policy as policies

scenario = policies.scenario


def _hq(s):
    db, case, _, member = s
    return load_context(db, case.tenant_id, member.user_id)


def _draft(s, created):
    db, case, _, _ = s
    doc = PolicyDocument(
        tenant_id=case.tenant_id,
        doc_key=f"pdf_{uuid4().hex}",
        source_type="pdf",
        status="draft",
        created_at=created,
        title="Draft secrets",
        version=1,
        topic="draft",
        source_uri="private",
        content_hash="b" * 64,
        effective_from=created.date(),
    )
    db.add(doc)
    db.flush()
    return doc


def test_late_sweep_freezes_old_setting_and_ignores_untrusted_cutoffs(scenario, monkeypatch):
    db, case, _, _ = scenario
    ctx = _hq(scenario)
    now = datetime.now(UTC)
    draft = _draft(scenario, now - timedelta(days=30))
    legacy = _draft(scenario, now - timedelta(days=100))
    legacy.status = "revoked"
    db.flush()
    monkeypatch.setattr(retention, "_now", lambda: now - timedelta(microseconds=1))
    assert not retention.draft_expired(draft)
    monkeypatch.setattr(retention, "_now", lambda: now)
    assert retention.draft_expired(draft)
    result = retention.preview(db, case.tenant_id)
    assert result.days == 7 and result.needs_review == 1 and result.due == 0
    assert draft.status == "draft"
    retention.configure(db, ctx, 1)
    assert draft.status == "revoked" and draft.retired_at == now
    assert (
        draft.purge_due_at == now + timedelta(days=7) and draft.retirement_reason == "draft_expired"
    )
    assert legacy.retired_at is None and legacy.purge_due_at is None
    new, _ = policies._publish(scenario)
    retention.retire(db, new, reason="superseded")
    assert new.purge_due_at == now + timedelta(days=1)
    assert new.retirement_reason == "superseded"
    monkeypatch.setattr(retention, "_now", lambda: now + timedelta(days=8))
    report = retention.sweep(db, case.tenant_id)
    assert report.due == report.overdue == 2 and report.needs_review == 1 and report.purged == 0
    assert new.public_passage and new.title and draft.title


def test_hold_release_purge_retry_and_redaction(scenario, monkeypatch):
    db, case, _, _ = scenario
    if not retention._synthetic_target(db):
        pytest.skip("Purge is only exercised on a disposable local test target")
    tid = case.tenant_id
    ctx = _hq(scenario)
    withdrawn, chunk = policies._publish(scenario)
    active, _ = policies._publish(scenario, topic="active")
    markdown = _draft(scenario, datetime.now(UTC) - timedelta(days=99))
    markdown.source_type = "markdown"
    markdown.status = "published"
    db.flush()
    lock_policy_changes(db, tid)
    retention.retire(db, withdrawn)
    db.flush()
    retention.set_hold(
        db, ctx, withdrawn.doc_key, "legal", expected_updated_at=withdrawn.updated_at
    )
    monkeypatch.setattr(retention, "_now", lambda: withdrawn.purge_due_at)
    assert select_case_policy(db, case).state == "none"
    held = retention.sweep(db, tid, activate=True)
    assert held.held == 1 and held.due == held.purged == 0 and db.get(PolicyChunk, chunk.id)
    assert (
        retention.set_hold(
            db, ctx, withdrawn.doc_key, None, expected_updated_at=withdrawn.updated_at
        ).due
        == 1
    )
    for _ in range(2):
        result = retention.sweep(db, tid, activate=True)
        assert result.purged == 1 and result.due == 0
    assert db.get(PolicyChunk, chunk.id) is None
    assert (
        active.status == markdown.status == "published" and active.public_passage and markdown.title
    )
    assert withdrawn.status == "revoked" and withdrawn.purged_at == withdrawn.purge_due_at
    for field in (
        "title",
        "topic",
        "source_uri",
        "content_hash",
        "review_binding",
        "review_manifest",
        "uploaded_by",
        "reviewed_by",
        "public_passage",
        "category",
        "page_count",
    ):
        assert not getattr(withdrawn, field)
    assert db.scalar(select(func.count()).select_from(PolicyChunk)) == 1
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.entity_id == withdrawn.id)))
    assert sum(e.event == "policy_pdf.purged" for e in events) == 1
    for entry in [repr(e.payload) for e in events] + [result.model_dump_json()]:
        for private in ("Internal manual", "Order help", "upload:synthetic", policies.EXCERPT):
            assert private not in entry


def test_recheck_hq_and_tenant_under_lock(scenario):
    db, case, _, member = scenario
    ctx = _hq(scenario)
    with pytest.raises(LookupError):
        retention.preview(db, uuid4())
    with pytest.raises(LookupError):
        retention.set_hold(
            db, ctx, "unknown", "investigation", expected_updated_at=retention._now()
        )
    member.role = "location_manager"
    db.flush()
    with pytest.raises(PermissionError):
        retention.configure(db, ctx, 1)
    assert retention.preview(db, case.tenant_id).days == 7
