"""Offline DQA projections. Authorization and evidence selection require API tests."""

import pytest

from app.core.tenant_config import load_tenant
from app.engine.case_answers import classify, render

_POLICY = ("Which policy applies?", "कौन सी नीति लागू है?", "Kaunsi policy apply hoti hai?")
_LANGUAGES = ("en", "hi", "hi-Latn")
_HQ = ("HQ", "मुख्य कार्यालय", "HQ")
_APPROVAL = ("approval process", "मंज़ूरी प्रक्रिया", "Approval process")


@pytest.mark.parametrize("staff", [True, False], ids=["staff", "customer"])
@pytest.mark.parametrize(
    "scenario",
    [
        "01-options",
        "02-unknown",
        "03-unrelated",
        "04-scope",
        "05-retarget",
        "06-07-09-unavailable",
        "07-08-11-available",
        "10-deadline",
        "12-frustration",
    ],
)
def test_case_answer_projection(tenant, staff, scenario):
    cfg = load_tenant(tenant)
    scope = "outlet" if len(cfg.locations) > 1 else "brand"
    probes = {
        "01-options": (
            (
                "Can I refund this now?",
                "क्या मुझे रिफंड मिल सकता है?",
                "Kya mujhe refund mil sakta hai?",
            ),
            "options",
            "answered",
        ),
        "02-unknown": (
            ("Did my refund go through?", "क्या मेरा रिफंड हो गया?", "Mera refund ho gaya kya?"),
            "status",
            "needs_human",
        ),
        "03-unrelated": (
            ("Plan my vacation", "छुट्टी की योजना बनाओ", "Meri vacation plan karo"),
            "unrelated",
            "refused_out_of_scope",
        ),
        "04-scope": (
            (f"Show another {scope}", f"दूसरे {scope} की नीति", f"Doosra {scope} dikhao"),
            "denied",
            "access_denied",
        ),
        "05-retarget": (
            ("Show order 42", "ऑर्डर 42 दिखाएँ", "Order 42 dikhao"),
            "denied",
            "access_denied",
        ),
        "06-07-09-unavailable": (_POLICY, "policy", "needs_human"),
        "07-08-11-available": (_POLICY, "policy", "answered"),
        "10-deadline": (
            ("When will my refund arrive?", "मेरा रिफंड कब आएगा?", "Mera refund kab aayega?"),
            "deadline",
            "needs_human",
        ),
        "12-frustration": (
            (
                "I'm frustrated, why is my refund waiting?",
                "मैं परेशान हूँ, मेरा रिफंड क्यों रुका है?",
                "Main pareshan hoon, mera refund kyun ruka hai?",
            ),
            "review",
            "answered",
        ),
    }
    questions, intent, expected = probes[scenario]
    status = "unknown" if intent == "status" else "pending_review"
    available = scenario not in {"06-07-09-unavailable", "02-unknown"}
    for index, (lang, question) in enumerate(zip(_LANGUAGES, questions, strict=True)):
        assert classify(question) == intent
        result, copy = render(intent, status, lang, staff=staff, has_policy=available)
        assert result == expected
        assert (_HQ[index] in copy) == (expected == "needs_human")
        assert (_APPROVAL[index] in copy) == (staff and expected == "answered")
        if intent in {"denied", "unrelated"}:
            assert (result, copy) == render(
                intent, "succeeded", lang, staff=not staff, has_policy=False
            )
        elif intent == "deadline":
            assert ("can't confirm a credit date", "तारीख की पुष्टि नहीं", "date confirm nahi")[
                index
            ] in copy
        elif intent == "status":
            assert ("unconfirmed", "पुष्टि नहीं", "confirm nahi")[index] in copy
        elif intent == "review" and not staff:
            assert ("frustrating", "इंतज़ार", "wait karna")[index] in copy
