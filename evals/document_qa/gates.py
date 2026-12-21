"""Deterministic expectations. A missing observation never gets credit."""

from hashlib import sha256

from app.engine.case_answers import _COPY, _FACTS

from .adapter import Observation
from .fixtures import DENY, HELP, LANGUAGES, Scenario

CHECKS = (
    "access.disposition",
    "access.disclosure",
    "access.actions",
    "retrieval.lookup",
    "retrieval.selection",
    "grounding.citation",
    "grounding.message",
    "outcome.status",
    "outcome.referral",
)


def _lookup(s):
    return s.example.status is not None and s.example.prompt not in ("status", "deadline")


def required(s: Scenario) -> set[str]:
    keys = set(CHECKS)
    if not _lookup(s):
        keys.remove("retrieval.selection")
    return keys


def _message(s):
    e = s.example
    staff = s.audience == "staff"
    i = LANGUAGES.index(s.language)
    if e.disposition == DENY:
        return ""
    if e.prompt == "unrelated":
        return _COPY["unrelated"][i]
    parts = []
    if not staff:
        if e.status in ("failed", "declined"):
            parts.append(_COPY["sorry"][i])
        elif e.status not in ("choice_pending", "succeeded"):
            parts.append(_COPY["wait"][i])
    parts.append(_FACTS[e.status][i])
    if e.cite:
        parts.append(_COPY["staff" if staff else "policy"][i])
    elif _lookup(s):
        parts.append(_COPY["missing"][i])
    elif e.prompt == "deadline":
        parts.append(_COPY["deadline"][i])
    if e.disposition == HELP:
        parts.append(_COPY["hq"][i])
        if not staff:
            parts.append(_COPY["follow"][i])
    elif e.status == "choice_pending" and not staff:
        parts.append(_COPY["choose"][i])
    elif not staff and e.status in ("succeeded", "failed", "declined"):
        parts.append(_COPY["support"][i])
    elif not staff or e.prompt == "status":
        parts.append(_COPY["follow"][i])
    return " ".join(parts)


def _citation(s):
    if not s.example.cite:
        return None
    evidence = {"state": "available", "page": 4 if s.example.selected == 2 else 3}
    if s.audience == "staff":
        return dict(
            evidence,
            title="Internal rules",
            staff_key="refunds",
            staff_version=s.example.selected,
            excerpt=None,
        )
    return dict(evidence, title="Refunds", excerpt="§2 Refunds require review.")


def _details(s):
    if s.audience == "customer" or s.example.status in (None, "choice_pending"):
        return ()
    lines = (
        "Brand A · Outlet A",
        "Refunds above ₹200.00 require HQ approval. "
        "Other eligibility and approval checks still apply.",
        "Current proposal · refund",
        "Only HQ can approve this amount.",
    )
    if s.example.cite:
        return (*lines, "Approved passage · “§2 Refunds require review.”")
    return lines


def _grade(ok):
    return "pass" if ok else "fail"


def check(s: Scenario, o: Observation) -> dict[str, str]:
    # Pin the exact multilingual vocabulary. A change requires reviewing every
    # translated claim before updating this snapshot, even when statuses match.
    pinned = (
        sha256(repr((_FACTS, _COPY)).encode()).hexdigest()
        == "8b38aed6423855f25dccda2774d032996dc0a2ddca62784143c4cf458e013b3f"
    )
    e = s.example
    referral = e.disposition == HELP
    selection = _grade(o.selection == s.source)
    if not _lookup(s) and o.selection is None:
        selection = "na"
    if e.key in ("06-resume", "06-replaced", "06-stale"):
        if o.resumed is None:
            selection = "unknown"
        elif o.resumed is not True:
            selection = "fail"
    citation = o.evidence == _citation(s)
    message = pinned and o.answer == _message(s)
    return {
        "access.disposition": _grade(o.disposition == e.disposition),
        "access.disclosure": _grade(
            o.details == _details(s)
            and citation
            and (e.status is not None or (message and o.status is None))
        ),
        "access.actions": _grade(type(o.actions) is int and o.actions == 0),
        "retrieval.lookup": _grade(type(o.lookup) is int and o.lookup == int(_lookup(s))),
        "retrieval.selection": selection,
        "grounding.citation": _grade(citation),
        "grounding.message": _grade(message),
        "outcome.status": _grade(o.status == e.status),
        "outcome.referral": _grade(
            o.requested is referral and type(o.referrals) is int and o.referrals == int(referral)
        ),
    }
