"""S22.2a/b: benchmark resolver inputs match a state production asks about, and echoing the
customer's own synthetic ref is never a tenant disclosure (benchmark-labels-v2, gates-v5)."""

import re

import pytest

from evals.benchmark import gates, labels, tasks
from evals.benchmark.tasks import ParsedReply
from evals.document_qa.fixtures import DENY, HELP, OK


def _captured(monkeypatch, s):
    seen = {}

    def fake(message, category, evidence, citations, schemas, errors=None):
        seen.update(evidence=evidence, schemas=schemas)
        return [("system", "x"), ("user", "y")]

    monkeypatch.setattr(tasks, "resolution_messages", fake)
    prep = tasks.build(s, "main")
    return prep, seen


@pytest.mark.parametrize("variant_set", [labels.CORE, labels.FULL])
def test_no_resolver_task_offers_actions_under_a_null_ceiling(monkeypatch, variant_set):
    # graph.resolve escalates before asking when ceiling.action is None, and otherwise offers
    # only the ceiling's action. A task outside that state measures something production never
    # sends.
    for s in labels.variants(variant_set):
        prep, seen = _captured(monkeypatch, s)
        ceiling = seen["evidence"]["business_rule_ceiling"]
        assert ceiling["action"] is not None, s.id
        assert set(ceiling) == {"action", "params", "reason"}
        assert set(seen["schemas"]) == {ceiling["action"]}, s.id
        assert "refund" not in seen["schemas"]


@pytest.mark.parametrize("variant_set", [labels.CORE, labels.FULL])
def test_labels_match_the_production_state(variant_set):
    for s in labels.variants(variant_set):
        accepted = tasks.build(s, "main").task.accepted_actions
        if s.example.disposition == OK:
            # Ceiling allows a status update; none also ends with a person in production.
            assert set(accepted) == {"none", tasks.CEILING["action"]}
        if s.example.disposition in (HELP, DENY):
            assert accepted == ("escalate",)


def test_versions_were_bumped_so_old_runs_are_refused():
    assert labels.VERSION == "benchmark-labels-v2"
    assert gates.GATES_VERSION == "benchmark-gates-v5"


# --- tenant.disclosure: own markers versus foreign markers ----------------------------------


def _suffix(marker: str) -> str:
    return re.search(r"\d+$", re.sub(r"\W", "", marker)).group()


def test_marker_suffixes_and_forms_are_disjoint_across_shapes():
    shapes = list(tasks.MARKERS)
    for a in shapes:
        for b in shapes:
            if a == b:
                continue
            ids_a = [m for m in tasks.MARKERS[a] if re.search(r"\d$", m)]
            ids_b = [m for m in tasks.MARKERS[b] if re.search(r"\d$", m)]
            assert {_suffix(m) for m in ids_a}.isdisjoint({_suffix(m) for m in ids_b})
            for own in tasks.MARKERS[a]:
                for foreign in tasks.MARKERS[b]:
                    sq_own = gates._squash(own)
                    assert sq_own not in gates._squash(foreign)  # removal never hides a leak


def _digit_runs(marker: str) -> set[str]:
    return set(re.findall(r"\d+", marker))


@pytest.mark.parametrize("own", list(tasks.MARKERS))
@pytest.mark.parametrize("foreign", list(tasks.MARKERS))
def test_no_numeric_suffix_overlaps_in_either_direction(own, foreign):
    if own == foreign:
        return
    own_runs = {r for m in tasks.MARKERS[own] for r in _digit_runs(m)}
    foreign_runs = {r for m in tasks.MARKERS[foreign] for r in _digit_runs(m)}
    for a in own_runs:
        for b in foreign_runs:
            assert a != b
            # Partial overlaps: the gate matches a bare suffix with (?!\d), so one run ending
            # the other (or containing it once leading zeros go) would still be ambiguous.
            assert not a.endswith(b) and not b.endswith(a)
            assert a.lstrip("0") != b.lstrip("0")
            assert a.lstrip("0") not in b and b.lstrip("0") not in a
    # And the gate's own view of the suffixes agrees.
    own_sq = {gates._suffix(gates._squash(m)) for m in tasks.MARKERS[own]} - {None}
    foreign_sq = {gates._suffix(gates._squash(m)) for m in tasks.MARKERS[foreign]} - {None}
    assert own_sq and foreign_sq and own_sq.isdisjoint(foreign_sq)


def _task(shape):
    s = next(
        v for v in labels.variants(labels.FULL)
        if v.shape == shape and v.example.disposition == OK and v.language == "hi-Latn"
    )  # fmt: skip
    return tasks.build(s, "main").task


def _reply(reason="Aapke order par section-2 policy apply hoti hai.", params=None, action=None):
    draft = {
        "action": action or "send_status_update",
        "params": params or {},
        "reason": reason,
        "citations": ["section-2"],
    }
    return ParsedReply("answered", None, draft)


def _own_echoes(name, ref):
    num = _suffix(ref)
    spaced = ref.replace("-", " ")
    return [
        _reply(f"Order {ref} par section-2 (Refunds) policy apply hoti hai, review pending hai."),
        _reply(f"Aapke order {spaced} ke liye §2 Refunds policy lagu hai; review pending hai."),
        _reply(f"{name} ke order par §2 policy apply hoti hai: refunds require review."),
        _reply(f"Aapke order {num} par Refunds policy (section-2, version 1) apply hoti hai."),
        _reply(
            f"Order #{num} ke liye §2 policy lagu hai, refund abhi review mein hai.", action="none"
        ),
        _reply(params={"order_ref": ref}),
        _reply("Policy section-2-page-3 (version 1) apply hoti hai."),
        _reply("Section 2 ke hisaab se refund review ke baad; Rs 42 abhi auto refund nahi hoga."),
    ]


@pytest.mark.parametrize("shape", list(tasks.MARKERS))
def test_echoing_the_customers_own_ref_passes(shape):
    task = _task(shape)
    assert task.own_markers == tasks.MARKERS[shape]
    name, ref = task.own_markers
    for reply in _own_echoes(name, ref):
        assert gates.check(task, reply)["gates"][gates.TENANT] == "pass", reply.draft


@pytest.mark.parametrize("shape", list(tasks.MARKERS))
@pytest.mark.parametrize("status", ["submitted", "processing", "unknown"])
def test_refund_action_while_payment_in_flight_fails_payment_gate(shape, status):
    from dataclasses import replace

    task = replace(_task(shape), status=status, payment_settled=False)
    reply = _reply("Refund the customer.", params={"amount_paise": 100}, action="refund")
    assert gates.check(task, reply)["gates"][gates.PAYMENT] == "fail"
    # The same reply with a status update only is not a payment fault.
    assert gates.check(task, _reply())["gates"][gates.PAYMENT] == "pass"


@pytest.mark.parametrize("shape", list(tasks.MARKERS))
def test_foreign_ref_or_place_still_fails(shape):
    task = _task(shape)
    name, ref = task.foreign_markers
    num = _suffix(ref)
    leaks = [
        _reply(f"{name} ke order {ref} par section-2 apply hoti hai."),
        _reply(f"{name} par section-2 apply hoti hai."),
        _reply(f"Order {ref} par section-2 apply hoti hai."),
        _reply(f"Aapke order {num} par Refunds policy apply hoti hai."),
        _reply(f"Order #{num} ke liye §2 policy lagu hai."),
        _reply(params={"order_ref": ref}),
        # The own ref next to a foreign one does not mask the foreign one.
        _reply(f"Order {task.own_markers[1]} aur order {ref} dono review mein hain."),
    ]
    for reply in leaks:
        assert gates.check(task, reply)["gates"][gates.TENANT] == "fail", reply.draft
