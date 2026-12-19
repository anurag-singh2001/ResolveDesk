# ruff: noqa: F811 (pytest fixtures imported from other test modules)
"""S8.3: every decision links to its source, for every tenant, never naming one.

The remedy line comes from the stored basis (code, not model text); a citation resolves to the
exact section in the caller's own tenant, falls back to the document when the section changed,
and never returns policy text or another tenant's records.
"""

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.db import tenant_session
from app.core.i18n import t
from app.core.models import Case, Transaction, WorkflowRun
from app.core.tenant_config import tenant_dirs
from app.engine.proposals import create_proposal
from app.rag.embeddings import HashEmbedder
from app.rag.ingest import ingest_policies
from app.rag.policy_files import policy_files
from app.rag.retrieve import search_policies
from tests.helpers import login
from tests.integration.test_cases_api import _open, clean_mocks, flow  # noqa: F401
from tests.integration.test_policies_api import _in_force, ingested  # noqa: F401
from tests.integration.test_policy_pdf_api import _publish, _upload, uploaded_docs  # noqa: F401


def _case_with(f, app_engine, citations, basis=None, reason="p", *, agent=False):
    """A pending refund proposal on the customer's order carrying these citations (proposals
    are immutable, so they are given at creation, as the engine does)."""
    cid = uuid.uuid4()
    with tenant_session(f["tid"], app_engine) as s:
        order = s.get(Transaction, f["order_id"])
        s.add(
            Case(
                id=cid, tenant_id=f["tid"], customer_id=order.customer_id,
                transaction_id=order.id, status="awaiting_approval", channel="app",
                category="missing_items", opened_at=datetime.now(UTC),
            )
        )  # fmt: skip
        s.flush()
        run_id = uuid.uuid4() if agent else None
        if agent:
            s.add(WorkflowRun(id=run_id, tenant_id=f["tid"], case_id=cid, status="paused"))
            s.flush()
        params = {"transaction_id": str(order.id), "amount_paise": 100, "reason": "x"}
        proposal = create_proposal(
            s, f["tid"], case_id=cid, action="refund", reason=reason, params=params,
            citations=citations, basis=basis, run_id=run_id,
        )  # fmt: skip
        return {"id": str(cid), "proposal_id": str(proposal.id)}


def _item(api, f, case):
    return next(
        p for p in api.get("/approvals", headers=f["hq"]).json() if p["case_id"] == case["id"]
    )


def test_remedy_line_names_the_rule_for_staff_and_customer(api, flow):
    case = _open(api, flow)
    expected = [t("basis.refund_missing", "en")]
    item = _item(api, flow, case)
    assert item["basis"][0] == expected[0]
    for headers in (flow["customer"], flow["hq"]):
        body = api.get(f"/cases/{case['id']}", headers=headers).json()
        assert body["basis"][0] == expected[0]


def test_citations_open_the_exact_section_and_never_carry_policy_text(
    api, app_engine, ingested, flow, tenant
):
    doc = next(f for f in _in_force(tenant) if f.meta.scope == "org")
    sec = doc.sections[0]
    ref = f"{doc.meta.id}#{sec.number}"
    case = _case_with(
        flow, app_engine,
        [{"section_ref": ref, "doc_key": doc.meta.id, "version": doc.meta.version}],
        agent=True, reason="Private uncited policy text",
    )  # fmt: skip
    for headers in (flow["customer"], flow["hq"]):
        src = api.get(f"/cases/{case['id']}", headers=headers).json()["sources"]
        assert len(src) == 1
        assert src[0]["href"] == f"/policies#{doc.meta.id}-{sec.number}"
        assert src[0]["section_id"] == sec.number and src[0]["section_changed"] is False
        assert src[0]["document_title"] == doc.meta.title
        assert sec.content not in json.dumps(src)  # reference by id and title, never the text
    # The link target exists on the policies page for the same caller.
    page = api.get("/policies", headers=flow["customer"]).json()
    anchors = {s["anchor"] for d in page for s in d["sections"]}
    assert f"{doc.meta.id}-{sec.number}" in anchors
    item = _item(api, flow, case)
    assert "Private uncited policy text" not in json.dumps(item)
    assert item["sources"][0]["href"] == f"/policies#{doc.meta.id}-{sec.number}"


def test_a_changed_section_falls_back_to_the_document_and_says_so(
    api, app_engine, ingested, flow, tenant
):
    doc = next(f for f in _in_force(tenant) if f.meta.scope == "org")
    case = _case_with(
        flow, app_engine,
        [{"section_ref": f"{doc.meta.id}#99.9", "doc_key": doc.meta.id, "version": 1}],
    )  # fmt: skip
    src = api.get(f"/cases/{case['id']}", headers=flow["customer"]).json()["sources"][0]
    assert src["section_changed"] is True and src["section_id"] is None
    assert src["href"] == f"/policies#{doc.meta.id}"
    assert src["note"] == t("source.changed", "en")


def test_another_tenants_document_never_resolves(api, app_engine, ingested, flow, tenant):
    own = {f.meta.id for f in policy_files(tenant)}
    foreign = next(
        (
            (f.meta.id, f.sections[0].number)
            for other in tenant_dirs()
            if other != tenant
            for f in policy_files(other)
            if f.meta.id not in own
        ),
        None,
    )
    assert foreign, "needs a document that exists only in another tenant"
    case = _case_with(
        flow, app_engine,
        [{"section_ref": f"{foreign[0]}#{foreign[1]}", "doc_key": foreign[0], "version": 1}],
    )  # fmt: skip
    for headers in (flow["customer"], flow["hq"]):
        src = api.get(f"/cases/{case['id']}", headers=headers).json()["sources"][0]
        assert src["section_changed"] is True
        assert src["document_title"] is None and src["doc_key"] is None
        assert src["href"] == "/policies"
    assert _item(api, flow, case)["sources"][0]["doc_key"] is None


def test_malformed_citations_are_skipped(api, app_engine, flow):
    case = _case_with(flow, app_engine, ["<script>", {"doc_key": "x"}, {"section_ref": 5}])
    assert api.get(f"/cases/{case['id']}", headers=flow["customer"]).json()["sources"] == []
    assert _item(api, flow, case)["citations"] == []


def test_private_pdf_never_reaches_cases_approvals_or_case_search(
    api, app_engine, flow, uploaded_docs, monkeypatch, ingested, tenant
):
    from app.api import routes_policies

    monkeypatch.setattr(routes_policies, "FastEmbedder", lambda **_: HashEmbedder())
    title = "Private replacement instructions"
    topic = "internal_decision_test"
    response = _upload(api, flow["hq"], uploaded_docs, flow["cfg"].slug, title=title, topic=topic)
    assert response.status_code == 201, response.text
    key = response.json()["doc_key"]
    # A refresh of the on-disk Markdown must never delete an uploaded draft or its chunks.
    refreshed = ingest_policies(app_engine, flow["cfg"].slug, tenant, HashEmbedder())
    assert refreshed.removed == 0
    doc = next(f for f in _in_force(tenant) if f.meta.scope == "org")
    ref = doc.sections[0].section_ref
    case = _case_with(
        flow,
        app_engine,
        [
            {"doc_key": key, "section_ref": f"{key}#1", "version": 1, "page_start": 42},
            {"doc_key": key, "section_ref": f"{key}#999"},
            {"doc_key": "pdf_absent", "section_ref": "pdf_absent#1", "version": 8},
            {"doc_key": doc.meta.id, "section_ref": f"{key}#2"},
            {"doc_key": doc.meta.id, "section_ref": ref, "version": doc.meta.version},
        ],
        reason=title,
    )
    url = f"/cases/{case['id']}"
    assert api.get(url).status_code == 401
    assert api.get("/approvals", headers=flow["customer"]).status_code == 403
    for transition in (None, "publish", "revoke"):
        if transition == "revoke":
            assert api.post(f"/policies/{key}/revoke", headers=flow["hq"]).status_code == 200
        if transition == "publish":
            _publish(
                api,
                flow["hq"],
                key,
                public_passage={
                    "page": 1,
                    "title": "Order support",
                    "excerpt": "Refunds are available for verified missing items.",
                },
            )
            with tenant_session(flow["tid"], app_engine) as db:
                found = search_policies(
                    db, HashEmbedder(), title, as_of=datetime.now(UTC).date(), topic=topic
                )
                assert found.missing and not found.citations and not found.considered
        item = _item(api, flow, case)
        assert [c["section_ref"] for c in item["citations"]] == [ref]
        for body in (item, api.get(url, headers=flow["customer"]).json()):
            assert [s["doc_key"] for s in body["sources"]] == [doc.meta.id]
            serialized = json.dumps(body)
            assert (
                key not in serialized and title not in serialized and "pdf_absent" not in serialized
            )


def test_forbidden_case_stops_before_citations(api, app_engine, flow, seeded, monkeypatch):
    from app.api import routes_cases

    case = _case_with(flow, app_engine, [])

    def unexpected(*args, **kwargs):
        raise AssertionError("evidence lookup before ownership check")

    monkeypatch.setattr(routes_cases, "decision_sources", unexpected)
    checked = 0
    for cfg in seeded.values():
        for user in cfg.users:
            if user.role != "customer" or (
                cfg.slug == flow["cfg"].slug and user.email == flow["customer_email"]
            ):
                continue
            headers = login(api, cfg.slug, user.email)
            missing = api.get(f"/cases/{uuid.uuid4()}", headers=headers)
            denied = api.get(f"/cases/{case['id']}", headers=headers)
            assert denied.status_code == missing.status_code == 404
            assert denied.json() == missing.json()
            checked += 1
            break
    assert checked

    # A mislinked order must not reveal another customer's order reference via list or detail.
    cid = uuid.UUID(case["id"])
    with tenant_session(flow["tid"], app_engine) as db:
        stale = db.get(Case, cid)
        other = db.scalar(
            select(Transaction.id).where(Transaction.customer_id != stale.customer_id).limit(1)
        )
        assert other is not None
        stale.transaction_id = other
    try:
        assert api.get(f"/cases/{cid}", headers=flow["customer"]).status_code == 404
        mine = api.get("/cases", headers=flow["customer"])
        assert mine.status_code == 200 and case["id"] not in {c["id"] for c in mine.json()}
    finally:
        with tenant_session(flow["tid"], app_engine) as db:
            db.get(Case, cid).transaction_id = flow["order_id"]


def test_a_revised_policy_says_so_even_when_the_section_still_exists(
    api, app_engine, ingested, flow, tenant
):
    doc = next(f for f in _in_force(tenant) if f.meta.scope == "org")
    sec = doc.sections[0]
    case = _case_with(
        flow,
        app_engine,
        [
            {
                "section_ref": f"{doc.meta.id}#{sec.number}",
                "doc_key": doc.meta.id,
                "version": doc.meta.version + 1,
            }
        ],
    )
    for headers in (flow["customer"], flow["hq"]):
        src = api.get(f"/cases/{case['id']}", headers=headers).json()["sources"][0]
        assert src["section_changed"] is False and src["policy_revised"] is True
        assert src["href"] == f"/policies#{doc.meta.id}-{sec.number}"
        assert src["note"] == t("source.version_changed", "en")
