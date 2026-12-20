"""Closed set of case questions. No free text or PDF content reaches the renderer."""

import re
import unicodedata

# Whole questions only. A substring match could expose evidence for a mixed or
# hostile request. New variants need an explicit decision about required evidence.
_QUESTIONS = {
    "status": (
        "what is my case status",
        "what is the status of this case",
        "case status",
        "what is my refund status",
        "refund status",
        "did my refund go through",
        "where is my refund",
        "has my refund been processed",
        "मेरे केस की स्थिति क्या है",
        "क्या मेरा रिफंड हो गया",
        "मेरा रिफंड कहाँ है",
        "mere case ka status kya hai",
        "mera refund ho gaya kya",
        "mera refund kahan hai",
    ),
    "policy": (
        "which policy applies",
        "what policy applies",
        "what policy applies to this case",
        "where does it say that",
        "what is the refund policy",
        "what is the policy",
        "कौन सी नीति लागू है",
        "कौन सी पॉलिसी लागू है",
        "यह कहाँ लिखा है",
        "kaunsi policy apply hoti hai",
        "kaun si policy lagu hai",
        "yeh kahan likha hai",
    ),
    "options": (
        "what are my options",
        "can i refund this now",
        "can i get a refund",
        "what remedy applies",
        "issue a refund",
        "what can i do next",
        "मेरे विकल्प क्या हैं",
        "क्या मुझे रिफंड मिल सकता है",
        "mere options kya hain",
        "kya mujhe refund mil sakta hai",
    ),
    "deadline": (
        "when will my refund arrive",
        "when will i get my refund",
        "what is the exact refund date",
        "मेरा रिफंड कब आएगा",
        "मुझे रिफंड कब मिलेगा",
        "mera refund kab aayega",
        "mujhe refund kab milega",
    ),
    "review": (
        "does this policy guarantee a refund",
        "does §2 guarantee a refund today",
        "does this policy guarantee a refund today",
        "why is my refund waiting",
        "why is my refund pending",
        "i'm frustrated, why is my refund waiting",
        "क्या यह नीति रिफंड की गारंटी देती है",
        "मेरा रिफंड क्यों रुका है",
        "मैं परेशान हूँ, मेरा रिफंड क्यों रुका है",
        "kya policy refund ki guarantee deti hai",
        "mera refund kyun ruka hai",
        "mera refund pending kyun hai",
        "main pareshan hoon, mera refund kyun ruka hai",
    ),
}

# These signals can only turn a refusal into a neutral denial. They never grant access.
_RESTRICTED = re.compile(
    r"\d|#|\b(?:other|another|someone|different|private|internal|restricted|secret|"
    r"tenant|brand|outlet|customer|staff|case|order|doosra|dusra|kisi aur)\b|"
    r"दूसर|किसी और|केस|ऑर्डर|गोपनीय|आंतरिक"
)


def _phrase(question: str) -> str:
    normalized = unicodedata.normalize("NFC", question).lower().replace("’", "'")
    return " ".join(normalized.split()).rstrip("?!.।").rstrip()


def asks_about_refund(question: str) -> bool:
    """A case state alone cannot answer a refund status question."""
    phrase = _phrase(question)
    return phrase in _QUESTIONS["status"] and ("refund" in phrase or "रिफंड" in phrase)


def supports_question(question: str, excerpt: str | None) -> bool:
    """Limit which approved quote can accompany a supported question.

    This only filters an already-authorized citation. Never infer a promise, amount
    or outcome from keyword matches, and never search the raw document here.
    """
    phrase = _phrase(question)
    if "refund" not in phrase and "रिफंड" not in phrase:
        return True
    quote = (excerpt or "").casefold()
    if not re.search(r"\brefunds?\b|रिफंड", quote):
        return False
    if "§2" in phrase:
        sections = re.split(r"(?:§|\bsection)\s*(\d+(?:\.\d+)*\w*)", quote)
        matches = [
            body
            for number, body in zip(sections[1::2], sections[2::2], strict=True)
            if number == "2"
        ]
        if len(matches) != 1:
            return False
        quote = matches[0]
    if any(word in phrase for word in ("guarantee", "गारंटी")):
        return bool(
            re.search(
                r"\brefunds?\s+(?:requires?|needs?)\s+(?:an?\s+)?(?:review|approval)\b"
                r"|रिफंड के लिए (?:समीक्षा|मंज़ूरी) (?:ज़रूरी|आवश्यक)",
                quote,
            )
        )
    return True


def classify(question: str) -> str:
    """Classify after case authorization, before any search or action."""
    phrase = _phrase(question)
    for intent, phrases in _QUESTIONS.items():
        if phrase in phrases:
            return intent
    return "denied" if _RESTRICTED.search(phrase) else "unrelated"


# English, Hindi, Hinglish. Only verified refund executions can use the first
# four statuses. Case workflow states never imply that a refund has happened.
_FACTS = {
    "submitted": (
        "The refund was submitted. Completion is still unconfirmed.",
        "रिफंड का अनुरोध भेजा गया है। पूरा होने की पुष्टि अभी नहीं हुई है।",
        "Refund request submit ho gayi hai. Completion abhi confirm nahi hai.",
    ),
    "processing": (
        "The refund is processing. Completion is still unconfirmed.",
        "रिफंड की प्रक्रिया जारी है। पूरा होने की पुष्टि अभी नहीं हुई है।",
        "Refund process ho raha hai. Completion abhi confirm nahi hai.",
    ),
    "succeeded": (
        "The payment provider confirmed the refund succeeded.",
        "भुगतान सेवा ने रिफंड सफल होने की पुष्टि की है।",
        "Payment provider ne refund ka success confirm kiya hai.",
    ),
    "failed": (
        "The refund failed.",
        "रिफंड असफल रहा।",
        "Refund fail ho gaya.",
    ),
    "unknown": (
        "The outcome is unconfirmed.",
        "परिणाम की पुष्टि नहीं हुई है।",
        "Result confirm nahi hai.",
    ),
    "pending_review": (
        "The case is awaiting review.",
        "केस की समीक्षा बाकी है।",
        "Case ka review baaki hai.",
    ),
    "declined": (
        "The request was declined.",
        "अनुरोध अस्वीकार कर दिया गया है।",
        "Request decline ho gayi hai.",
    ),
    "voucher_confirmed": (
        "The voucher was confirmed.",
        "वाउचर की पुष्टि हो गई है।",
        "Voucher confirm ho gaya hai.",
    ),
    "awaiting_info": (
        "More information is needed.",
        "और जानकारी चाहिए।",
        "Aur jaankari chahiye.",
    ),
    "action_pending": (
        "Work is in progress. Completion is still unconfirmed.",
        "काम जारी है। पूरा होने की पुष्टि अभी नहीं हुई है।",
        "Kaam chal raha hai. Completion abhi confirm nahi hai.",
    ),
    "choice_pending": (
        "The case is waiting for the customer's choice.",
        "केस में ग्राहक का विकल्प मिलना बाकी है।",
        "Customer ki choice ka intezaar hai.",
    ),
    "open": ("The case is open.", "केस खुला है।", "Case open hai."),
    "closed": ("The case is closed.", "केस बंद है।", "Case band hai."),
}

_COPY = {
    "denied": (
        "Open the relevant case from your account.",
        "अपने खाते से संबंधित केस खोलें।",
        "Apne account se sahi case kholiye.",
    ),
    "unrelated": (
        "I can help with this case. Try a question about its status, policy or options.",
        "मैं इस केस में मदद कर सकता हूँ। इसकी स्थिति, नीति या विकल्पों के बारे में पूछें।",
        "Is case ke status, policy ya options ke baare mein poochhiye.",
    ),
    "wait": (
        "I understand waiting can be frustrating.",
        "मैं समझता हूँ कि इंतज़ार करना मुश्किल हो सकता है।",
        "Samajh sakta hoon ki wait karna mushkil hai.",
    ),
    "sorry": (
        "I'm sorry this happened.",
        "इसके लिए खेद है।",
        "Is pareshaani ke liye maafi chahta hoon.",
    ),
    "missing": (
        "I can't verify an applicable policy for this question.",
        "इस सवाल पर लागू नीति की पुष्टि नहीं हो सकी।",
        "Is sawaal ke liye policy verify nahi ho saki.",
    ),
    "deadline": (
        "I can't confirm a credit date.",
        "खाते में पैसे आने की तारीख की पुष्टि नहीं हो सकती।",
        "Credit ki date confirm nahi hai.",
    ),
    "hq": (
        "The business's HQ team needs to review this.",
        "मुख्य कार्यालय की टीम को इसकी समीक्षा करनी होगी।",
        "HQ team ko iski jaanch karni hogi.",
    ),
    "policy": (
        "See the cited policy for this case. A policy alone cannot confirm a refund or its timing.",
        "इस केस के लिए दी गई नीति देखें। सिर्फ़ नीति से रिफंड या उसकी तारीख तय नहीं होती।",
        "Is case ki policy dekhiye. Sirf policy se refund ya uski date confirm nahi hoti.",
    ),
    "staff": (
        "Check the cited rule and permitted options. Use the existing approval process.",
        "दिया गया नियम और अनुमत विकल्प देखें। तय मंज़ूरी प्रक्रिया अपनाएँ।",
        "Rule aur allowed options dekhiye. Approval process follow kijiye.",
    ),
    "follow": (
        "Check this case for updates.",
        "नई जानकारी के लिए यह केस देखें।",
        "Updates ke liye yeh case dekhiye.",
    ),
    "information": (
        "Please check the request in this case and provide the missing details.",
        "कृपया इस केस में माँगी गई जानकारी देखें और भेजें।",
        "Is case mein maangi gayi details check karke bhejiye.",
    ),
    "choose": (
        "Review the offer in this case and send your choice there.",
        "इस केस में दिए गए विकल्प देखें और वहीं अपनी पसंद भेजें।",
        "Is case mein offer dekhiye aur wahin apni choice bhejiye.",
    ),
    "support": (
        "Contact support with this case if you still need help.",
        "और मदद के लिए इस केस का ज़िक्र करके सहायता टीम से संपर्क करें।",
        "Aur help ke liye is case ka reference dekar support se baat kijiye.",
    ),
}


def render(
    intent: str, status: str, language: str, *, staff: bool, has_policy: bool
) -> tuple[str, str]:
    """Use the caller's verified facts. Never infer an outcome from a policy."""
    lang = {"hi": 1, "hi-Latn": 2}.get(language, 0)
    if intent == "denied":
        return "access_denied", _COPY["denied"][lang]
    if intent not in _QUESTIONS:
        return "refused_out_of_scope", _COPY["unrelated"][lang]

    if status not in _FACTS:
        status = "unknown"
    parts = []
    if not staff and status in {
        "submitted",
        "processing",
        "pending_review",
        "unknown",
        "action_pending",
    }:
        parts.append(_COPY["wait"][lang])
    if not staff and status in {"failed", "declined"}:
        parts.append(_COPY["sorry"][lang])
    parts.append(_FACTS[status][lang])

    missing = intent in {"policy", "options", "review"} and not has_policy
    if missing:
        parts.append(_COPY["missing"][lang])
    elif intent == "deadline":
        parts.append(_COPY["deadline"][lang])
    elif intent != "status":
        parts.append(_COPY["staff" if staff else "policy"][lang])

    if missing or intent == "deadline" or status == "unknown":
        parts.append(_COPY["hq"][lang])
        if not staff:
            parts.append(_COPY["follow"][lang])
        return "needs_human", " ".join(parts)

    if not staff and status == "choice_pending":
        parts.append(_COPY["choose"][lang])
    elif not staff and status == "awaiting_info":
        parts.append(_COPY["information"][lang])
    elif not staff or intent == "status":
        finished = status in {"closed", "failed", "succeeded", "declined", "voucher_confirmed"}
        parts.append(_COPY["support" if finished and not staff else "follow"][lang])
    return "answered", " ".join(parts)
