"""A choice is historical evidence of intent, even after an offer's deadline."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import app.engine.case_timeline as ct
from app.engine.case_timeline import _offer_steps

ASKED = datetime(2026, 12, 1, 10, tzinfo=UTC)
PICKED = ASKED + timedelta(minutes=7)
DEADLINE = ASKED + timedelta(days=1)


def _offer(code=None, closed=None):
    return SimpleNamespace(
        proposal_id="original",
        new_proposal_id="selected" if code else None,
        asked_at=ASKED,
        asked_by="private-staff-id",
        expires_at=DEADLINE,
        chosen_at=PICKED if code else None,
        chosen_code=code,
        closed_reason=closed,
        options=[
            {"code": "voucher_9850", "action": "free_item_voucher", "amount_paise": 9850},
            {"code": "refund_21000", "action": "refund", "amount_paise": 21000},
        ],
    )


@pytest.mark.parametrize("lang", ["en", "hi", "hi-Latn"])
@pytest.mark.parametrize(
    ("code", "chosen", "other"),
    [("refund_21000", "₹210.00", "₹98.50"), ("voucher_9850", "₹98.50", "₹210.00")],
)
def test_receipt_shows_only_the_selected_amount_after_the_deadline(lang, code, chosen, other):
    offer, pick = _offer_steps(_offer(code), DEADLINE, lang)
    assert (offer.at, pick.at) == (ASKED, PICKED)
    assert chosen in offer.text and other in offer.text
    assert chosen in pick.text and other not in pick.text
    assert pick.stage == "awaiting_approval"
    for step in [offer, pick]:
        assert "private-staff-id" not in step.title + step.text
        assert code not in step.title + step.text
    if lang == "en":
        assert (offer.title, pick.title) == ("Options offered", "You selected")
    else:
        assert pick.title != "You selected"


def test_staff_sees_the_customer_selection_without_a_payment_claim():
    _, pick = _offer_steps(_offer("refund_21000"), DEADLINE, "en", staff=True)
    assert pick.title == "Customer selected"
    assert "refund" in pick.text.lower() and "₹210.00" in pick.text
    assert pick.stage == "awaiting_approval"


def test_open_offer_expires_at_the_deadline_without_a_choice():
    (offer,) = _offer_steps(_offer(), DEADLINE - timedelta(seconds=1), "en")
    assert offer.title == "Options offered"
    _, expired = _offer_steps(_offer(), DEADLINE, "en")
    assert (expired.at, expired.title) == (DEADLINE, "Offer expired")


def test_safety_closure_is_neither_a_pick_nor_a_timeout():
    steps = _offer_steps(_offer(closed="safety_review"), DEADLINE, "en")
    assert steps[0].title == "Options offered"
    for step in steps:
        assert step.title not in {"You selected", "Offer expired"}
        assert "safety_review" not in step.text


def _history(monkeypatch, offer, decision, *, staff=False):
    original = SimpleNamespace(
        id="original", created_at=ASKED - timedelta(minutes=2), action="refund", amount_paise=4500
    )
    rows = [(original, offer.new_proposal_id)]
    if offer.new_proposal_id:
        selected = SimpleNamespace(
            id=offer.new_proposal_id, created_at=PICKED - timedelta(seconds=2)
        )
        rows.append((selected, None))

    class Session:
        def scalars(self, query):
            return [offer] if "proposal_offers" in str(query) else []

        def execute(self, _query):
            return rows

    def chain(_session, proposal, _now, _lang):
        return [
            ct.TimelineStep(proposal.created_at, "awaiting_approval", "Remedy proposed", ""),
            decision,
        ]

    monkeypatch.setattr(ct, "_proposal_steps", chain)
    case = SimpleNamespace(id="c", opened_at=ASKED - timedelta(minutes=10))
    return ct.case_timeline(Session(), case, DEADLINE + timedelta(days=1), "en", staff=staff)


@pytest.mark.parametrize("staff", [False, True])
def test_only_staff_see_replaced_proposals_and_the_pick_precedes_approval(monkeypatch, staff):
    # The app clock is a second behind the recorded choice.
    approved = ct.TimelineStep(PICKED - timedelta(seconds=1), "processing", "Approved", "")
    steps = _history(monkeypatch, _offer("refund_21000"), approved, staff=staff)
    assert any("₹45.00" in step.text for step in steps) == staff
    expected = ["Earlier proposal · replaced"] if staff else []
    expected.extend(
        ["Options offered", "Customer selected" if staff else "You selected", "Approved"]
    )
    assert [step.title for step in steps[2:]] == expected
    assert steps[-2].at == PICKED <= steps[-1].at


@pytest.mark.parametrize("staff", [False, True])
def test_offer_rejected_before_deadline_does_not_expire_later(monkeypatch, staff):
    rejected = ct.TimelineStep(ASKED + timedelta(hours=1), "declined", "Not approved", "")
    steps = _history(monkeypatch, _offer(), rejected, staff=staff)
    assert [step.title for step in steps[2:]] == [
        "Remedy proposed",
        "Options offered",
        "Not approved",
    ]


def test_selected_refund_update_follows_the_provider_time_despite_database_clock_skew():
    import uuid

    from fastapi import Response

    from app.api.routes_cases import customer_updates

    case = SimpleNamespace(
        id=uuid.uuid4(),
        transaction_id=uuid.uuid4(),
        language="en",
        status="resolved",
        close_reason=None,
        opened_at=ASKED,
        updated_at=DEADLINE,
    )
    proposal = SimpleNamespace(
        id=uuid.uuid4(), action="refund", amount_paise=21000, created_at=DEADLINE
    )
    approval = SimpleNamespace(decision="approved", decided_at=PICKED)
    paid = PICKED + timedelta(seconds=10)
    execution = SimpleNamespace(status="succeeded", updated_at=paid)
    verification = SimpleNamespace(status="verified", created_at=DEADLINE)
    row = (
        case,
        "en",
        "DEMO",
        proposal,
        None,
        approval,
        execution,
        verification,
        "succeeded",
        PICKED,
    )
    ctx = SimpleNamespace(role="customer", user_id=uuid.uuid4())
    db = SimpleNamespace(execute=lambda query: [row])
    (update,) = customer_updates(Response(), ctx, db, DEADLINE)
    assert update.stage == "confirmed"
    assert update.updated_at == paid
