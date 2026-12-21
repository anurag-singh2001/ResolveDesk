"""Payment truth for the synthetic case question replay."""

import pytest

from evals.document_qa.payment import status


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        ("choice", "pending_review"),
        ("approval", "action_pending"),
        ("rejection", "declined"),
        ("submitted", "submitted"),
        ("processing", "processing"),
        ("timeout", "unknown"),
        ("unverified", "unknown"),
        ("mismatch", "unknown"),
        ("wrong_reference", "unknown"),
        ("missing_amount", "unknown"),
        ("failed", "failed"),
        ("verified", "succeeded"),
    ],
)
def test_latest_payment_evidence(event, expected):
    assert status(event) == expected


def test_unknown_event_is_a_fixture_error():
    with pytest.raises(KeyError):
        status("unsupported")
