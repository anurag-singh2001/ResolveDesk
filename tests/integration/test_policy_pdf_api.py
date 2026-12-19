"""Authenticated PDF upload, publication, and tenant/scope isolation."""

from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import delete, select

from app.core.db import tenant_session
from app.core.models import Brand, PolicyChunk, PolicyDocument, User
from app.core.tenancy import load_context, tenant_id_for
from app.rag.embeddings import HashEmbedder
from tests.helpers import login


def _pdf(*texts: str) -> bytes:
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture(autouse=True)
def patch_embedder(monkeypatch):
    from app.api import routes_policies

    def cached_embedder(*, local_files_only):
        assert local_files_only
        return HashEmbedder()

    monkeypatch.setattr(routes_policies, "FastEmbedder", cached_embedder)


@pytest.fixture
def uploaded_docs(app_engine):
    """Track and remove only synthetic PDF rows created by this test."""
    created: list[tuple[object, str]] = []
    yield created
    for tenant_id, doc_key in created:
        with tenant_session(tenant_id, app_engine) as session:
            doc = session.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
            if doc is None or doc.source_type != "pdf":
                continue
            session.execute(delete(PolicyChunk).where(PolicyChunk.document_id == doc.id))
            session.delete(doc)


def _headers(api, cfg, role):
    user = next(u for u in cfg.users if u.role == role)
    return login(api, cfg.slug, user.email)


def _upload(
    api,
    headers,
    uploaded_docs,
    tenant_slug,
    text="Refunds are available for verified missing items.",
    pdf=None,
    **overrides,
):
    data = {
        "title": "Staff only missing item SOP",
        "topic": "pdf_missing_items",
        "version": "1",
        "effective_from": datetime.now(UTC).date().isoformat(),
        "scope": "org",
        **overrides,
    }
    response = api.post(
        "/policies/uploads",
        headers=headers,
        data=data,
        files={"file": ("policy.pdf", pdf if pdf is not None else _pdf(text), "application/pdf")},
    )
    if response.status_code == 201:
        uploaded_docs.append((tenant_id_for(tenant_slug), response.json()["doc_key"]))
    return response


def test_hq_uploads_draft_and_customer_cannot_browse_it(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    customer = _headers(api, cfg, "customer")
    response = _upload(api, hq, uploaded_docs, cfg.slug)
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["status"] == "draft" and doc["source_type"] == "pdf"
    assert doc["page_count"] == 1 and doc["chunk_count"] == 1

    assert doc["doc_key"] in {d["doc_key"] for d in api.get("/policies/manage", headers=hq).json()}
    assert doc["doc_key"] not in {d["id"] for d in api.get("/policies", headers=hq).json()}
    assert doc["doc_key"] not in {d["id"] for d in api.get("/policies", headers=customer).json()}
    assert api.get(f"/policies/{doc['doc_key']}/1", headers=customer).status_code == 404
    assert api.get("/policies/manage", headers=customer).status_code == 403


def test_incomplete_or_malformed_pdf_leaves_no_draft(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    topic = "pdf_unreadable"
    for data, reason in (
        (_pdf("Private note", "", "Tail"), "Page 2"),
        (b"%PDF-1.7\nPrivate note", "could not be read"),
    ):
        response = _upload(api, hq, uploaded_docs, cfg.slug, pdf=data, topic=topic)
        assert response.status_code == 422
        assert reason in response.text and "Private note" not in response.text
    assert all(d["topic"] != topic for d in api.get("/policies/manage", headers=hq).json())


def test_failed_indexing_leaves_no_draft(api, seeded, tenant, uploaded_docs, monkeypatch):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    topic = "pdf_bad_embedding"
    pdf = _pdf("Private note", "Final clause")

    def fail(self, texts):
        raise RuntimeError(texts[0])

    for embed in (fail, lambda self, texts: [self._one(texts[0])]):
        monkeypatch.setattr(HashEmbedder, "embed", embed)
        response = _upload(api, hq, uploaded_docs, cfg.slug, pdf=pdf, topic=topic)
        assert response.status_code == 503
        assert "No draft was saved" in response.text and "Private note" not in response.text
    assert all(d["topic"] != topic for d in api.get("/policies/manage", headers=hq).json())


def test_non_hq_staff_cannot_upload(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    staff = next((u for u in cfg.users if u.role in {"location_manager", "franchisee_owner"}), None)
    if staff is None:
        pytest.skip("tenant has no scoped staff fixture")
    response = _upload(api, login(api, cfg.slug, staff.email), uploaded_docs, cfg.slug)
    assert response.status_code == 403


def test_canonical_markdown_policy_cannot_be_revoked(api, seeded, tenant):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    canonical = next(
        item
        for item in api.get("/policies", headers=hq).json()
        if not item["id"].startswith("pdf_")
    )

    response = api.post(f"/policies/{canonical['id']}/revoke", headers=hq)

    assert response.status_code == 409
    managed = {item["doc_key"]: item for item in api.get("/policies/manage", headers=hq).json()}
    assert managed[canonical["id"]]["status"] == "published"
    assert managed[canonical["id"]]["source_type"] == "markdown"


def test_publish_exposes_pdf_to_staff_and_rag_then_revoke_removes_it(
    api, app_engine, seeded, tenant, uploaded_docs
):
    from app.rag.retrieve import search_policies

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    tail = "lateconfirmation"
    pdf = _pdf("Refunds for verified missing items.", "coverage " * 390 + tail)
    response = _upload(api, hq, uploaded_docs, cfg.slug, pdf=pdf)
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["page_count"] == 2 and doc["chunk_count"] >= 4
    assert api.post(f"/policies/{doc['doc_key']}/publish", headers=hq).status_code == 200
    staff_docs = api.get("/policies", headers=hq).json()
    published = next(d for d in staff_docs if d["id"] == doc["doc_key"])
    assert published["sections"][0]["page_start"] == 1
    assert published["sections"][-1]["text"].endswith(tail)

    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        found = search_policies(
            session,
            HashEmbedder(),
            tail,
            include_pdfs=True,
            k=1,
            as_of=datetime.now(UTC).date(),
            topic="pdf_missing_items",
        )
    assert any(
        c.doc_key == doc["doc_key"] and c.page_start == 2 and tail in c.text
        for c in found.citations
    )

    assert api.post(f"/policies/{doc['doc_key']}/revoke", headers=hq).status_code == 200
    assert doc["doc_key"] not in {d["id"] for d in api.get("/policies", headers=hq).json()}
    with tenant_session(tid, app_engine) as session:
        after_revoke = search_policies(
            session,
            HashEmbedder(),
            tail,
            include_pdfs=True,
            as_of=datetime.now(UTC).date(),
            topic="pdf_missing_items",
        )
    assert not any(c.doc_key == doc["doc_key"] for c in after_revoke.citations)


def test_scope_options_and_cross_tenant_isolation(api, app_engine, seeded, tenant, uploaded_docs):
    own_cfg = seeded[tenant.name]
    other_cfg = next(v for k, v in seeded.items() if k != tenant.name)
    own_hq = _headers(api, own_cfg, "hq_owner")
    other_hq = _headers(api, other_cfg, "hq_owner")
    options = api.get("/policies/scopes", headers=own_hq)
    assert options.status_code == 200
    actual = options.json()
    assert all(set(item) == {"slug", "name"} for item in actual["brands"] + actual["locations"])
    tid = tenant_id_for(own_cfg.slug)
    with tenant_session(tid, app_engine) as session:
        configured_brands = set(session.scalars(select(Brand.slug)))
    assert {b["slug"] for b in actual["brands"]} == configured_brands

    uploaded = _upload(api, own_hq, uploaded_docs, own_cfg.slug)
    assert uploaded.status_code == 201, uploaded.text
    key = uploaded.json()["doc_key"]
    assert key not in {d["doc_key"] for d in api.get("/policies/manage", headers=other_hq).json()}
    assert api.post(f"/policies/{key}/publish", headers=other_hq).status_code == 404


def test_scoped_pdf_hidden_outside_assigned_brand_or_location(
    api, app_engine, seeded, tenant, uploaded_docs, monkeypatch
):
    from app.api import deps

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    scopes = api.get("/policies/scopes", headers=hq).json()
    manager = next(u for u in cfg.users if u.role == "location_manager" and u.locations)
    if len(scopes["brands"]) > 1:
        # Simulate a narrower assignment for the shared kitchen without changing memberships.
        scope = "brand"
        allowed, hidden = [b["slug"] for b in scopes["brands"][:2]]
        with tenant_session(tenant_id_for(cfg.slug), app_engine) as db:
            keep = db.scalar(select(Brand.id).where(Brand.slug == allowed))
        assert keep is not None

        def scoped_context(session, tenant_id, user_id):
            ctx = load_context(session, tenant_id, user_id)
            if ctx and ctx.role == "location_manager":
                return replace(ctx, brand_ids=frozenset({keep}))
            return ctx

        monkeypatch.setattr(deps, "load_context", scoped_context)
    else:
        scope = "location"
        hidden = next(s["slug"] for s in scopes["locations"] if s["slug"] not in manager.locations)
    response = _upload(
        api,
        hq,
        uploaded_docs,
        cfg.slug,
        title="Restricted policy",
        topic="pdf_scope",
        scope=scope,
        scope_slug=hidden,
    )
    assert response.status_code == 201, response.text
    key = response.json()["doc_key"]
    assert api.post(f"/policies/{key}/publish", headers=hq).status_code == 200
    assert api.get(f"/policies/{key}/1", headers=hq).status_code == 200
    staff = login(api, cfg.slug, manager.email)
    assert key not in {d["id"] for d in api.get("/policies", headers=staff).json()}
    assert api.get(f"/policies/{key}/1", headers=staff).status_code == 404


def test_withdrawal_during_browse_hides_title_and_text(
    api, seeded, tenant, uploaded_docs, monkeypatch
):
    from app.api import routes_policies

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    title = "Synthetic policy withdrawn during read"
    key = _upload(api, hq, uploaded_docs, cfg.slug, title=title).json()["doc_key"]
    assert api.post(f"/policies/{key}/publish", headers=hq).status_code == 200
    original = routes_policies._sections

    def after_withdrawal(db, docs):
        assert key in {d.doc_key for d in docs}
        assert api.post(f"/policies/{key}/revoke", headers=hq).status_code == 200
        return original(db, docs)

    monkeypatch.setattr(routes_policies, "_sections", after_withdrawal)
    result = api.get("/policies", headers=hq)
    assert result.status_code == 200
    assert key not in result.text and title not in result.text


def test_customer_pdf_case_citation_hides_internal_title_when_section_is_missing(
    api, app_engine, seeded, tenant, uploaded_docs
):
    from app.api.decision_sources import _resolve

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    customer = next(u for u in cfg.users if u.role == "customer")
    response = _upload(
        api,
        hq,
        uploaded_docs,
        cfg.slug,
        title="Internal escalation SOP — staff only",
        topic="pdf_private_title",
    )
    assert response.status_code == 201, response.text
    doc_key = response.json()["doc_key"]
    assert api.post(f"/policies/{doc_key}/publish", headers=hq).status_code == 200

    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        user_id = session.scalar(select(User.id).where(User.email == customer.email))
        ctx = load_context(session, tid, user_id)
        doc = session.scalar(select(PolicyDocument).where(PolicyDocument.doc_key == doc_key))
        assert ctx is not None and doc is not None
        source = _resolve(
            session,
            ctx,
            doc_key,
            f"{doc_key}#999",
            doc.version,
            "en",
        )
    assert source is None
