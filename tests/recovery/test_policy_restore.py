"""Opt-in physical restore drill. Never use a configured database as a template or drop target."""

import gc
import os
import re
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from app.api.deps import get_db_engine
from app.config import get_settings
from app.connectors.mock_connectors import MockPaymentConnector
from app.core.db import tenant_session
from app.core.models import (
    ActionProposal,
    Approval,
    Execution,
    PolicyChunk,
    PolicyDocument,
    User,
)
from app.core.tenancy import load_context
from app.engine import executor, lifecycle
from app.engine.approvals import check_usable, decide
from app.main import create_app
from app.rag.case_policy import lock_policy_changes
from app.rag.embeddings import HashEmbedder
from app.rag.retrieve import search_policies
from mocks.registry import get_mock, merchant_id_for
from tests.integration import test_case_guidance as guidance
from tests.integration import test_cases_api as cases
from tests.integration import test_policy_pdf_api as pdf

flow = cases.flow
clean_mocks = cases.clean_mocks
patch_embedder = pdf.patch_embedder
uploaded_docs = pdf.uploaded_docs


def _local_urls(settings):
    raw = [
        settings.test_database_url,
        settings.test_migration_database_url,
        settings.test_maint_database_url,
    ]
    roles = ["resolvedesk_app", "neondb_owner", "resolvedesk_maint"]
    urls = [make_url(value) for value in raw]
    if (
        settings.app_env != "test"
        or settings.engine_mode != "deterministic"
        or settings.scheduler_enabled
        or settings.mock_state_file
        or settings.database_url
        or settings.migration_database_url
        or settings.maint_database_url
        or [u.username for u in urls] != roles
        or len({u.port for u in urls}) != 1
        or any(
            u.drivername != "postgresql+psycopg"
            or u.host != "127.0.0.1"
            or u.database != "resolvedesk_test"
            or u.query
            or not u.port
            for u in urls
        )
        or any(os.getenv(name) for name in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))
    ):
        raise ValueError("Requires a dedicated loopback test cluster and no application targets")
    return urls


def test_rehearsal_rejects_unsafe_targets():
    from app.config import Settings

    settings = Settings(_env_file=None, app_env="test")
    for prefix, role in zip(
        ("", "migration_", "maint_"),
        ("resolvedesk_app", "neondb_owner", "resolvedesk_maint"),
        strict=True,
    ):
        url = f"postgresql+psycopg://{role}@127.0.0.1:5432/resolvedesk_test"
        setattr(settings, f"test_{prefix}database_url", url)
    for field, value in [
        ("database_url", "configured"),
        ("test_maint_database_url", url.replace("127.0.0.1", "remote.invalid")),
        ("test_maint_database_url", url + "?hostaddr=192.0.2.1"),
        ("test_maint_database_url", url.replace("resolvedesk_test", "production")),
        ("scheduler_enabled", True),
    ]:
        with pytest.raises(ValueError):
            _local_urls(settings.model_copy(update={field: value}))


@contextmanager
def _copy(admin, source=None):
    # No caller-supplied identifiers. Only drop a database after our CREATE succeeded.
    if source is not None and not re.fullmatch(r"rd_rehearsal_[0-9a-f]{32}_source", source):
        raise ValueError("Invalid synthetic source")
    name = f"rd_rehearsal_{uuid4().hex}_" + ("restored" if source else "source")
    template = source or "template0"
    with admin.connect() as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name} TEMPLATE {template}")
        try:
            conn.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {name} FROM PUBLIC")
            conn.exec_driver_sql(
                f"GRANT CONNECT ON DATABASE {name} TO resolvedesk_app, resolvedesk_maint"
            )
            yield name
        finally:
            gc.collect()
            conn.exec_driver_sql(f"DROP DATABASE {name}")
            assert not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": name})
            kind = "restored" if source else "source"
            print(f"{kind} copy dropped and verified absent at {datetime.now(UTC).isoformat()}")


@pytest.fixture(scope="session")
def cluster():
    if os.getenv("RD_REHEARSAL") != "local-disposable":
        pytest.skip("dedicated local restore drill only")
    app, owner, maint = _local_urls(get_settings())
    admin = create_engine(owner, isolation_level="AUTOCOMMIT")
    try:
        with _copy(admin) as source:
            engines = [create_engine(u.set(database=source)) for u in (app, owner, maint)]
            try:
                with engines[1].begin() as db:
                    for stmt in (
                        "CREATE EXTENSION vector",
                        "CREATE SCHEMA lg",
                        "GRANT USAGE, CREATE ON SCHEMA lg TO resolvedesk_app",
                        "GRANT USAGE ON SCHEMA public TO resolvedesk_app, resolvedesk_maint",
                        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, "
                        "UPDATE, DELETE ON TABLES TO resolvedesk_app",
                        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT "
                        "ON SEQUENCES TO resolvedesk_app",
                    ):
                        db.exec_driver_sql(stmt)
                cfg = Config("alembic.ini")
                cfg.attributes["url"] = engines[1].url
                command.upgrade(cfg, "head")
                yield admin, source, engines
            finally:
                for engine in engines:
                    engine.dispose()
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def app_engine(cluster):
    return cluster[2][0]


@pytest.fixture(scope="session")
def owner_engine(cluster):
    return cluster[2][1]


@pytest.fixture(scope="session")
def maint_engine(cluster):
    return cluster[2][2]


@contextmanager
def _snapshot(cluster):
    admin, source, engines = cluster
    with engines[0].connect() as db:
        point = db.scalar(select(func.clock_timestamp()))
    for engine in engines:
        engine.dispose()
    gc.collect()
    with _copy(admin, source) as name:
        print(f"Frozen synthetic source, restore point {point.isoformat()}")
        restored = create_engine(engines[0].url.set(database=name))
        try:
            yield restored, point
        finally:
            restored.dispose()


def _pdfs(db):
    return list(db.scalars(select(PolicyDocument).where(PolicyDocument.source_type == "pdf")))


def _reconcile(db, tid, evidence):
    """Offline drill only. No restored publication is automatically trusted or reactivated."""
    from app.rag.pdf_retention import sweep

    lock_policy_changes(db, tid)
    docs = _pdfs(db)
    keys = {(d.tenant_id, d.id, d.version) for d in docs}
    trusted = bool(keys) and keys == evidence.keys()
    for doc in docs:
        doc.status = "revoked"
        if not trusted:
            doc.retirement_reason = "quarantined"
            doc.retired_at = doc.purge_due_at = None
            continue
        record = evidence[(tid, doc.id, doc.version)]
        assert record.status == "revoked" and record.retired_at and record.purge_due_at
        doc.retirement_reason = record.retirement_reason
        doc.retired_at = record.retired_at
        doc.purge_due_at = record.purge_due_at
        doc.retention_hold = record.retention_hold
    db.flush()
    if trusted:
        sweep(db, tid)
        sweep(db, tid, activate=True)


@pytest.mark.skipif(
    os.getenv("RD_REHEARSAL") != "local-disposable", reason="dedicated local restore drill only"
)
@pytest.mark.parametrize("trusted", [False, True], ids=["incomplete", "independent"])
def test_restore_before_withdrawal(
    cluster, app_engine, api, flow, uploaded_docs, seeded, monkeypatch, trusted
):
    from app.rag.pdf_retention import sweep

    tid, cfg, hq = flow["tid"], flow["cfg"], flow["hq"]
    key = guidance._policy(api, cfg, hq, uploaded_docs)
    draft = pdf._upload(api, hq, uploaded_docs, cfg.slug, topic="old_draft").json()["doc_key"]
    opened = cases._open(api, flow)
    pid = UUID(opened["proposal_id"])
    path = "/cases/" + opened["id"]
    assert guidance.EXCERPT in api.get(path, headers=flow["customer"]).text
    with tenant_session(tid, app_engine) as db:
        # Simulate a draft that should have been cleaned up during downtime.
        old = pdf._document(db, draft)
        old.created_at = datetime.now(UTC) - timedelta(days=65)
        email = next(u.email for u in cfg.users if u.role == "hq_owner")
        ctx = load_context(db, tid, db.scalar(select(User.id).where(User.email == email)))
        decide(db, ctx, pid, "approved", datetime.now(UTC))
    executor._reserve(app_engine, ctx, pid, datetime.now(UTC))
    with _snapshot(cluster) as (restored, point):
        # Outside the old copy, one payment completes and HQ removes the PDF.
        assert lifecycle.execute_and_verify(app_engine, tid, pid) == "resolved"
        assert api.post(f"/policies/{key}/revoke", headers=hq).status_code == 200
        with tenant_session(tid, app_engine) as db:
            sweep(db, tid)
            sweep(db, tid, activate=True)
        with tenant_session(tid, app_engine) as db:
            assert pdf._document(db, key).retired_at >= point
            assert pdf._document(db, draft).purged_at is not None
            columns = [
                PolicyDocument.tenant_id,
                PolicyDocument.id,
                PolicyDocument.version,
                PolicyDocument.status,
                PolicyDocument.retired_at,
                PolicyDocument.purge_due_at,
                PolicyDocument.retirement_reason,
                PolicyDocument.retention_hold,
            ]
            evidence = {
                (r.tenant_id, r.id, r.version): r
                for r in db.execute(select(*columns).where(PolicyDocument.source_type == "pdf"))
            }
        if not trusted:
            evidence.popitem()

        with restored.connect() as db:
            assert db.scalar(select(PolicyDocument.id)) is None  # no tenant context
        with tenant_session(tid, restored) as db:
            assert pdf._document(db, key).status == "published"
            assert (
                db.scalar(select(Execution.status).where(Execution.proposal_id == pid))
                == "submitted"
            )
            _reconcile(db, tid, evidence)
        with tenant_session(tid, restored) as db:
            doc = pdf._document(db, key)
            assert all(d.status == "revoked" for d in _pdfs(db))
            if trusted:
                old = pdf._document(db, draft)
                assert old.purged_at and old.public_passage is None
                assert (
                    db.scalar(select(PolicyChunk.id).where(PolicyChunk.document_id == old.id))
                    is None
                )
            else:
                assert all(d.retirement_reason == "quarantined" for d in _pdfs(db))
            assert not search_policies(
                db,
                HashEmbedder(),
                "missing",
                topic=doc.topic,
                as_of=point.date(),
                include_pdfs=True,
            ).citations
            proposal = db.get(ActionProposal, pid)
            approval = db.scalar(select(Approval).where(Approval.proposal_id == pid))
            assert (
                check_usable(approval, proposal, datetime.now(UTC)).reason == "case_policy_changed"
            )

        def forbid_send(*args, **kwargs):
            pytest.fail("restored work attempted a second send")

        monkeypatch.setattr(MockPaymentConnector, "refund", forbid_send)
        assert lifecycle.reconcile_and_verify(restored, tid, pid) == "resolved"
        assert executor.execute_refund(restored, ctx, pid).status == "succeeded"
        assert len(get_mock("payment").operations(merchant_id_for(tid))) == 1
        app = create_app()
        app.dependency_overrides[get_db_engine] = lambda: restored
        client = TestClient(app)
        other = next(pack for pack in seeded.values() if pack.slug != cfg.slug)
        assert client.get(path, headers=pdf._headers(client, other, "hq_owner")).status_code == 404
        assert client.get(f"/policies/{key}/1", headers=hq).status_code == 404
        for headers in (hq, flow["customer"]):
            response = client.get(path, headers=headers)
            assert response.json()["stage"] == "confirmed"
            assert response.json()["policy_evidence"]["state"] == "blocked"
            assert guidance.EXCERPT not in response.text and key not in response.text
        print("Verified stale evidence blocked, payment reconciled once, copy expires on exit")
