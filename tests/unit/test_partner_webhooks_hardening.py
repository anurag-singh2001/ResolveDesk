"""S24 safety-review fixes for the simulated partner webhooks, without a database.

Follow-ups lock and match only this endpoint's own webhook orders at its location; log growth is
capped; a failed log write never changes the answer; only the order-ref race is a conflict;
partner-collected orders are refused refunds whatever the settings; control characters are
refused; a chunked body is cut off at 32 KB. Tenant data comes from the `tenant` fixture.
"""

import contextlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.api.deps import get_db_engine
from app.core import partner_webhooks as pw
from app.core.models import Transaction
from app.core.settings_resolver import resolve
from app.core.tenant_config import load_tenant
from app.core.verticals import load_pack
from app.engine import partner_inbox
from app.engine.eligibility import (
    PARTNER_COLLECTED_METHOD,
    aggregator_only,
    aggregator_sources,
    is_aggregator_order,
)
from app.main import create_app

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
SECRET = "unit-test-server-secret-unit-test-server-secret"


def _ep() -> partner_inbox.Endpoint:
    return partner_inbox.Endpoint(uuid.uuid4(), uuid.uuid4(), "made_up_app", uuid.uuid4())


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


# --- follow-ups touch only this endpoint's webhook orders, locked -----------------------------


def test_follow_up_order_query_is_scoped_and_locked():
    sql = _sql(partner_inbox.order_query(_ep(), "SIM-1"))
    assert "transactions.location_id = " in sql
    assert "transactions.attributes ->> " in sql  # attributes['partner_endpoint'] = endpoint id
    assert "transactions.source = " in sql and "transactions.external_ref = " in sql
    assert sql.rstrip().endswith("FOR UPDATE")


# --- log caps and failures --------------------------------------------------------------------


class _Log:
    def __init__(self, monkeypatch, *, fail: bool = False):
        self.rows: list[tuple] = []

        def log(s, ep, status, **kw):
            if fail:
                raise RuntimeError("database went away")
            self.rows.append((status, kw.get("reason")))

        monkeypatch.setattr(partner_inbox, "_log", log)
        monkeypatch.setattr(partner_inbox, "_lock_duplicates", lambda s, ep, eid: None)
        monkeypatch.setattr(
            partner_inbox, "tenant_session", lambda tid, engine: contextlib.nullcontext(None)
        )


@pytest.mark.parametrize(("recent", "logged"), [(0, True), (19, True), (20, False), (500, False)])
def test_rejection_logging_is_capped_per_endpoint_per_minute(monkeypatch, recent, logged):
    log = _Log(monkeypatch)
    monkeypatch.setattr(partner_inbox, "_recent_rejections", lambda s, ep: recent)
    partner_inbox._log_rejection(None, _ep(), "bad_signature")
    assert (log.rows == [("rejected", "bad_signature")]) is logged


def test_a_failed_rejection_log_never_raises(monkeypatch):
    _Log(monkeypatch, fail=True)
    monkeypatch.setattr(partner_inbox, "_recent_rejections", lambda s, ep: 0)
    partner_inbox._log_rejection(None, _ep(), "bad_signature")  # no exception


def test_bad_signature_is_401_even_when_the_log_write_fails(monkeypatch):
    ep = _ep()
    monkeypatch.setattr(
        partner_inbox, "get_settings", lambda: SimpleNamespace(app_env="test", jwt_secret=SECRET)
    )
    monkeypatch.setattr(partner_inbox, "lookup_endpoint", lambda engine, eid: ep)

    def broken(tid, engine):
        raise RuntimeError("database went away")

    monkeypatch.setattr(partner_inbox, "tenant_session", broken)
    raw = b"{}"
    headers = pw.signed_headers(ep.id, "wrong-secret", int(NOW.timestamp()), raw)
    out = partner_inbox.receive(None, ep.source_key, raw, headers, now=NOW)
    assert (out.http_status, out.body) == (401, {"status": "rejected"})


@pytest.mark.parametrize(("already", "logged"), [(0, True), (2, True), (3, False)])
def test_duplicate_rows_are_capped_per_event(monkeypatch, already, logged):
    log = _Log(monkeypatch)
    monkeypatch.setattr(partner_inbox, "_duplicates_logged", lambda s, ep, eid: already)
    event = SimpleNamespace(event_id="evt_1", type="order.placed", order=SimpleNamespace(ref="R"))
    partner_inbox._log_duplicate(None, _ep(), event, {})
    assert bool(log.rows) is logged


# --- only the order-ref race is a conflict ----------------------------------------------------


class _Session:
    def begin_nested(self):
        return contextlib.nullcontext()


def _integrity(constraint: str | None) -> IntegrityError:
    orig = SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
    return IntegrityError("INSERT ...", {}, orig)


def _record(monkeypatch, constraint: str | None, known_after: bool):
    log = _Log(monkeypatch)
    monkeypatch.setattr(
        partner_inbox, "tenant_session", lambda tid, engine: contextlib.nullcontext(_Session())
    )
    calls = iter([False, known_after])
    monkeypatch.setattr(partner_inbox, "_known_event", lambda s, ep, eid: next(calls))
    monkeypatch.setattr(partner_inbox, "_duplicates_logged", lambda s, ep, eid: 0)

    def apply(s, ep, pack, event):
        raise _integrity(constraint)

    monkeypatch.setattr(partner_inbox, "_apply", apply)
    event = pw.parse_event(
        pw.encode(
            {
                "event_id": "evt_r",
                "type": "order.cancelled",
                "occurred_at": "2026-12-26T11:00:00+00:00",
                "order": {"ref": "R1", "reason": "x"},
            }
        )
    )
    return partner_inbox._record(None, _ep(), None, event), log


def test_order_ref_race_is_ignored_as_conflict(monkeypatch):
    out, log = _record(monkeypatch, partner_inbox.ORDER_REF_CONSTRAINT, known_after=False)
    assert out.body == {"status": "ignored", "reason": "conflict"}
    assert log.rows == [("ignored", "conflict")]


def test_order_ref_race_won_by_a_copy_of_this_event_is_a_duplicate(monkeypatch):
    """Copies of one order.placed race: the loser trips the order ref first, but the winner
    carried the same event, so the answer is duplicate (an ignored row would hit the event key)."""
    out, log = _record(monkeypatch, partner_inbox.ORDER_REF_CONSTRAINT, known_after=True)
    assert out.body == {"status": "duplicate"} and log.rows == [("duplicate", None)]


def test_conflict_log_that_hits_the_event_key_becomes_a_duplicate(monkeypatch):
    # Sets up the session and an _apply that trips the order ref; the log is replaced below.
    _record(monkeypatch, partner_inbox.ORDER_REF_CONSTRAINT, known_after=False)
    rows: list = []

    def log_once(s, ep, status, **kw):
        if status == "ignored":
            raise _integrity(partner_inbox.EVENT_KEY_CONSTRAINT)
        rows.append((status, kw.get("reason")))

    monkeypatch.setattr(partner_inbox, "_log", log_once)
    calls = iter([False, False])
    monkeypatch.setattr(partner_inbox, "_known_event", lambda s, ep, eid: next(calls))
    event = pw.parse_event(
        pw.encode(
            {
                "event_id": "evt_r2",
                "type": "order.cancelled",
                "occurred_at": "2026-12-26T11:00:00+00:00",
                "order": {"ref": "R2", "reason": "x"},
            }
        )
    )
    out = partner_inbox._record(None, _ep(), None, event)
    assert out.body == {"status": "duplicate"} and rows == [("duplicate", None)]


def test_duplicate_logging_takes_the_event_lock_before_counting(monkeypatch):
    order: list[str] = []
    monkeypatch.setattr(partner_inbox, "_lock_duplicates", lambda s, ep, eid: order.append("lock"))
    monkeypatch.setattr(
        partner_inbox, "_duplicates_logged", lambda s, ep, eid: order.append("count") or 0
    )
    monkeypatch.setattr(partner_inbox, "_log", lambda s, ep, status, **kw: order.append(status))
    event = SimpleNamespace(event_id="evt_1", type="order.placed", order=SimpleNamespace(ref="R"))
    partner_inbox._log_duplicate(None, _ep(), event, {})
    assert order == ["lock", "count", "duplicate"]


def test_conflict_log_hitting_another_constraint_is_raised(monkeypatch):
    _record(monkeypatch, partner_inbox.ORDER_REF_CONSTRAINT, known_after=False)

    def log(s, ep, status, **kw):
        raise _integrity("ck_partner_events_status")

    monkeypatch.setattr(partner_inbox, "_log", log)
    monkeypatch.setattr(partner_inbox, "_known_event", lambda s, ep, eid: False)
    event = pw.parse_event(
        pw.encode(
            {
                "event_id": "evt_r3",
                "type": "order.cancelled",
                "occurred_at": "2026-12-26T11:00:00+00:00",
                "order": {"ref": "R3", "reason": "x"},
            }
        )
    )
    with pytest.raises(IntegrityError):
        partner_inbox._record(None, _ep(), None, event)


def test_event_key_race_is_a_duplicate(monkeypatch):
    out, log = _record(monkeypatch, partner_inbox.EVENT_KEY_CONSTRAINT, known_after=True)
    assert out.body == {"status": "duplicate"} and log.rows == [("duplicate", None)]


@pytest.mark.parametrize("constraint", ["ck_line_items_money", None])
def test_any_other_integrity_error_is_raised(monkeypatch, constraint):
    with pytest.raises(IntegrityError):
        _record(monkeypatch, constraint, known_after=False)


# --- partner-collected orders are refused refunds whatever the settings -----------------------


def _settings(tenant: Path) -> dict:
    cfg = load_tenant(tenant)
    return resolve(load_pack(cfg.vertical_pack).settings, cfg.settings.org)


def test_partner_collected_payment_makes_the_order_aggregator_only(tenant):
    settings = _settings(tenant)
    pack = load_pack(load_tenant(tenant).vertical_pack)
    own = [src for src in pack.order_sources if src not in aggregator_sources(settings)]
    assert own, "every pack has an own channel"
    order = Transaction(source=own[0])
    no_sources = {**settings, "aggregator_order_sources": []}
    for s in (settings, no_sources):
        assert aggregator_only(order, s, [PARTNER_COLLECTED_METHOD])
        assert aggregator_only(order, s, ["upi", PARTNER_COLLECTED_METHOD])
    # Without a partner payment the outcome is exactly the old source rule.
    for src in pack.order_sources:
        o = Transaction(source=src)
        for methods in ([], ["upi"], ["card", "upi"]):
            assert aggregator_only(o, settings, methods) is is_aggregator_order(o, settings)


def test_the_webhook_writes_the_partner_payment_marker():
    assert partner_inbox.PARTNER_PAYMENT_METHOD == PARTNER_COLLECTED_METHOD


# --- control characters and redaction ---------------------------------------------------------


def _placed(**order) -> dict:
    base = {
        "ref": "SIM-1",
        "customer_ref": "C000000",
        "items": [{"sku": "S1", "name": "Item", "qty": 1, "unit_paise": 100}],
        "total_paise": 100,
        "promised_at": "2026-12-26T11:30:00+00:00",
    }
    return {
        "event_id": "evt_1",
        "type": "order.placed",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": base | order,
    }


def _ok(event: dict) -> bool:
    try:
        pw.parse_event(pw.encode(event))
    except pw.InvalidEvent:
        return False
    return True


@pytest.mark.parametrize("bad", ["\x00", "\x07", "\x1b", "\x7f", "\x85", "\n", "\t"])
def test_control_characters_are_refused_in_single_line_fields(bad):
    assert not _ok(_placed(customer_ref=f"C0{bad}"))
    item = {"sku": "S1", "name": f"It{bad}em", "qty": 1, "unit_paise": 100}
    assert not _ok(_placed(items=[item]))
    item = {"sku": f"S{bad}1", "name": "Item", "qty": 1, "unit_paise": 100}
    assert not _ok(_placed(items=[item]))
    cancel = {
        "event_id": "e",
        "type": "order.cancelled",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": {"ref": "R1", "reason": f"x{bad}y"},
    }
    assert not _ok(cancel)


def _complaint(text: str) -> dict:
    return {
        "event_id": "e",
        "type": "complaint.raised",
        "occurred_at": "2026-12-26T11:00:00+00:00",
        "order": {"ref": "R1", "category": "late_delivery", "text": text},
    }


def test_complaint_text_keeps_line_breaks_only():
    assert _ok(_complaint("Cold food.\nLate too.\r\nPlease check."))
    for bad in ("\x00", "\t", "\x1b", "\x7f"):
        assert not _ok(_complaint(f"Cold{bad}food"))


def test_receiver_answers_422_invalid_for_control_characters(monkeypatch):
    ep = _ep()
    monkeypatch.setattr(
        partner_inbox, "get_settings", lambda: SimpleNamespace(app_env="test", jwt_secret=SECRET)
    )
    monkeypatch.setattr(partner_inbox, "lookup_endpoint", lambda engine, eid: ep)
    monkeypatch.setattr(partner_inbox, "_catalogue", lambda s, e: (None, object()))
    _Log(monkeypatch)
    raw = pw.encode(_placed(customer_ref="C0\x00"))
    secret = pw.derive_secret(SECRET, ep.id)
    headers = pw.signed_headers(ep.id, secret, int(NOW.timestamp()), raw)
    out = partner_inbox.receive(None, ep.source_key, raw, headers, now=NOW)
    assert (out.http_status, out.body) == (422, {"status": "invalid", "reason": "schema"})


@pytest.mark.parametrize(
    "phone", ["98765 43210", "98765-43210", "98.765.43210", "+91 (98765) 43210", "9876543210"]
)
def test_phone_numbers_with_dots_spaces_or_dashes_are_redacted(phone):
    out = pw.redact_text(f"call {phone} now")
    assert "[redacted]" in out and "765" not in out


# --- body cap while streaming -----------------------------------------------------------------


def _client(monkeypatch, seen: list) -> TestClient:
    def receive(engine, source_key, raw, headers, **kw):
        seen.append(len(raw))
        return partner_inbox.Outcome(401, {"status": "rejected"})

    monkeypatch.setattr(partner_inbox, "receive", receive)
    app = create_app()
    app.dependency_overrides[get_db_engine] = lambda: None
    return TestClient(app)


def test_chunked_body_over_32_kb_is_cut_off_before_the_receiver(monkeypatch):
    seen: list = []
    client = _client(monkeypatch, seen)
    chunk = b"x" * 4096

    def body():
        for _ in range(pw.MAX_BODY_BYTES // len(chunk) + 2):
            yield chunk

    resp = client.post("/webhooks/partners/made_up_app", content=body())
    assert resp.status_code == 413 and resp.json() == {"status": "rejected"}
    assert seen == []


def test_chunked_body_under_the_cap_reaches_the_receiver(monkeypatch):
    seen: list = []
    client = _client(monkeypatch, seen)

    def body():
        yield b'{"a":'
        yield b"1}"

    resp = client.post("/webhooks/partners/made_up_app", content=body())
    assert resp.status_code == 401 and seen == [7]
