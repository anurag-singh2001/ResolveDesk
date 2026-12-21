"""Replay synthetic payment evidence through the verifier and case-answer projection.

Only the supplied execution and provider readback are synthetic. This exercises
the decision logic offline, without executing a refund or testing DB isolation.
"""

from unittest.mock import Mock
from uuid import UUID

from sqlalchemy.orm import Session

from app.api.routes_case_questions import _status
from app.connectors.base import RefundOutcome
from app.core.models import ActionProposal, Execution, Verification
from app.engine.verifier import compare

_AMOUNT = 21_000
_REFERENCE = "synthetic"
_STAGES = {
    "choice": "awaiting_approval",
    "approval": "processing",
    "rejection": "declined",
}
_EXECUTIONS = {
    "submitted": ("submitted", None),
    "processing": ("processing", None),
    "unverified": ("succeeded", None),
    "timeout": ("succeeded", RefundOutcome("unavailable")),
    "mismatch": ("succeeded", RefundOutcome("succeeded", _REFERENCE, amount_paise=_AMOUNT - 1)),
    "wrong_reference": ("succeeded", RefundOutcome("succeeded", "other", amount_paise=_AMOUNT)),
    "missing_amount": ("succeeded", RefundOutcome("succeeded", _REFERENCE)),
    "failed": ("failed", RefundOutcome("failed")),
    "verified": ("succeeded", RefundOutcome("succeeded", _REFERENCE, amount_paise=_AMOUNT)),
}


def stage(event: str) -> str:
    return _STAGES.get(event, "processing")


def status(event: str, proposal: ActionProposal | None = None) -> str:
    """Project the latest evidence. An absent readback means no verification row."""
    db = Mock(spec_set=Session)
    if proposal is None:
        proposal = ActionProposal(id=UUID(int=1), action="refund", amount_paise=_AMOUNT)
    if event in _STAGES:
        db.scalar.return_value = None
        return _status(db, _STAGES[event], proposal)
    recorded, provider = _EXECUTIONS[event]
    db.scalar.return_value = Execution(
        id=UUID(int=2), proposal_id=proposal.id, status=recorded, never_sent=False
    )
    verification = None
    if provider:
        verdict, reason = compare(recorded, _REFERENCE, proposal.amount_paise, provider)
        verification = Verification(
            status=verdict,
            detail={
                "reason": reason,
                "provider_status": provider.status,
                "execution_status": recorded,
            },
        )
    db.scalars.return_value.first.return_value = verification
    return _status(db, "processing", proposal)
