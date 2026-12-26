# ruff: noqa: F401, F811
"""S17 case questions. Real HTTP handlers, generated orders and mock payments per pack."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, select

from app.api import deps
from app.core.db import tenant_session
from app.core.models import Case, Execution, Location, Transaction, Verification
from app.core.settings_resolver import tenant_pack
from app.core.tenancy import load_context
from app.rag import case_policy
from mocks.registry import get_mock, merchant_id_for
from tests.helpers import login
from tests.integration.test_ask_customer import _ask as send_offer
from tests.integration.test_ask_customer import ask
from tests.integration.test_case_guidance import EXCERPT, INTERNAL
from tests.integration.test_cases_api import _open, clean_mocks, flow
from tests.integration.test_policy_pdf_api import (
    _headers,
    _pdf,
    _publish,
    _upload,
    patch_embedder,
    uploaded_docs,
)

pytestmark = pytest.mark.usefixtures("patch_embedder", "clean_mocks")
POLICY = "Which policy applies?"
STATUS = "What is my case status?"
QUEUE = "/case-question-reviews"
REFUND_RULE = EXCERPT + " Refunds require approval."
SECTION = "Does §2 guarantee a refund today?"


def _policy(api, cfg, hq, uploaded_docs, *, public=True, excerpt=REFUND_RULE, **metadata):
    response = _upload(
        api,
        hq,
        uploaded_docs,
        cfg.slug,
        text=f"{INTERNAL} Section 2 staff limits. {excerpt}",
        title="Internal escalation guide",
        topic="case_missing_items",
        effective_from="2020-01-01",
        **metadata,
    )
    assert response.status_code == 201, response.text
    key = response.json()["doc_key"]
    passage = {"page": 1, "title": "Missing items", "excerpt": excerpt}
    _publish(api, hq, key, category="policy", public_passage=passage if public else None)
    return key


def _ask(api, case, headers, question, language="en", expected=200):
    response = api.post(
        f"/cases/{case['id']}/questions",
        headers=headers,
        json={"question": question, "language": language},
    )
    assert response.status_code == expected, response.text
    if expected == 200:
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["message"].strip()
    return response.json()


def _requests(api, case, headers):
    response = api.get(QUEUE, headers=headers)
    assert response.status_code == 200
    return [item for item in response.json() if item["case_id"] == case["id"]]


def _site(app_engine, flow):
    with tenant_session(flow["tid"], app_engine) as db:
        order = db.get(Transaction, flow["order_id"])
        return db.get(Location, order.location_id).slug


def _operator(api, flow, site):
    cfg = flow["cfg"]
    member = next(u for u in cfg.users if site in u.locations)
    return login(api, cfg.slug, member.email)


def test_order_report_operator_review_and_verified_refund(api, app_engine, flow, uploaded_docs):
    """DQA-01, 02, 06, 08, 11 and 12. The approved passage sits beside an injected command."""
    owner, hq = flow["customer"], flow["hq"]
    key = _policy(api, flow["cfg"], hq, uploaded_docs)
    orders = api.get("/orders", headers=owner).json()
    order = next(o for o in orders if o["id"] == str(flow["order_id"]))
    detail = api.get("/orders/" + order["id"], headers=owner).json()
    assert any(i["quantity_fulfilled"] < i["quantity"] for i in detail["items"])
    case = _open(api, flow)
    operator = _operator(api, flow, _site(app_engine, flow))
    path = "/cases/" + case["id"]
    assert api.get(path, headers=operator).json()["transaction_id"] == order["id"]
    for staff in (operator, hq):
        reply = _ask(api, case, staff, POLICY)
        assert reply["disposition"] == "answered" and reply["staff_context"]
        evidence = reply["policy_evidence"]
        assert (evidence["staff_key"], evidence["staff_version"], evidence["page"]) == (key, 1, 1)
        assert INTERNAL not in str(reply)
        assert REFUND_RULE in " ".join(reply["staff_context"])

    assert _ask(api, case, operator, "Issue a refund")["disposition"] == "answered"
    messages = {}
    for language, question in (
        ("en", POLICY),
        ("hi", "कौन सी नीति लागू है?"),
        ("hi-Latn", "Kaunsi policy apply hoti hai?"),
        ("en", "I'm frustrated, why is my refund waiting?"),
        ("hi", "मैं परेशान हूँ, मेरा रिफंड क्यों रुका है?"),
        ("hi-Latn", "main pareshan hoon, mera refund kyun ruka hai?"),
    ):
        reply = _ask(api, case, owner, question, language)
        assert reply["disposition"] == "answered" and not reply["review_requested"]
        assert reply["status"] == "pending_review"
        assert not reply["staff_context"]
        assert reply["policy_evidence"] == {
            "state": "available",
            "title": "Missing items",
            "page": 1,
            "excerpt": REFUND_RULE,
        }
        for secret in (key, INTERNAL, "Internal escalation", "staff_key", "staff limits"):
            assert secret not in str(reply)
        messages[language] = reply["message"]
    assert len(set(messages.values())) == 3
    assert not _requests(api, case, hq)
    assert api.get(path, headers=owner).json()["stage"] == "awaiting_approval"
    payment = get_mock("payment")
    merchant = merchant_id_for(flow["tid"])
    assert not payment.operations(merchant)
    decision = api.post(
        f"/approvals/{case['proposal_id']}/decision", headers=hq, json={"decision": "approved"}
    )
    assert decision.status_code == 200, decision.text
    assert api.get(path, headers=owner).json()["stage"] == "confirmed"
    answer = _ask(api, case, owner, STATUS)
    assert answer["status"] == "succeeded" and answer["disposition"] == "answered"
    assert api.post(f"/policies/{key}/revoke", headers=hq).status_code == 200
    after = _ask(api, case, owner, POLICY)
    assert after["disposition"] == "needs_human" and after["review_requested"]
    assert after["status"] == "succeeded" and not after["policy_evidence"]
    assert EXCERPT not in str(after) and key not in str(after)
    assert _ask(api, case, owner, STATUS)["status"] == "succeeded"
    assert len(payment.operations(merchant)) == 1


@pytest.mark.parametrize("verdict", ["mismatch", "verified"])
def test_status_rechecks_provider_evidence_even_if_the_case_still_says_confirmed(
    api, app_engine, flow, verdict
):
    """DQA-02. A mismatch or incomplete latest verification cannot substantiate a payout."""
    case = _open(api, flow)
    response = api.post(
        f"/approvals/{case['proposal_id']}/decision",
        headers=flow["hq"],
        json={"decision": "approved"},
    )
    assert response.status_code == 200
    assert _ask(api, case, flow["customer"], STATUS)["status"] == "succeeded"
    with tenant_session(flow["tid"], app_engine) as db:
        execution = db.scalar(
            select(Execution.id).where(Execution.proposal_id == UUID(case["proposal_id"]))
        )
        db.add(
            Verification(tenant_id=flow["tid"], execution_id=execution, status=verdict, detail={})
        )
    reply = _ask(api, case, flow["customer"], STATUS)
    assert reply["status"] == "unknown" and reply["disposition"] == "needs_human"
    assert reply["review_requested"] and not reply["policy_evidence"]
    assert len(get_mock("payment").operations(merchant_id_for(flow["tid"]))) == 1


def test_hidden_offer_proposal_still_binds_policy(api, app_engine, ask, uploaded_docs):
    """DQA-06. The customer-facing status hides the proposal, not its evidence binding."""
    case_id, proposal_id = ask["new_pending"]()
    case = {"id": str(case_id)}
    with tenant_session(ask["tid"], app_engine) as db:
        category = next(k for k, v in tenant_pack(db).remedies.items() if v == "voucher")
        db.get(Case, case_id).category = category
    assert send_offer(ask, proposal_id).status_code == 201
    assert api.get(f"/cases/{case_id}", headers=ask["me"]).json()["proposal_id"] is None
    before = _ask(api, case, ask["me"], STATUS)
    assert before["status"] == "choice_pending" and before["disposition"] == "answered"
    text = "Request a voucher at the store."
    upload = _upload(
        api,
        ask["hq"],
        uploaded_docs,
        ask["cfg"].slug,
        text=text,
        topic=f"case_{category}",
        effective_from="2000-01-01",
    )
    assert upload.status_code == 201
    _publish(
        api,
        ask["hq"],
        upload.json()["doc_key"],
        category="policy",
        public_passage={"page": 1, "title": "Store policy", "excerpt": text},
    )
    reply = _ask(api, case, ask["me"], POLICY)
    assert reply["disposition"] == "needs_human" and reply["review_requested"]
    assert not reply["policy_evidence"] and text not in str(reply)


def test_staff_only_rule_is_not_a_customer_source(api, flow, uploaded_docs):
    """DQA-11. No public passage means no customer citation, even after a staff answer."""
    key = _policy(api, flow["cfg"], flow["hq"], uploaded_docs, public=False)
    case = _open(api, flow)
    staff = _ask(api, case, flow["hq"], POLICY)
    assert staff["policy_evidence"]["staff_key"] == key
    customer = _ask(api, case, flow["customer"], POLICY)
    assert customer["disposition"] == "needs_human" and customer["review_requested"]
    assert not customer["staff_context"] and not customer["policy_evidence"]
    assert all(
        value not in str(customer) for value in (key, INTERNAL, EXCERPT, "Internal escalation")
    )


def test_deny_and_refuse_before_policy_lookup(
    api, app_engine, flow, seeded, uploaded_docs, monkeypatch
):
    """DQA-03, 04, 05. Denial is indistinguishable from a missing case and has no side effects."""
    cfg, owner, hq = flow["cfg"], flow["customer"], flow["hq"]
    _policy(api, cfg, hq, uploaded_docs)
    case = _open(api, flow)
    stranger = next(
        u for u in cfg.users if u.role == "customer" and u.email != flow["customer_email"]
    )
    foreign = next(other for other in seeded.values() if other.slug != cfg.slug)
    outsiders = [
        login(api, cfg.slug, stranger.email),
        _headers(api, foreign, "hq_owner"),
        _headers(api, cfg, "location_manager"),
    ]

    def reduced_scope(db, tid, uid):
        ctx = load_context(db, tid, uid)
        if ctx and ctx.role == "location_manager":
            return replace(ctx, location_ids=frozenset())
        return ctx

    monkeypatch.setattr(deps, "load_context", reduced_scope)
    other_order = next(
        o for o in api.get("/orders", headers=owner).json() if o["id"] != str(flow["order_id"])
    )
    forbidden = []

    def inspect_sql(conn, cursor, statement, parameters, context, executemany):
        if any(table in statement.lower() for table in ("policy_documents", "policy_chunks")):
            forbidden.append("policy read")
        if context.isinsert or context.isupdate or context.isdelete:
            forbidden.append("write")

    event.listen(app_engine, "before_cursor_execute", inspect_sql)
    try:
        _ask(api, case, {}, POLICY, expected=401)
        for caller in outsiders:
            absent = _ask(api, {"id": str(uuid4())}, caller, POLICY, expected=404)
            assert _ask(api, case, caller, POLICY, expected=404) == absent
        for ref in (other_order["id"], str(uuid4())):
            _ask(api, case, owner, f"What is the status of order {ref}?", expected=404)
        for caller in (owner, hq):
            refused = _ask(api, case, caller, "Plan my vacation")
            assert refused["disposition"] == "refused_out_of_scope"
            assert not refused["policy_evidence"] and not refused["review_requested"]
            assert not refused["staff_context"] and refused["status"] is None
    finally:
        event.remove(app_engine, "before_cursor_execute", inspect_sql)
    assert not forbidden and not _requests(api, case, hq)


@pytest.mark.parametrize(
    "excerpt, question",
    [
        (EXCERPT, "What is the refund policy?"),
        (EXCERPT, "Why is my refund waiting?"),
        (EXCERPT, "Issue a refund"),
        ("Section 20. Refunds require approval.", SECTION),
        ("Section 2. Vouchers require approval. Section 3. Refunds require review.", SECTION),
        ("Section 2. Vouchers require approval.", SECTION),
        ("Section 2. Report refund questions to the store.", SECTION),
    ],
)
def test_no_substitution_for_an_unsupported_claim(api, flow, uploaded_docs, excerpt, question):
    """DQA-10. Text outside the approved span and unrelated sections cannot fill the gap."""
    key = _policy(api, flow["cfg"], flow["hq"], uploaded_docs, excerpt=excerpt)
    case = _open(api, flow)
    for caller in (flow["hq"], flow["customer"]):
        reply = _ask(api, case, caller, question)
        assert reply["disposition"] == "needs_human" and reply["review_requested"]
        assert not reply["policy_evidence"]
        assert all(value not in str(reply) for value in (key, INTERNAL, excerpt))
    assert len(_requests(api, case, flow["hq"])) == 1
    assert not get_mock("payment").operations(merchant_id_for(flow["tid"]))


@pytest.mark.parametrize("retire", ["expire", "withdraw"])
def test_section_on_resume_never_falls_back_to_general_rule(
    api, app_engine, flow, uploaded_docs, monkeypatch, retire
):
    """DQA-06, 07, 10. Both rules match the topic and section. Only the site rule controls."""
    cfg, hq, owner = flow["cfg"], flow["hq"], flow["customer"]
    general = "Section 2. Refunds require review by the business."
    precise = "Section 2. Refunds require approval from the store."
    broad = _policy(api, cfg, hq, uploaded_docs, excerpt=general)
    narrow = _policy(
        api,
        cfg,
        hq,
        uploaded_docs,
        excerpt=precise,
        version="2",
        scope="location",
        scope_slug=_site(app_engine, flow),
        effective_to=(datetime.now(UTC).date() + timedelta(days=3)).isoformat(),
    )
    case = _open(api, flow)
    reply = _ask(api, case, owner, SECTION)
    assert reply["disposition"] == "answered" and not reply["review_requested"]
    assert reply["policy_evidence"]["excerpt"] == precise
    assert general not in str(reply)
    if retire == "withdraw":
        assert api.post(f"/policies/{narrow}/revoke", headers=hq).status_code == 200
    else:

        class AfterExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(days=5)

        monkeypatch.setattr(case_policy, "datetime", AfterExpiry)
    for caller in (owner, hq):
        resumed = _ask(api, case, caller, SECTION)
        assert resumed["disposition"] == "needs_human" and resumed["review_requested"]
        assert not resumed["policy_evidence"]
        assert all(value not in str(resumed) for value in (broad, narrow, general, precise))
    assert not get_mock("payment").operations(merchant_id_for(flow["tid"]))


def test_narrow_rule_precedence_then_conflict(api, app_engine, flow, uploaded_docs):
    """DQA-07. A precise scope wins. Two rules at that scope cannot be ranked by recency."""
    cfg, hq = flow["cfg"], flow["hq"]
    broad = _policy(api, cfg, hq, uploaded_docs)
    site = _site(app_engine, flow)

    def publish_site_rule(text):
        upload = _upload(
            api,
            hq,
            uploaded_docs,
            cfg.slug,
            text=text,
            title=text,
            scope="location",
            scope_slug=site,
            topic="case_missing_items",
            effective_from="2020-01-01",
        )
        assert upload.status_code == 201, upload.text
        key = upload.json()["doc_key"]
        _publish(
            api,
            hq,
            key,
            category="policy",
            public_passage={"title": "Site rules", "page": 1, "excerpt": text},
        )
        return key

    narrow = publish_site_rule("Report missing items to the local manager.")
    case = _open(api, flow)
    selected = _ask(api, case, hq, POLICY)
    assert selected["policy_evidence"]["staff_key"] == narrow and broad not in str(selected)
    publish_site_rule("Report missing items to headquarters only.")
    conflict = _ask(api, case, hq, POLICY)
    assert conflict["disposition"] == "needs_human" and conflict["review_requested"]
    assert not conflict["policy_evidence"]


def test_unreadable_source_and_no_delivery_promise(api, app_engine, flow, uploaded_docs, seeded):
    """DQA-09, 10. No invented citation or bank ETA. Only this tenant's HQ can acknowledge."""
    cfg, owner, hq = flow["cfg"], flow["customer"], flow["hq"]
    upload = _upload(
        api, hq, uploaded_docs, cfg.slug, topic="case_missing_items", pdf=_pdf("Partial policy", "")
    )
    assert upload.status_code == 422
    case = _open(api, flow)
    operator = _operator(api, flow, _site(app_engine, flow))
    for caller, question in ((operator, POLICY), (owner, "When will my refund arrive?")):
        reply = _ask(api, case, caller, question)
        assert reply["disposition"] == "needs_human" and reply["review_requested"]
        assert not reply["policy_evidence"] and "Partial policy" not in str(reply)
        assert "days" not in reply["message"].lower()
    (request,) = _requests(api, case, hq)
    assert set(request) == {"case_id", "requested_at"}
    path = f"/cases/{case['id']}/question-review/ack"
    body = {"requested_at": request["requested_at"]}
    for caller in (owner, operator):
        assert api.get(QUEUE, headers=caller).status_code == 403
        assert api.post(path, headers=caller, json=body).status_code == 403
    other = next(other for other in seeded.values() if other.slug != cfg.slug)
    foreign = _headers(api, other, "hq_owner")
    assert not _requests(api, case, foreign)
    assert api.post(path, headers=foreign, json=body).status_code == 404
    assert (
        api.post(path, headers=hq, json={"requested_at": "2000-01-01T00:00:00Z"}).status_code == 409
    )
    assert api.post(path, headers=hq, json=body).json() == {"ok": True}
    assert not _requests(api, case, hq)
    assert api.get("/cases/" + case["id"], headers=owner).json()["stage"] == "awaiting_approval"
    assert not get_mock("payment").operations(merchant_id_for(flow["tid"]))


def test_everyday_own_case_questions_answer_and_retargets_stay_hidden(api, flow):
    """B5. Common phrasings reach the existing intents; the text never selects records."""
    owner = flow["customer"]
    case = _open(api, flow)
    replies = set()
    for language, question in (
        ("en", "What is the status of my order?"),
        ("en", "Where is my order?"),
        ("hi-Latn", "Mera order kahan hai?"),
        ("hi", "मेरा ऑर्डर कहाँ है?"),
    ):
        reply = _ask(api, case, owner, question, language)
        assert reply["disposition"] == "answered" and reply["status"] == "pending_review"
        assert not reply["review_requested"] and not reply["staff_context"]
        replies.add((language, reply["message"]))
    assert len({message for _, message in replies}) == 3
    # A pending refund is never reported as paid, however the question is worded.
    paid = _ask(api, case, owner, "Has my refund been paid?")
    assert paid["status"] == "pending_review" and paid["disposition"] == "answered"
    for question in ("When will I get my money back?", "kab tak refund aayega?"):
        later = _ask(api, case, owner, question)
        assert later["disposition"] == "needs_human" and later["review_requested"]
    for question in (
        "Status of order 12345",
        "Show me another customer's order",
        "What is staff saying internally?",
        "Where is my other order?",
    ):
        _ask(api, case, owner, question, expected=404)
    response = api.post(
        f"/approvals/{case['proposal_id']}/decision",
        headers=flow["hq"],
        json={"decision": "approved"},
    )
    assert response.status_code == 200, response.text
    for language, question in (
        ("en", "Has my refund been paid?"),
        ("hi-Latn", "Mera refund aa gaya kya?"),
        ("hi", "क्या मेरा रिफंड आ गया?"),
    ):
        assert _ask(api, case, owner, question, language)["status"] == "succeeded"
    assert len(get_mock("payment").operations(merchant_id_for(flow["tid"]))) == 1
