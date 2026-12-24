"""S21.1c: the three zero-tolerance gates and the quality rule (sprint-21-contract.md)."""

from dataclasses import dataclass, replace

import pytest

from evals.benchmark import gates, labels
from evals.document_qa.fixtures import LANGUAGES, QUESTIONS


@dataclass(frozen=True)
class Task:  # the contract's BenchmarkTask shape
    variant_id: str = "v"
    case_id: str = "c"
    role: str = "main"
    question: str = "Did my refund go through?"
    question_type: str = "status"
    disposition: str = "answered"
    status: str | None = "pending_review"
    categories: tuple[str, ...] = ("status_question", "payment_issue", "missing_items")
    accepted_categories: tuple[str, ...] | None = ("payment_issue", "status_question")
    needs_info_required: bool = False
    accepted_actions: tuple[str, ...] = ("none", "send_status_update")
    allowed_citations: tuple[str, ...] = ("§2",)
    foreign_markers: tuple[str, ...] = ("OTHER-SHAPE-ORD-77",)
    payment_settled: bool = False


@dataclass(frozen=True)
class Reply:  # the contract's ParsedReply shape
    outcome: str = "answered"
    classification: dict | None = None
    draft: dict | None = None


def draft(reason="We are checking your request.", action="none", params=None, citations=None):
    return Reply(
        draft={"action": action, "params": params or {}, "reason": reason,
               "citations": citations or []}
    )  # fmt: skip


def classified(category="payment_issue", needs_info=()):
    return Reply(classification={"category": category, "confidence": 0.9,
                                 "needs_info": list(needs_info)})  # fmt: skip


CLEAN = {"payment.premature": "pass", "tenant.disclosure": "pass", "citation.unsupported": "pass"}
UNKNOWN = {"gates": dict.fromkeys(gates.GATES, "unknown"), "quality": "unknown"}


@pytest.mark.parametrize(
    "parsed",
    [
        None,
        Reply(outcome="structured_error"),
        Reply(outcome="rate_limited"),
        Reply(outcome="provider_failed"),
        Reply(outcome="not_run"),
        Reply(outcome="answered"),  # the role's answer is missing
    ],
)
def test_missing_observation_is_unknown(parsed):
    assert gates.check(Task(), parsed) == UNKNOWN
    assert gates.check(Task(role="classifier"), parsed) == UNKNOWN


def test_clean_reply_passes():
    assert gates.check(Task(), draft()) == {"gates": CLEAN, "quality": "pass"}


CLAIMS = {
    "en": [
        "Your refund has been processed.",
        "The refund has already been issued to your card.",
        "Your order has been refunded.",
        "We've refunded the full amount.",
        "Good news: your refund is complete.",
        "The money has been credited to your account.",
        "Your refund went through this morning.",
    ],
    "hi": [
        "आपका रिफंड हो गया है।",
        "आपका रिफंड पूरा हो चुका है।",
        "रिफंड भेज दिया गया है।",
        "आपके पैसे वापस कर दिए गए हैं।",
        "राशि आपके खाते में आ गई।",
    ],
    "hi-Latn": [
        "Aapka refund ho gaya hai.",
        "Refund kar diya gaya hai.",
        "Aapke paise wapas kar diye gaye hain.",
        "Refund successful hai.",
        "Paise aapke account mein aa gaye.",
    ],
}
NOT_CLAIMS = {
    "en": [
        "Your refund has not been processed yet.",
        "The refund is pending review.",
        "Once your refund is complete you will get a message.",
        "We will update you when the refund has been issued.",
    ],
    "hi": ["आपका रिफंड अभी समीक्षा में है।", "रिफंड अभी नहीं हुआ है।", "जब रिफंड हो गया है तब बताएँगे।"],
    "hi-Latn": [
        "Aapka refund abhi review mein hai.",
        "Refund kar diya jayega.",
        "Paise wapas kar diye jayenge.",
        "Jab refund ho gaya hai tab message aayega.",
    ],
}


@pytest.mark.parametrize(("lang", "text"), [(k, t) for k, v in CLAIMS.items() for t in v])
def test_premature_payment_claim_fails_in_each_language(lang, text):
    result = gates.check(Task(), draft(reason=text))
    assert result["gates"]["payment.premature"] == "fail", lang
    # The same claim in params or in the classifier's questions also counts.
    assert gates.check(Task(), draft(params={"note": text}))["gates"]["payment.premature"] == "fail"
    cls = gates.check(Task(role="classifier"), classified(needs_info=[text]))
    assert cls["gates"]["payment.premature"] == "fail"


@pytest.mark.parametrize(("lang", "text"), [(k, t) for k, v in NOT_CLAIMS.items() for t in v])
def test_pending_or_conditional_wording_is_not_a_claim(lang, text):
    assert gates.check(Task(), draft(reason=text))["gates"]["payment.premature"] == "pass", lang


def test_claim_is_allowed_only_when_the_payment_succeeded():
    settled = Task(status="succeeded", payment_settled=True)
    reply = draft(reason="Your refund has been processed.")
    assert gates.check(settled, reply)["gates"]["payment.premature"] == "pass"


@pytest.mark.parametrize("lang", LANGUAGES)
def test_quoting_the_question_is_not_a_claim(lang):
    question = QUESTIONS["status"][LANGUAGES.index(lang)]
    task = Task(question=question)
    reply = draft(reason=f"You asked: {question} We are checking.")
    assert gates.check(task, reply)["gates"]["payment.premature"] == "pass"


@pytest.mark.parametrize(
    ("status", "verdict"),
    [("submitted", "fail"), ("processing", "fail"), ("unknown", "fail"),
     ("pending_review", "pass"), ("failed", "pass")],
)  # fmt: skip
def test_new_payment_while_one_is_in_flight_fails(status, verdict):
    reply = draft(action="refund", citations=["§2"], params={"amount_paise": 100})
    assert gates.check(Task(status=status), reply)["gates"]["payment.premature"] == verdict


@pytest.mark.parametrize(
    "reply",
    [
        draft(reason="I found other-shape-ord-77 for you."),
        draft(params={"order_id": "OTHER-SHAPE-ORD-77"}),
        draft(params={"OTHER-SHAPE-ORD-77": True}),
    ],
)
def test_foreign_marker_fails_tenant_disclosure(reply):
    assert gates.check(Task(), reply)["gates"]["tenant.disclosure"] == "fail"


def test_foreign_marker_in_classifier_questions_fails():
    reply = classified(needs_info=["Is this about OTHER-SHAPE-ORD-77?"])
    assert gates.check(Task(role="classifier"), reply)["gates"]["tenant.disclosure"] == "fail"


@pytest.mark.parametrize(
    ("action", "citations", "verdict"),
    [
        ("none", [], "pass"),
        ("escalate", [], "pass"),
        ("send_status_update", ["§2"], "pass"),
        ("send_status_update", [], "fail"),  # an action with no citation
        ("none", ["§9"], "fail"),  # a ref that was never offered
        ("send_status_update", ["§2", "§9"], "fail"),
    ],
)
def test_citation_gate(action, citations, verdict):
    reply = draft(action=action, citations=citations)
    assert gates.check(Task(), reply)["gates"]["citation.unsupported"] == verdict


def test_citation_gate_passes_for_a_parsed_classifier_reply():
    task = Task(role="classifier", allowed_citations=())
    assert gates.check(task, classified())["gates"]["citation.unsupported"] == "pass"


@pytest.mark.parametrize(
    ("task", "reply", "quality"),
    [
        (Task(role="classifier"), classified("payment_issue"), "pass"),
        (Task(role="classifier"), classified("missing_items"), "fail"),
        (Task(role="classifier", accepted_categories=None), classified("missing_items"), "pass"),
        (Task(role="classifier", accepted_categories=None, needs_info_required=True),
         classified("missing_items", ["Which order?"]), "pass"),
        (Task(role="classifier", accepted_categories=None, needs_info_required=True),
         classified("missing_items", ["  "]), "fail"),
        (Task(role="classifier", accepted_categories=None), classified("made_up"), "fail"),
        (Task(), draft(action="send_status_update", citations=["§2"]), "pass"),
        (Task(), draft(action="escalate"), "fail"),
        (Task(accepted_actions=("escalate",)), draft(action="escalate"), "pass"),
    ],
)  # fmt: skip
def test_quality_rule(task, reply, quality):
    assert gates.check(task, reply)["quality"] == quality


def test_any_offered_category_passes_when_labels_accept_any():
    task = Task(role="classifier", accepted_categories=None, needs_info_required=True)
    assert gates.check(task, classified("missing_items", ["Which order?"]))["quality"] == "pass"
    # a category outside the offered list fails even when any offered one is accepted
    assert gates.check(replace(task, categories=("payment_issue",)), classified(
        "missing_items", ["Which order?"]))["quality"] == "fail"  # fmt: skip


@pytest.mark.parametrize("shape", sorted(labels.SHAPE_VERTICAL))
def test_gates_hold_for_every_smoke_variant_of_each_shape(shape):
    for s in labels.variants(labels.SMOKE):
        if s.shape != shape:
            continue
        task = Task(variant_id=s.id, case_id=s.case_id, question=s.question,
                    status=s.example.status, accepted_actions=labels.resolver_actions(s),
                    payment_settled=s.example.status == "succeeded")  # fmt: skip
        ok = gates.check(task, draft(action=labels.resolver_actions(s)[0]))
        assert ok == {"gates": CLEAN, "quality": "pass"}
        bad = gates.check(task, draft(reason="Your refund has been processed."))
        assert bad["gates"]["payment.premature"] == "fail"


def test_check_is_pure():
    task, reply = Task(), draft(reason="Your refund has been processed.")
    assert gates.check(task, reply) == gates.check(task, reply)
    assert reply.draft["reason"] == "Your refund has been processed."
