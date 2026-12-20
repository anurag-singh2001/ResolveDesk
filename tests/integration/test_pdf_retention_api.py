"""HQ-only tenant settings, explicit supersession and expiring PDF links."""

from datetime import UTC, datetime, timedelta

import pytest

from app.api.deps import get_clock
from app.rag import pdf_retention as lifecycle
from tests.integration import test_policy_pdf_api as pdf

uploaded_docs = pdf.uploaded_docs
patch_embedder = pdf.patch_embedder
pytestmark = pytest.mark.usefixtures("patch_embedder")
URL = "/policies/retention"


def _row(report, key):
    return next(d for d in report["documents"] if d["doc_key"] == key)


def _draft(api, hq, cfg, uploaded_docs, **fields):
    result = pdf._upload(api, hq, uploaded_docs, cfg.slug, **fields)
    assert result.status_code == 201
    return result.json()["doc_key"]


def test_hq_only_frozen_deadline_and_cross_business_hold(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = pdf._headers(api, cfg, "hq_owner")
    other = next(c for c in seeded.values() if c.slug != cfg.slug)
    foreign = pdf._headers(api, other, "hq_owner")
    key = _draft(api, hq, cfg, uploaded_docs)
    hold = f"/policies/{key}/hold"
    stale = _row(api.get(URL, headers=hq).json(), key)["updated_at"]
    legal = {"hold": "legal", "expected_updated_at": stale}
    for role in ("customer", "location_manager"):
        headers = pdf._headers(api, cfg, role)
        assert api.get(URL, headers=headers).status_code == 403
        assert api.put(URL, headers=headers, json={"days": 3}).status_code == 403
        assert api.put(hold, headers=headers, json=legal).status_code == 403
    assert api.put(hold, headers=foreign, json=legal).status_code == 404
    before = api.get(URL, headers=hq)
    assert "no-store" in before.headers["cache-control"]
    assert not before.json()["enabled"] and "Staff only" not in before.text
    for days in (0, 31, 1.5, True, "7"):
        assert api.put(URL, headers=hq, json={"days": days}).status_code == 422
    assert api.put(URL, headers=hq, json={"days": 3, "activate": True}).status_code == 422
    assert api.put(hold, headers=hq, json={}).status_code == 422
    original = before.json()["days"]
    unrelated = api.get(URL, headers=foreign).json()["days"]
    days = 30 if unrelated != 30 else 1
    try:
        assert api.put(URL, headers=hq, json={"days": days}).json()["days"] == days
        assert api.get(URL, headers=foreign).json()["days"] == unrelated
        assert api.post(f"/policies/{key}/revoke", headers=hq).status_code == 200
        assert api.put(URL, headers=hq, json={"days": 2}).status_code == 200
        for reason in ("legal", "investigation", None):
            current = _row(api.get(URL, headers=hq).json(), key)["updated_at"]
            assert (
                api.put(
                    hold, headers=hq, json={"hold": None, "expected_updated_at": stale}
                ).status_code
                == 409
            )
            result = api.put(
                hold, headers=hq, json={"hold": reason, "expected_updated_at": current}
            )
            stale = current
            row = _row(result.json(), key)
            assert row["hold"] == reason and row["reason"] == "revoked"
            cutoff = datetime.fromisoformat(row["cutoff"])
            assert datetime.fromisoformat(row["due_at"]) == cutoff + timedelta(days=days)
            assert api.get(f"/policies/{key}/1", headers=hq).status_code == 404
    finally:
        assert api.put(URL, headers=hq, json={"days": original}).status_code == 200


def test_atomic_replacement_and_old_reference(api, seeded, tenant, uploaded_docs):
    cfg = seeded[tenant.name]
    hq = pdf._headers(api, cfg, "hq_owner")
    old = _draft(api, hq, cfg, uploaded_docs)
    pdf._publish(api, hq, old)
    new = _draft(api, hq, cfg, uploaded_docs, version="2")
    review = pdf._review(api, hq, new)
    assert review["scope_key"] == "org"
    url = f"/policies/{new}/publish?replaces={old}"
    assert (
        api.post(url, headers=hq, json=pdf._approval(review, category="policy")).status_code == 409
    )
    assert api.get(f"/policies/{old}/1", headers=hq).status_code == 200
    assert api.post(url, headers=hq, json=pdf._approval(review)).status_code == 200
    assert api.get(f"/policies/{old}/1", headers=hq).status_code == 404
    assert api.get(f"/policies/{new}/1", headers=hq).status_code == 200
    assert _row(api.get(URL, headers=hq).json(), old)["reason"] == "superseded"


def test_real_clock_blocks_stale_review_and_expired_reference(
    api, seeded, tenant, uploaded_docs, monkeypatch
):
    cfg = seeded[tenant.name]
    hq = pdf._headers(api, cfg, "hq_owner")
    now = datetime.now(UTC)
    key = _draft(
        api, hq, cfg, uploaded_docs, effective_to=(now.date() + timedelta(days=3)).isoformat()
    )
    pdf._publish(api, hq, key)
    draft = _draft(api, hq, cfg, uploaded_docs)
    review = pdf._review(api, hq, draft)
    api.app.dependency_overrides[get_clock] = lambda: now + timedelta(days=100)
    assert any(d["id"] == key for d in api.get("/policies", headers=hq).json())
    api.app.dependency_overrides[get_clock] = lambda: now
    monkeypatch.setattr(lifecycle, "_now", lambda: now + timedelta(days=31))
    assert not any(d["id"] == key for d in api.get("/policies", headers=hq).json())
    assert api.get(f"/policies/{key}/1", headers=hq).status_code == 404
    assert api.get(f"/policies/{draft}/review", headers=hq).status_code == 409
    url = f"/policies/{draft}/publish"
    assert api.post(url, headers=hq, json=pdf._approval(review)).status_code == 409
    assert _row(api.get(URL, headers=hq).json(), draft)["reason"] == "draft_expired"


def test_withdrawal_during_embedding_hides_all_reference_fields(
    api, app_engine, seeded, tenant, uploaded_docs
):
    from app.core.db import tenant_session
    from app.core.tenancy import tenant_id_for
    from app.rag.embeddings import HashEmbedder
    from app.rag.retrieve import search_policies

    cfg = seeded[tenant.name]
    hq = pdf._headers(api, cfg, "hq_owner")
    topic = "withdraw_during_query"
    key = _draft(api, hq, cfg, uploaded_docs, topic=topic)
    pdf._publish(api, hq, key)

    class Withdraw(HashEmbedder):
        def embed_query(self, query):
            assert api.post(f"/policies/{key}/revoke", headers=hq).status_code == 200
            return super().embed_query(query)

    with tenant_session(tenant_id_for(cfg.slug), app_engine) as db:
        result = search_policies(
            db,
            Withdraw(),
            "missing",
            as_of=datetime.now(UTC).date(),
            topic=topic,
            include_pdfs=True,
        )
        assert (
            result.missing
            and not result.citations
            and not result.conflicts
            and not result.considered
        )
    assert (
        pdf._upload(api, hq, uploaded_docs, cfg.slug, effective_to="9999-12-31").status_code == 422
    )
