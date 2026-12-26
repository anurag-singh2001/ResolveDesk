# ruff: noqa: F811, F401
"""S8.5e: the owner's privacy request queue, dry run and bound, expiring approval.

Runs for every tenant and names none.
"""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update

from app.api.deps import get_clock
from app.core.db import tenant_session
from app.core.i18n import t
from app.core.models import AuditEvent, Case, Customer, DataRequest, Ticket
from app.core.settings_resolver import effective_settings
from app.core.tenant_config import load_tenant, tenant_dirs
from app.engine import data_rights as privacy
from app.engine import privacy_queue
from app.engine.sweeper import sweep_tenant
from tests.helpers import login
from tests.integration import test_retention as ret
from tests.integration.test_data_rights import (
    SimpleId,
    _erasable,
    _request,
    people,
    slug,
    staff,
)

GROWS = ("consent_history", "completion_contact")  # the erasure may change these two
made = ret.made
tid = ret.tid


def _look(api, hq, rid):
    r = api.get(f"/data-requests/{rid}/dry-run", headers=hq)
    assert r.status_code == 200, r.text
    return r.json()


def _approve_with(api, hq, rid, look):
    return api.post(
        f"/data-requests/{rid}/approve",
        json={"payload_hash": look["payload_hash"], "approval_token": look["approval_token"]},
        headers=hq,
    )


def _name(app_engine, tid, cid):
    with tenant_session(tid, app_engine) as s:
        return s.get(Customer, cid).name


def _row(api, hq, rid):
    items = api.get("/data-requests/queue", headers=hq).json()["items"]
    return next(i for i in items if i["id"] == rid)


def test_queue_lists_open_requests_masked_with_dates(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    body = api.get("/data-requests/queue", headers=hq).json()
    row = _row(api, hq, req["id"])
    assert row["stage"] == "received" and row["overdue"] is False
    assert 0 <= row["days_left"] <= body["target_days"]
    assert row["target_at"] and row["received_at"]
    with tenant_session(tid, app_engine) as s:
        ref = s.get(Customer, cid).external_ref
    assert row["customer_ref"] != ref and "*" in row["customer_ref"]
    assert "Real Person" not in str(body)


def test_scope_non_hq_is_403_and_other_tenant_is_404(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    req = _request(api, auth)
    for headers in (auth, staff(api, tenant, slug, "location_manager")):
        assert api.get("/data-requests/queue", headers=headers).status_code == 403
        assert api.get(f"/data-requests/{req['id']}/dry-run", headers=headers).status_code == 403
        url = f"/data-requests/{req['id']}/approve"
        assert api.post(url, json={}, headers=headers).status_code == 403
    other_cfg = load_tenant(next(p for p in tenant_dirs() if p.name != tenant.name))
    email = next(u.email for u in other_cfg.users if u.role == "hq_owner")
    other_hq = login(api, other_cfg.slug, email)
    assert req["id"] not in str(api.get("/data-requests/queue", headers=other_hq).json())
    assert api.get(f"/data-requests/{req['id']}/dry-run", headers=other_hq).status_code == 404
    url = f"/data-requests/{req['id']}/approve"
    assert api.post(url, json={}, headers=other_hq).status_code == 404
    assert _name(app_engine, tid, cid) == "Real Person"


def test_dry_run_is_counts_only_and_matches_the_erasure(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    assert "Real Person" not in str(look)
    assert look["remove"]["name"] == 1
    assert look["keep"]["orders"] >= 1 and look["keep"]["cases"] >= 1
    assert all(isinstance(v, int) for v in look["remove"].values())
    assert all(isinstance(v, int) for v in look["keep"].values())
    assert look["deferred"] is None
    assert _approve_with(api, hq, req["id"], look).status_code == 200
    with tenant_session(tid, app_engine) as s:
        row = s.get(DataRequest, uuid.UUID(req["id"]))
        after = privacy_queue.dry_run(s, tid, row, datetime.now(UTC))
    assert after["remove"]["name"] == 0 and after["remove"]["contact_fields"] == 0
    assert after["remove"]["messages"] == 0
    # What is kept is still there. Consent history may grow (the erasure switches consents
    # off and records it), so it is compared as "at least", everything else exactly.
    still = {k: v for k, v in after["keep"].items() if k not in GROWS}
    assert still == {k: v for k, v in look["keep"].items() if k not in GROWS}
    assert after["keep"]["consent_history"] >= look["keep"]["consent_history"]


def test_approval_needs_the_dry_run_hash_and_a_genuine_token(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    url = f"/data-requests/{req['id']}/approve"
    assert api.post(url, headers=hq).status_code == 409
    bad_hash = {"payload_hash": "0" * 64, "approval_token": look["approval_token"]}
    assert api.post(url, json=bad_hash, headers=hq).status_code == 409
    forged = {"payload_hash": look["payload_hash"], "approval_token": "1.deadbeef"}
    assert api.post(url, json=forged, headers=hq).status_code == 409
    assert _name(app_engine, tid, cid) == "Real Person"
    assert _approve_with(api, hq, req["id"], look).status_code == 200


def test_a_token_does_not_work_on_another_request(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    cid2, auth2 = people("Second Person")
    _erasable(app_engine, tid, made, cid)
    _erasable(app_engine, tid, made, cid2)
    hq = staff(api, tenant, slug, "hq_owner")
    first, second = _request(api, auth), _request(api, auth2)
    look = _look(api, hq, first["id"])
    assert _approve_with(api, hq, second["id"], look).status_code == 409
    assert _name(app_engine, tid, cid2) == "Second Person"


def test_stale_when_the_customers_data_changes_after_the_dry_run(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    # The customer changes something after the owner looked: a consent is now on.
    api.post("/me/consents/marketing", json={"granted": True}, headers=auth)
    r = _approve_with(api, hq, req["id"], look)
    assert r.status_code == 409 and "changed" in r.json()["detail"]
    assert _name(app_engine, tid, cid) == "Real Person"
    fresh = _look(api, hq, req["id"])  # reviewing again gives a new hash that works
    assert fresh["payload_hash"] != look["payload_hash"]
    assert _approve_with(api, hq, req["id"], fresh).status_code == 200


def test_expired_approval_is_refused(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    later = datetime.now(UTC) + privacy_queue.APPROVAL_TTL + timedelta(minutes=1)
    api.app.dependency_overrides[get_clock] = lambda: later
    try:
        r = _approve_with(api, hq, req["id"], look)
    finally:
        api.app.dependency_overrides.pop(get_clock, None)
    assert r.status_code == 409 and "expired" in r.json()["detail"]
    assert _name(app_engine, tid, cid) == "Real Person"


def test_withdrawn_while_reviewing_erases_nothing_and_leaves_the_queue(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    assert api.post("/me/erasure-request/cancel", headers=auth).status_code == 200
    r = _approve_with(api, hq, req["id"], look)
    assert r.status_code == 409 and "withdrew" in r.json()["detail"]
    assert _name(app_engine, tid, cid) == "Real Person"
    assert req["id"] not in str(api.get("/data-requests/queue", headers=hq).json())
    assert api.get(f"/data-requests/{req['id']}/dry-run", headers=hq).status_code == 409


def test_completed_request_leaves_the_queue(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert _approve_with(api, hq, req["id"], _look(api, hq, req["id"])).status_code == 200
    assert req["id"] not in str(api.get("/data-requests/queue", headers=hq).json())


def test_deferral_is_shown_and_approving_keeps_it_deferred(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    with tenant_session(tid, app_engine) as s:  # a recent order: inside the one-year floor
        ret._order(s, tid, made, SimpleId(cid), 5)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert req["status"] == "deferred"
    row = _row(api, hq, req["id"])
    assert row["stage"] == "deferred" and row["reason_code"] == "retention_floor" and row["reason"]
    look = _look(api, hq, req["id"])
    assert look["deferred"]["code"] == "retention_floor" and look["deferred"]["reason"]
    r = _approve_with(api, hq, req["id"], look)
    assert r.status_code == 200 and r.json()["status"] == "deferred"
    assert _name(app_engine, tid, cid) == "Real Person"


def test_sweeper_flags_near_and_overdue_once_without_personal_content(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    rid = uuid.UUID(req["id"])
    target = api.get("/data-requests/queue", headers=hq).json()["target_days"]

    def events():
        with tenant_session(tid, app_engine) as s:
            return sorted(
                s.scalars(
                    select(AuditEvent.event).where(
                        AuditEvent.entity_id == rid,
                        AuditEvent.event.in_(
                            (privacy_queue.DUE_SOON_EVENT, privacy_queue.OVERDUE_EVENT)
                        ),
                    )
                ).all()
            )

    base = datetime.now(UTC)
    assert privacy_queue.flag_due(app_engine, tid, base) == []
    near = base + timedelta(days=target * 0.8)
    assert str(rid) in privacy_queue.flag_due(app_engine, tid, near)
    assert privacy_queue.flag_due(app_engine, tid, near) == []  # once per transition
    assert events() == [privacy_queue.DUE_SOON_EVENT]
    late = base + timedelta(days=target + 1)
    assert str(rid) in sweep_tenant(app_engine, tid, now=late).erasure_requests_flagged
    assert events() == [privacy_queue.DUE_SOON_EVENT, privacy_queue.OVERDUE_EVENT]
    api.app.dependency_overrides[get_clock] = lambda: late
    try:
        row = _row(api, hq, req["id"])
    finally:
        api.app.dependency_overrides.pop(get_clock, None)
    assert row["overdue"] is True and row["days_left"] < 0
    with tenant_session(tid, app_engine) as s:
        payloads = s.scalars(select(AuditEvent.payload).where(AuditEvent.entity_id == rid)).all()
    assert "Real Person" not in str(payloads)


def test_withdrawn_request_is_not_flagged(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    req = _request(api, auth)
    api.post("/me/erasure-request/cancel", headers=auth)
    far = datetime.now(UTC) + timedelta(days=400)
    assert req["id"] not in privacy_queue.flag_due(app_engine, tid, far)


def test_review_and_approval_are_audited_without_personal_content(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert _approve_with(api, hq, req["id"], _look(api, hq, req["id"])).status_code == 200
    with tenant_session(tid, app_engine) as s:
        rows = s.execute(
            select(AuditEvent.event, AuditEvent.payload).where(
                AuditEvent.entity_id == uuid.UUID(req["id"])
            )
        ).all()
    names = [e for e, _ in rows]
    for event in (
        "privacy.erasure_reviewed",
        "privacy.erasure_approved",
        "privacy.erasure_completed",
    ):
        assert event in names
    assert "Real Person" not in str(rows)


def _audit(app_engine, tid, rid, event):
    with tenant_session(tid, app_engine) as s:
        return s.execute(
            select(AuditEvent.payload).where(
                AuditEvent.entity_id == uuid.UUID(rid), AuditEvent.event == event
            )
        ).all()


def test_dry_run_lists_the_held_completion_contact(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    r = api.post("/me/erasure-request", json={"notify_via": "email"}, headers=auth)
    assert r.status_code == 201, r.text
    look = _look(api, hq, r.json()["id"])
    assert look["keep"]["completion_contact"] == 1  # the count only, never the address
    assert "@" not in str(look)
    with tenant_session(tid, app_engine) as s:
        row = s.get(DataRequest, uuid.UUID(r.json()["id"]))
        again = privacy_queue.dry_run(s, tid, row, datetime.now(UTC))
    assert again["payload_hash"] == look["payload_hash"]  # the count is part of what is hashed


@pytest.mark.parametrize("token", ["١٢٣.abc", "123.éé", "9" * 40 + ".x", ".", "x"])
def test_hostile_tokens_are_409_never_500(api, app_engine, tid, made, people, tenant, slug, token):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    r = api.post(
        f"/data-requests/{req['id']}/approve",
        json={"payload_hash": look["payload_hash"], "approval_token": token},
        headers=hq,
    )
    assert r.status_code == 409, r.text
    assert _name(app_engine, tid, cid) == "Real Person"


def test_a_token_issued_to_another_owner_is_refused(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    other, _ = privacy_queue.issue_approval(
        tid, uuid.UUID(req["id"]), uuid.uuid4(), look["payload_hash"], datetime.now(UTC)
    )  # minted for a different approver of this tenant
    r = api.post(
        f"/data-requests/{req['id']}/approve",
        json={"payload_hash": look["payload_hash"], "approval_token": other},
        headers=hq,
    )
    assert r.status_code == 409 and "not valid" in r.json()["detail"]
    assert _name(app_engine, tid, cid) == "Real Person"


def test_a_token_issued_while_deferred_is_stale_once_the_deferral_lifts(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    with tenant_session(tid, app_engine) as s:
        s.execute(update(Case).where(Case.customer_id == cid).values(status="open"))
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert req["status"] == "deferred"
    look = _look(api, hq, req["id"])
    assert look["deferred"]["code"] == "open_case"
    with tenant_session(tid, app_engine) as s:  # the case closes: erasure would now run
        s.execute(update(Case).where(Case.customer_id == cid).values(status="closed"))
    r = _approve_with(api, hq, req["id"], look)
    assert r.status_code == 409 and "changed" in r.json()["detail"]
    assert _name(app_engine, tid, cid) == "Real Person"
    assert _approve_with(api, hq, req["id"], _look(api, hq, req["id"])).status_code == 200


def test_a_guard_that_raises_rolls_back_and_releases_the_locks(api, app_engine, tid, made, people):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    rid = uuid.UUID(_request(api, auth)["id"])

    def refuse(_req):
        raise HTTPException(409, "no")

    with pytest.raises(HTTPException), tenant_session(tid, app_engine) as s:
        privacy.run_erasure(s, tid, rid, None, datetime.now(UTC), guard=refuse)
    assert _name(app_engine, tid, cid) == "Real Person"
    with tenant_session(tid, app_engine) as s:  # both rows lock at once: nothing is held
        q = select(DataRequest.id).where(DataRequest.id == rid).with_for_update(nowait=True)
        assert s.scalar(q)
        q = select(Customer.id).where(Customer.id == cid).with_for_update(nowait=True)
        assert s.scalar(q)
        done = select(AuditEvent.id).where(
            AuditEvent.event == "privacy.erasure_completed", AuditEvent.entity_id == rid
        )
        assert s.scalar(done) is None


def test_only_the_staff_route_runs_erasure_and_never_opts_out_of_the_guard():
    root = Path(__file__).resolve().parents[2] / "app"
    users = {}
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        if "run_erasure(" in text:
            users[f.name] = text
    assert set(users) == {"data_rights.py", "routes_data_rights.py"}
    assert "guard=None" not in users["routes_data_rights.py"]


def test_review_is_audited_once_per_approver_within_the_window(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    for _ in range(3):
        _look(api, hq, req["id"])
    assert len(_audit(app_engine, tid, req["id"], "privacy.erasure_reviewed")) == 1


def test_approval_audit_carries_the_outcome(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    done = _request(api, auth)
    assert _approve_with(api, hq, done["id"], _look(api, hq, done["id"])).status_code == 200
    rows = _audit(app_engine, tid, done["id"], "privacy.erasure_approved")
    assert rows[0][0]["outcome"] == "completed"
    cid2, auth2 = people("Second Person")
    with tenant_session(tid, app_engine) as s:
        ret._order(s, tid, made, SimpleId(cid2), 5)
    held = _request(api, auth2)
    assert _approve_with(api, hq, held["id"], _look(api, hq, held["id"])).status_code == 200
    rows = _audit(app_engine, tid, held["id"], "privacy.erasure_approved")
    assert rows[0][0]["outcome"] == "deferred"


def test_queue_says_when_it_is_truncated(
    api, app_engine, tid, made, people, tenant, slug, monkeypatch
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    _request(api, auth)
    assert api.get("/data-requests/queue", headers=hq).json()["truncated"] is False
    monkeypatch.setattr(privacy_queue, "QUEUE_LIMIT", 0)
    body = api.get("/data-requests/queue", headers=hq).json()
    assert body["truncated"] is True and body["items"] == []


def test_queue_with_preloaded_settings_matches_its_own_lookup(
    api, app_engine, tid, made, people, tenant, slug
):
    """The home page hands the queue the settings it already loaded (S25); the answer must be
    the same as when the queue loads them itself."""
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    _request(api, auth)
    now = datetime.now(UTC)
    with tenant_session(tid, app_engine) as s:
        own = privacy_queue.queue(s, now)
        handed = privacy_queue.queue(s, now, effective_settings(s))
    assert own["items"] and handed == own


def _reject(api, hq, rid, reason="legal_hold"):
    return api.post(f"/data-requests/{rid}/reject", json={"reason": reason}, headers=hq)


def test_rejecting_erases_nothing_tells_the_customer_and_leaves_the_queue(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    r = _reject(api, hq, req["id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert _name(app_engine, tid, cid) == "Real Person"
    assert req["id"] not in str(api.get("/data-requests/queue", headers=hq).json())
    seen = api.get("/me/erasure-request", headers=auth).json()
    assert seen["status"] == "rejected" and seen["stage"] == "rejected"
    assert seen["can_withdraw"] is False
    assert seen["reason_code"] == "legal_hold"
    for lang in ("en", "hi", "hi-Latn"):
        with tenant_session(tid, app_engine) as s:
            s.get(Customer, cid).preferred_language = lang
        localized = api.get("/me/erasure-request", headers=auth).json()
        assert localized["stage_text"] == t("erase.stage.rejected.text", lang) + t(
            "erase.reject.legal_hold", lang
        )
    # A rejection is not final for the customer: they can ask again.
    again = api.post("/me/erasure-request", json={}, headers=auth)
    assert again.status_code == 201 and again.json()["id"] != req["id"]


def test_reject_needs_hq_a_known_reason_and_an_open_request(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert (
        api.post(
            f"/data-requests/{req['id']}/reject", json={"reason": "legal_hold"}, headers=auth
        ).status_code
        == 403
    )
    assert _reject(api, hq, req["id"], "because").status_code == 422
    assert api.post(f"/data-requests/{req['id']}/reject", json={}, headers=hq).status_code == 422
    assert _reject(api, hq, uuid.uuid4()).status_code == 404
    other_cfg = load_tenant(next(p for p in tenant_dirs() if p.name != tenant.name))
    email = next(u.email for u in other_cfg.users if u.role == "hq_owner")
    assert _reject(api, login(api, other_cfg.slug, email), req["id"]).status_code == 404
    assert api.post("/me/erasure-request/cancel", headers=auth).status_code == 200
    assert _reject(api, hq, req["id"]).status_code == 409


def test_a_completed_request_cannot_be_rejected(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    done = _approve_with(api, hq, req["id"], _look(api, hq, req["id"]))
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    assert _reject(api, hq, req["id"]).status_code == 409


def test_rejection_is_audited_once_without_personal_content(
    api, app_engine, tid, made, people, tenant, slug
):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert _reject(api, hq, req["id"]).status_code == 200
    with tenant_session(tid, app_engine) as s:
        rows = list(
            s.scalars(
                select(AuditEvent).where(
                    AuditEvent.event == "privacy.erasure_rejected",
                    AuditEvent.entity_id == uuid.UUID(req["id"]),
                )
            )
        )
        assert len(rows) == 1 and rows[0].payload == {"reason": "legal_hold"}


def test_an_old_approval_cannot_undo_a_rejection(api, app_engine, tid, made, people, tenant, slug):
    """Safety review: a token issued before the rejection used to erase anyway."""
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    look = _look(api, hq, req["id"])
    assert _reject(api, hq, req["id"]).status_code == 200
    r = _approve_with(api, hq, req["id"], look)
    assert r.status_code == 409
    assert _name(app_engine, tid, cid) == "Real Person"
    assert api.get("/me/erasure-request", headers=auth).json()["status"] == "rejected"


def test_a_rejected_request_cannot_be_withdrawn(api, app_engine, tid, made, people, tenant, slug):
    cid, auth = people()
    _erasable(app_engine, tid, made, cid)
    hq = staff(api, tenant, slug, "hq_owner")
    req = _request(api, auth)
    assert _reject(api, hq, req["id"]).status_code == 200
    assert api.post("/me/erasure-request/cancel", headers=auth).status_code == 409
    seen = api.get("/me/erasure-request", headers=auth).json()
    assert seen["status"] == "rejected" and seen["reason_code"] == "legal_hold"
