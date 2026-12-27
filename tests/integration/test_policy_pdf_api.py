"""Authenticated PDF upload, publication, and tenant/scope isolation."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import delete, select

from app.core.auth import issue_token
from app.core.db import tenant_session
from app.core.models import Brand, Membership, PolicyChunk, PolicyDocument, User
from app.core.tenancy import load_context, tenant_id_for
from app.rag.embeddings import HashEmbedder
from app.rag.pdf_review import publication_binding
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


def _document(session, key):
    return session.scalars(select(PolicyDocument).where(PolicyDocument.doc_key == key)).one()


def _review(api, hq, key):
    response = api.get(f"/policies/{key}/review", headers=hq)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    review = response.json()
    assert review["doc_key"] == key and review["reviewable"] and review["review_token"]
    return review


def _approval(review, **changes):
    return {
        "review_token": review["review_token"],
        "category": "sop",
        "confirmed_original": True,
        **changes,
    }


def _publish(api, hq, key, review=None, **changes):
    body = _approval(review or _review(api, hq, key), **changes)
    response = api.post(f"/policies/{key}/publish", headers=hq, json=body)
    assert response.status_code == 200, response.text
    return response.json()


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
    assert doc["reviewable"] and not doc["has_public_passage"]
    assert doc["category"] is None and doc["reviewed_at"] is None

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
    review = _review(api, hq, doc["doc_key"])
    assert review["pages"] == ["Refunds for verified missing items.", "coverage " * 390 + tail]
    assert review["content_hash"] == hashlib.sha256(pdf).hexdigest()
    result = _publish(api, hq, doc["doc_key"], review)
    assert not result["has_public_passage"] and result["category"] == "sop"
    staff_docs = api.get("/policies", headers=hq).json()
    published = next(d for d in staff_docs if d["id"] == doc["doc_key"])
    assert published["sections"][0]["page_start"] == 1
    assert published["sections"][-1]["text"].endswith(tail)

    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        stored = _document(session, doc["doc_key"])
        assert stored.public_passage is None and stored.review_binding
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
    body = _approval(_review(api, own_hq, key))
    assert api.get(f"/policies/{key}/review", headers=other_hq).status_code == 404
    assert api.post(f"/policies/{key}/publish", headers=other_hq, json=body).status_code == 404
    assert api.post(f"/policies/{key}/revoke", headers=other_hq).status_code == 404
    with tenant_session(tenant_id_for(other_cfg.slug), app_engine) as session:
        lookup = select(PolicyDocument.id).where(PolicyDocument.doc_key == key)
        assert session.scalar(lookup) is None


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
    _publish(api, hq, key)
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
    _publish(api, hq, key)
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
    _publish(api, hq, doc_key)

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


def test_only_hq_can_review_and_publish_an_exact_passage(
    api, app_engine, seeded, tenant, uploaded_docs
):
    from app.rag.retrieve import search_policies

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    staff = _headers(api, cfg, "location_manager")
    customer = _headers(api, cfg, "customer")
    excerpt = "Report missing items through your order."
    prefix = "Internal routing notes. "
    pdf = _pdf("Restricted introduction.", prefix + excerpt + " Internal escalation steps.")
    key = _upload(api, hq, uploaded_docs, cfg.slug, pdf=pdf, version="3").json()["doc_key"]
    url = f"/policies/{key}"
    review = _review(api, hq, key)
    passage = {"page": 2, "title": "Missing items & orders", "excerpt": excerpt}
    body = _approval(review, public_passage=passage, category="policy")
    for headers in (staff, customer):
        for denied in (
            api.get(f"{url}/review", headers=headers),
            api.post(f"{url}/publish", headers=headers, json=body),
            api.post(f"{url}/revoke", headers=headers),
        ):
            assert denied.status_code == 403
            assert excerpt not in denied.text and review["review_token"] not in denied.text

    published = _publish(api, hq, key, review, public_passage=passage, category="policy")
    assert published["category"] == "policy" and published["has_public_passage"]
    assert published["reviewed_at"] and published["status"] == "published"
    assert {"review_token", "pages", "public_passage", "review_binding"}.isdisjoint(published)
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        doc = _document(session, key)
        assert doc.version == 3 and doc.content_hash == review["content_hash"]
        assert doc.review_manifest and doc.review_binding and doc.category == "policy"
        assert doc.reviewed_by == doc.uploaded_by and doc.reviewed_by is not None
        assert doc.reviewed_at == datetime.fromisoformat(published["reviewed_at"])
        # Explicit approval alone must not enable the future customer evidence path.
        found = search_policies(
            session, HashEmbedder(), excerpt, as_of=doc.effective_from, topic=doc.topic
        )
        assert key not in found.considered and all(c.doc_key != key for c in found.citations)
        assert doc.public_passage == {
            **passage,
            "start": len(prefix),
            "end": len(prefix) + len(excerpt),
        }
        session.expunge(doc)
    assert publication_binding(doc) == doc.review_binding
    approved = doc.public_passage
    for change in ({"title": "Edited"}, {"page": 1}, {"excerpt": "A different claim"}):
        doc.public_passage = approved | change
        assert publication_binding(doc) != doc.review_binding
    doc.public_passage = None
    assert publication_binding(doc) != doc.review_binding
    doc.public_passage = approved
    doc.category = "catalogue"
    assert publication_binding(doc) != doc.review_binding
    assert api.post(f"{url}/publish", headers=hq, json=body).status_code == 409
    assert excerpt in api.get(f"{url}/2", headers=staff).text
    assert api.get(f"{url}/2", headers=customer).status_code == 404
    listing = api.get("/policies", headers=customer)
    assert listing.status_code == 200
    hidden = (key, review["title"], prefix, passage["title"], excerpt, review["content_hash"])
    for private in hidden:
        assert private not in listing.text


def test_publication_requires_confirmation_and_a_safe_unambiguous_passage(
    api, seeded, tenant, uploaded_docs
):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    pdf = _pdf("Repeat. Repeat. Exact wording.", "Second page.")
    key = _upload(api, hq, uploaded_docs, cfg.slug, pdf=pdf).json()["doc_key"]
    review = _review(api, hq, key)
    url = f"/policies/{key}/publish"
    passage = {"title": "Reporting an issue", "page": 1, "excerpt": "Exact wording."}
    assert api.post(url, headers=hq).status_code == 422
    for changes in ({"confirmed_original": False}, {"category": "other"}):
        assert api.post(url, headers=hq, json=_approval(review, **changes)).status_code == 422
    for invalid in (
        {"title": " "},
        {"title": "A"},
        {"title": "A" * 101},
        {"title": "private.pdf"},
        {"title": " Reporting an issue"},
        {"title": "https://example.test"},
        {"title": "<b>Title</b>"},
        {"page": 0},
        {"page": 2},
        {"page": 3},
        {"excerpt": " "},
        {"excerpt": " Exact wording."},
        {"excerpt": "Repeat."},
        {"excerpt": "exact wording."},
        {"excerpt": "A" * 1201},
    ):
        body = _approval(review, public_passage=passage | invalid)
        response = api.post(url, headers=hq, json=body)
        assert response.status_code == 422, invalid
    # A rejected attempt must neither consume the draft nor publish a partial review.
    assert _publish(api, hq, key, review, category="catalogue")["category"] == "catalogue"


def test_stale_version_scope_dates_and_content_cannot_be_published(
    api, app_engine, seeded, tenant, uploaded_docs
):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    key = _upload(api, hq, uploaded_docs, cfg.slug).json()["doc_key"]
    body = _approval(_review(api, hq, key))
    url = f"/policies/{key}/publish"
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        brand = session.scalar(select(Brand.id))
    assert brand is not None
    # Change one fact at a time on this synthetic draft, restoring it before the next check.
    for field, changed in (
        ("version", 2),
        ("brand_id", brand),
        ("effective_from", date(2020, 1, 1)),
        ("content_hash", "0" * 64),
    ):
        with tenant_session(tid, app_engine) as session:
            doc = _document(session, key)
            original = getattr(doc, field)
            setattr(doc, field, changed)
        assert api.post(url, headers=hq, json=body).status_code == 409, field
        with tenant_session(tid, app_engine) as session:
            doc = _document(session, key)
            assert doc.status == "draft" and doc.review_binding is None
            setattr(doc, field, original)

    with tenant_session(tid, app_engine) as session:
        lookup = select(PolicyChunk).where(PolicyChunk.section_ref == f"{key}#1")
        chunk = session.scalars(lookup).one()
        chunk.content = "X" + chunk.content[1:]
    assert api.post(url, headers=hq, json=body).status_code == 409
    with tenant_session(tid, app_engine) as session:
        doc = _document(session, key)
        session.execute(delete(PolicyChunk).where(PolicyChunk.document_id == doc.id))
    assert api.get(f"/policies/{key}/review", headers=hq).status_code == 409
    assert api.post(url, headers=hq, json=body).status_code == 409


def test_legacy_draft_requires_reupload_and_legacy_publication_stays_staff_only(
    api, app_engine, seeded, tenant, uploaded_docs
):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    key = _upload(api, hq, uploaded_docs, cfg.slug).json()["doc_key"]
    body = _approval(_review(api, hq, key))
    tid = tenant_id_for(cfg.slug)
    with tenant_session(tid, app_engine) as session:
        _document(session, key).review_manifest = None
    managed = api.get("/policies/manage", headers=hq).json()
    item = next(d for d in managed if d["doc_key"] == key)
    assert not item["reviewable"] and not item["has_public_passage"]
    assert api.get(f"/policies/{key}/review", headers=hq).status_code == 409
    assert api.post(f"/policies/{key}/publish", headers=hq, json=body).status_code == 409
    with tenant_session(tid, app_engine) as session:
        _document(session, key).status = "published"
    staff = _headers(api, cfg, "location_manager")
    customer = _headers(api, cfg, "customer")
    assert api.get(f"/policies/{key}/1", headers=staff).status_code == 200
    assert api.get(f"/policies/{key}/1", headers=customer).status_code == 404


@pytest.fixture
def temporary_hq(app_engine, seeded, tenant):
    """A separate reviewer whose membership can change without editing any seeded identity."""
    tid = tenant_id_for(seeded[tenant.name].slug)
    uid = uuid4()
    with tenant_session(tid, app_engine) as session:
        user = User(
            id=uid, tenant_id=tid, email=f"{uid}@example.test", display_name="Synthetic reviewer"
        )
        session.add(user)
        session.flush()
        session.add(Membership(tenant_id=tid, user_id=uid, role="hq_owner"))
    yield uid, {"Authorization": f"Bearer {issue_token(tid, uid)}"}
    with tenant_session(tid, app_engine) as session:
        session.execute(delete(User).where(User.id == uid))


def test_review_is_personal_and_does_not_survive_lost_hq_authority(
    api, app_engine, seeded, tenant, temporary_hq, uploaded_docs
):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    reviewer_id, reviewer = temporary_hq
    key = _upload(api, hq, uploaded_docs, cfg.slug).json()["doc_key"]
    url = f"/policies/{key}"
    body = _approval(_review(api, reviewer, key))
    assert api.post(f"{url}/publish", headers=hq, json=body).status_code == 409
    tid = tenant_id_for(cfg.slug)
    for status in (403, 401):
        with tenant_session(tid, app_engine) as session:
            lookup = select(Membership).where(Membership.user_id == reviewer_id)
            member = session.scalars(lookup).one()
            if status == 403:
                member.role = "location_manager"
            else:
                session.delete(member)
        assert api.get(f"{url}/review", headers=reviewer).status_code == status
        assert api.post(f"{url}/publish", headers=reviewer, json=body).status_code == status
        assert api.post(f"{url}/revoke", headers=reviewer).status_code == status
        if status == 403:
            # Restoring the same row must not restore an earlier review.
            with tenant_session(tid, app_engine) as session:
                session.scalars(lookup).one().role = "hq_owner"
            assert api.post(f"{url}/publish", headers=reviewer, json=body).status_code == 409
            body = _approval(_review(api, reviewer, key))
    assert _review(api, hq, key)["status"] == "draft"
    # A new HQ membership for the same account must require a fresh review.
    with tenant_session(tid, app_engine) as session:
        session.add(Membership(tenant_id=tid, user_id=reviewer_id, role="hq_owner"))
    assert api.post(f"{url}/publish", headers=reviewer, json=body).status_code == 409
    _publish(api, reviewer, key)
    with tenant_session(tid, app_engine) as session:
        doc = _document(session, key)
        assert doc.reviewed_by == reviewer_id and doc.reviewed_by != doc.uploaded_by


def test_simultaneous_publish_and_withdraw_leave_document_revoked(
    api, app_engine, seeded, tenant, uploaded_docs, monkeypatch
):
    from app.api import deps

    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    key = _upload(api, hq, uploaded_docs, cfg.slug).json()["doc_key"]
    url = f"/policies/{key}"
    body = _approval(_review(api, hq, key))
    gate = Barrier(2, timeout=30)

    def synchronize_requests(session, tenant_id, user_id):
        ctx = load_context(session, tenant_id, user_id)
        gate.wait()
        return ctx

    def post(action):
        data = body if action == "publish" else None
        return api.post(f"{url}/{action}", headers=hq, json=data).status_code

    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr(deps, "load_context", synchronize_requests)
        published, revoked = pool.map(post, ("publish", "revoke"))
    assert revoked == 200 and published in (200, 409)
    assert api.post(f"{url}/publish", headers=hq, json=body).status_code == 409
    assert api.get(f"{url}/1", headers=hq).status_code == 404
    with tenant_session(tenant_id_for(cfg.slug), app_engine) as session:
        assert _document(session, key).status == "revoked"


def _drafts(app_engine, tenant_slug, title) -> int:
    with tenant_session(tenant_id_for(tenant_slug), app_engine) as s:
        return len(s.scalars(select(PolicyDocument).where(PolicyDocument.title == title)).all())


def test_the_same_upload_again_is_the_same_draft(api, app_engine, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    key, title = str(uuid4()), f"Repeat check {uuid4().hex[:8]}"
    pdf = _pdf("Refunds are available for verified missing items.")
    missing = api.get(f"/policies/uploads/{key}", headers=hq)
    assert missing.status_code == 404
    send = {"title": title, "idempotency_key": key, "pdf": pdf}
    first = _upload(api, hq, uploaded_docs, cfg.slug, **send)
    again = _upload(api, hq, uploaded_docs, cfg.slug, **send)
    assert (first.status_code, again.status_code) == (201, 200), again.text
    assert again.json()["doc_key"] == first.json()["doc_key"]
    assert _drafts(app_engine, cfg.slug, title) == 1
    found = api.get(f"/policies/uploads/{key}", headers=hq)
    assert found.json()["doc_key"] == first.json()["doc_key"]
    changed = _upload(api, hq, uploaded_docs, cfg.slug, **{**send, "version": "2"})
    assert changed.status_code == 409
    other_file = _upload(api, hq, uploaded_docs, cfg.slug, **{**send, "pdf": _pdf("Other text.")})
    assert other_file.status_code == 409
    assert _drafts(app_engine, cfg.slug, title) == 1


def test_uploads_at_the_same_moment_make_one_draft(api, app_engine, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = _headers(api, cfg, "hq_owner")
    title = f"Race check {uuid4().hex[:8]}"
    send = {"title": title, "idempotency_key": str(uuid4()), "pdf": _pdf("Refund rules.")}
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(lambda _: _upload(api, hq, uploaded_docs, cfg.slug, **send), range(3)))
    assert sorted(r.status_code for r in got) == [200, 200, 201]
    assert _drafts(app_engine, cfg.slug, title) == 1


def test_an_upload_key_means_nothing_to_anyone_else(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    key = str(uuid4())
    hq = _headers(api, cfg, "hq_owner")
    assert _upload(api, hq, uploaded_docs, cfg.slug, idempotency_key=key).status_code == 201
    customer = _headers(api, cfg, "customer")
    assert api.get(f"/policies/uploads/{key}", headers=customer).status_code == 403
    for other in (c for c in seeded.values() if c.slug != cfg.slug):
        theirs = _headers(api, other, "hq_owner")
        assert api.get(f"/policies/uploads/{key}", headers=theirs).status_code == 404
