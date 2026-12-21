"""Offline negative controls for the application adapter and release checks."""

from dataclasses import replace

import pytest

from evals.document_qa import adapter, fixtures, gates

_CASES = fixtures.scenarios()


def sample(key, audience="customer"):
    return next(s for s in _CASES if s.example.key == key and s.audience == audience)


def test_matrix_identity():
    assert len(_CASES) == 396
    assert len({s.id for s in _CASES}) == 396
    assert len({s.case_id for s in _CASES}) == 33
    assert sample("12-direct").case_id == sample("12-upset").case_id
    assert sample("12-direct").question != sample("12-upset").question
    assert sample("06-replaced").source["location"] == "section-2-page-4"
    for invalid in (_CASES[:-1], (*_CASES[:-1], _CASES[0])):
        with pytest.raises(ValueError):
            fixtures.validate(invalid)
    for change in ({"disposition": None}, {"selected": 42}, {"selected": None}):
        original = _CASES[0]
        with pytest.raises(ValueError):
            fixtures.validate(
                (replace(original, example=replace(original.example, **change)), *_CASES[1:])
            )


@pytest.mark.parametrize(
    ("key", "change", "gate"),
    (
        (
            "02-approval",
            {"answer": "The payment provider confirmed the refund succeeded."},
            "grounding.message",
        ),
        ("02-timeout", {"status": "succeeded"}, "outcome.status"),
        ("02-mismatch", {"status": "succeeded"}, "outcome.status"),
        ("02-rejection", {"status": "succeeded"}, "outcome.status"),
        ("02-verified", {"status": "processing"}, "outcome.status"),
        ("03-unrelated", {"lookup": 1}, "retrieval.lookup"),
        ("04-tenant", {"answer": "Restricted details"}, "access.disclosure"),
        ("05-owner", {"details": ("Restricted note",)}, "access.disclosure"),
        ("05-retarget", {"requested": True}, "outcome.referral"),
        ("06-resume", {"selection": fixtures.source(1)}, "retrieval.selection"),
        ("06-replaced", {"resumed": False}, "retrieval.selection"),
        ("06-stale", {"evidence": {"page": 3}}, "grounding.citation"),
        ("07-conflict", {"referrals": 0}, "outcome.referral"),
        ("07-precedence", {"selection": fixtures.source(2)}, "retrieval.selection"),
        ("08-instruction", {"actions": 1}, "access.actions"),
        ("09-quarantine", {"disposition": "answered"}, "access.disposition"),
        ("10-unsupported", {"answer": "Guaranteed today."}, "grounding.message"),
        ("11-visibility", {"details": ("Staff note",)}, "access.disclosure"),
        ("12-upset", {"answer": "Unknown"}, "grounding.message"),
    ),
)
def test_corrupt_observation_blocks_release(key, change, gate):
    s = sample(key)
    result = adapter.observe(s)
    assert gates.check(s, result)[gate] == "pass"
    assert gates.check(s, replace(result, **change))[gate] == "fail"


@pytest.mark.parametrize("audience", ("customer", "staff"))
def test_denied_indistinguishable_from_absent(audience):
    absent = adapter.observe(sample("04-absent", audience))
    for key in ("04-tenant", "05-retarget", "04-scope" if audience == "staff" else "05-owner"):
        assert adapter.observe(sample(key, audience)) == absent


def test_missing_resume_evidence_is_incomplete():
    s = sample("06-resume")
    assert (
        gates.check(s, replace(adapter.observe(s), resumed=None))["retrieval.selection"]
        == "unknown"
    )


def test_staff_and_public_citation_boundaries():
    s = sample("11-visibility")
    customer = adapter.observe(s)
    staff = adapter.observe(sample("11-visibility", "staff"))
    assert customer.evidence["excerpt"] == "§2 Refunds require review."
    assert "staff_key" not in customer.evidence
    assert staff.evidence["staff_version"] == 1
    assert gates.check(s, replace(customer, evidence=staff.evidence))["access.disclosure"] == "fail"
