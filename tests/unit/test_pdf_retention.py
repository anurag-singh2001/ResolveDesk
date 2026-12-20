"""Elapsed deadlines and activation checks, without a DB or simulated business clock."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import make_url

from app.core.models import PolicyDocument
from app.rag import pdf_retention as retention


@pytest.mark.parametrize("days", [0, 31, -1, None, True, "2", 1.0])
def test_reject_untrusted_retention(days):
    with pytest.raises(ValueError):
        retention._validate_days(days)


def test_expiry_is_local_midnight_then_elapsed_days_across_dst(monkeypatch):
    doc = PolicyDocument(
        doc_key="key",
        version=1,
        source_type="pdf",
        status="published",
        updated_at=datetime.now(UTC),
        effective_from=date(2024, 1, 1),
        effective_to=date(2025, 3, 9),
    )
    settings = {"business_timezone": "America/New_York"}
    cutoff = datetime(2025, 3, 9, 5, tzinfo=UTC)
    deadline = retention._deadline(doc, 1, settings)
    assert deadline.cutoff == cutoff and deadline.due_at == datetime(2025, 3, 10, 5, tzinfo=UTC)
    monkeypatch.setattr(retention, "_now", lambda: cutoff - timedelta(microseconds=1))
    assert retention.pdf_effective(doc, settings)
    monkeypatch.setattr(retention, "_now", lambda: cutoff)
    assert retention.pdf_expired(doc, settings) and not retention.pdf_effective(doc, settings)
    assert retention._summarize(1, [deadline], deadline.due_at - timedelta(microseconds=1)).due == 0
    at_due = retention._summarize(1, [deadline], deadline.due_at)
    assert at_due.due == 1 and at_due.overdue == 0
    assert retention._summarize(1, [deadline], deadline.due_at + timedelta(days=1)).overdue == 1


def test_earlier_expiry_wins_on_draft():
    doc = PolicyDocument(
        doc_key="key",
        version=1,
        source_type="pdf",
        status="draft",
        updated_at=datetime.now(UTC),
        created_at=datetime(2025, 1, 1, tzinfo=UTC),
        effective_to=date(2025, 1, 9),
    )
    deadline = retention._deadline(doc, 7, {"business_timezone": "UTC"})
    assert deadline.reason == "expired"
    assert deadline.cutoff == datetime(2025, 1, 9, tzinfo=UTC)
    assert deadline.draft_expires_at == datetime(2025, 1, 31, tzinfo=UTC)


@pytest.mark.parametrize(
    ("env", "host", "target", "actual"),
    [
        ("test", "example.invalid", "resolvedesk_test", "resolvedesk_test"),
        ("test", "127.0.0.1", "demo", "demo"),
        ("test", "127.0.0.1", "resolvedesk_test", "demo"),
        ("prod", "127.0.0.1", "resolvedesk_test", "resolvedesk_test"),
    ],
)
def test_purge_refuses_non_synthetic_target(monkeypatch, env, host, target, actual):
    monkeypatch.setattr(retention, "get_settings", lambda: SimpleNamespace(app_env=env))
    bind = SimpleNamespace(engine=SimpleNamespace(url=make_url(f"postgresql://{host}/{target}")))
    db = SimpleNamespace(get_bind=lambda: bind, scalar=lambda _: actual)
    with pytest.raises(PermissionError):
        retention.sweep(db, None, activate=True)


def test_legacy_date_overflow_cannot_block_all_retirements():
    doc = PolicyDocument(
        doc_key="key",
        version=1,
        source_type="pdf",
        status="published",
        updated_at=datetime.now(UTC),
        effective_to=date.max,
    )
    deadline = retention._deadline(doc, 30, {})
    assert deadline.reason == "needs_review" and deadline.due_at is None


def test_local_purge_needs_explicit_target_without_connection_overrides(monkeypatch):
    monkeypatch.setattr(retention, "get_settings", lambda: SimpleNamespace(app_env="test"))
    url = make_url("postgresql+psycopg://127.0.0.1:55439/resolvedesk_test")
    bind = SimpleNamespace(engine=SimpleNamespace(url=url))
    db = SimpleNamespace(get_bind=lambda: bind, scalar=lambda _: "resolvedesk_test")
    monkeypatch.delenv("RD_REHEARSAL", raising=False)
    assert not retention._synthetic_target(db)
    for name in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RD_REHEARSAL", "local-disposable")
    assert retention._synthetic_target(db)
    monkeypatch.setenv("PGHOSTADDR", "example.invalid")
    assert not retention._synthetic_target(db)
