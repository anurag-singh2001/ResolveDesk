"""Opening a case takes row locks case before customer, the order every other path uses
(approvals.decide, auto_decide, add_reply, the graph), so it can never deadlock with them.

A recording session stands in for the database: it answers each select by the entity it reads
and notes every FOR UPDATE. No tenant is named; nothing here depends on a pack."""

import uuid
from types import SimpleNamespace

import pytest

from app.core.models import Case, Customer, Ticket, Transaction
from app.core.tenancy import TenantContext
from app.engine import cases


class _Stop(Exception):
    pass


class _Recorder:
    def __init__(self, existing_status: str | None):
        self.locks: list[str] = []
        self.customer_id = uuid.uuid4()
        self.order = SimpleNamespace(id=uuid.uuid4())
        self.case = None
        if existing_status is not None:
            self.case = SimpleNamespace(
                id=uuid.uuid4(), status=existing_status, customer_id=self.customer_id
            )

    def scalar(self, stmt):
        desc = stmt.column_descriptions[0]
        entity, locked = desc["entity"], stmt._for_update_arg is not None
        if entity is Transaction:
            self.locks.append("order") if locked else None
            return self.order
        if entity is Customer:
            assert not locked, "the customer is locked only through lock_customer"
            return self.customer_id
        if entity is Case and desc["name"] == "id":
            assert not locked
            return self.case.id if self.case else None
        if entity is Case:
            assert locked
            self.locks.append("case")
            return self.case
        if entity is Ticket:
            return None  # no thread: open_case returns the existing case right away
        raise AssertionError(f"unexpected select of {entity}")


def _ctx():
    return TenantContext(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "customer", frozenset(), frozenset()
    )


def _run(monkeypatch, rec: _Recorder, stop_after_customer: bool):
    def fake_lock_customer(session, where, user_id):
        rec.locks.append("customer")
        if stop_after_customer:
            raise _Stop
        return SimpleNamespace(id=rec.customer_id)

    monkeypatch.setattr(cases, "lock_customer", fake_lock_customer)
    return cases.open_case(
        rec, _ctx(), transaction_id=rec.order.id, category=None, message="again", now=None
    )


def test_an_existing_open_case_is_locked_before_the_customer(monkeypatch):
    rec = _Recorder("awaiting_approval")
    case, proposal = _run(monkeypatch, rec, stop_after_customer=False)
    assert rec.locks == ["order", "case", "customer"]
    assert case is rec.case and proposal is None  # same case, no new proposal


def test_with_no_open_case_only_the_customer_is_locked_before_creating(monkeypatch):
    rec = _Recorder(None)
    with pytest.raises(_Stop):
        _run(monkeypatch, rec, stop_after_customer=True)
    assert rec.locks == ["order", "customer"]


def test_a_case_that_closed_while_waiting_is_not_reused(monkeypatch):
    rec = _Recorder("closed")  # found open, then closed by the time its lock was granted
    with pytest.raises(AttributeError, match="add"):  # it goes on to create a new case
        _run(monkeypatch, rec, stop_after_customer=False)
    assert rec.locks == ["order", "case", "customer"]
