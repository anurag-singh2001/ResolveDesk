"""A voucher in place of a refund is bounded by that refund plus a small bonus (2026-12-24),
rounded down to a whole rupee but never below the refund (2026-12-25).

Pure checks on the voucher action, the money helper and the resolver's sizing, for every
tenant's own pack and settings; no tenant is named.
"""

import uuid
from dataclasses import replace

import pytest

from app.actions.base import Facts, get_action
from app.actions.free_item_voucher import replacement_cap_paise
from app.core.money import percent_of, plus_percent, uplift_cap_paise
from app.core.settings_resolver import SettingsError, resolve
from app.core.tenant_config import load_tenant
from app.core.verticals import load_pack
from app.engine.resolver import _refund_bound, _voucher

ORDER = 6900  # Rs 69: the owner's example (a Rs 34.50 refund at the 50% cap)


def _settings(tenant, **over):
    cfg = load_tenant(tenant)
    pack = load_pack(cfg.vertical_pack)
    return pack, {**resolve(pack.settings, cfg.settings.org), **over}


def _facts(s, refund_cap, used=0, total=ORDER):
    return Facts(
        settings=s,
        order_total_paise=total,
        voucher_replaces_refund_paise=refund_cap,
        voucher_uplifts_90d=used,
    )


def _check(facts, value):
    action = get_action("free_item_voucher")()
    inp = action.Input(transaction_id=uuid.uuid4(), value_paise=value, reason="x")
    return action, inp, action.validate(None, inp, facts)


# --- settings ------------------------------------------------------------------------------


def test_uplift_settings_are_lowerable_pack_limits(tenant):
    pack, s = _settings(tenant)
    for key in ("voucher_uplift_max_pct", "voucher_uplift_max_per_90d"):
        assert pack.settings[key].kind == "limit"
        assert isinstance(s[key], int) and s[key] >= 0
    pct = pack.settings["voucher_uplift_max_pct"].default
    assert 0 < pct <= 25  # a small bonus, never "double the refund"
    assert pack.settings["voucher_uplift_max_per_90d"].default == 2


def test_a_tenant_can_lower_the_uplift_but_never_raise_it(tenant):
    pack, _ = _settings(tenant)
    default = pack.settings["voucher_uplift_max_pct"].default
    assert resolve(pack.settings, {"voucher_uplift_max_pct": 0})["voucher_uplift_max_pct"] == 0
    raised = resolve(pack.settings, {"voucher_uplift_max_pct": default + 50})
    assert raised["voucher_uplift_max_pct"] == default
    with pytest.raises(SettingsError):
        resolve(pack.settings, {"voucher_uplift_max_pct": 12.5})  # integer percent only


# --- the money helper ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "amount,pct,want",
    [(3450, 10, 3795), (3450, 15, 3967), (3450, 0, 3450), (1, 10, 1), (0, 10, 0), (999, 25, 1248)],
)
def test_plus_percent_floors_in_integer_paise(amount, pct, want):
    assert plus_percent(amount, pct) == want


@pytest.mark.parametrize("bad", [10.0, -1, True, "10"])
def test_plus_percent_rejects_anything_but_a_non_negative_int(bad):
    with pytest.raises((TypeError, ValueError)):
        plus_percent(3450, bad)


def test_plus_percent_rejects_float_money():
    with pytest.raises(TypeError):
        plus_percent(34.5, 10)


@pytest.mark.parametrize(
    "refund,pct,want",
    [
        (23000, 15, 26400),  # Rs 230 at 15%: 26450 rounded down to Rs 264.00
        (23000, 10, 25300),  # already a whole rupee: unchanged
        (3450, 10, 3700),  # Rs 37.95 rounded down to Rs 37.00, still above the refund
        (1050, 1, 1050),  # 1060 floors to 1000, below the refund: the refund itself
        (3450, 0, 3450),  # no bonus: the exact refund, paise included
        (3450, 2, 3500),  # 3519 floors to 3500, just above the refund
        (3499, 1, 3500),  # 3533 floors to 3500, one paisa above the refund
        (3460, 1, 3460),  # 3494 floors to 3400 < 3460: the refund itself
        (0, 10, 0),
    ],
)
def test_uplift_cap_rounds_down_to_the_rupee_but_never_below_the_refund(refund, pct, want):
    assert uplift_cap_paise(refund, pct) == want
    assert uplift_cap_paise(refund, pct) >= refund  # never below the refund
    assert uplift_cap_paise(refund, pct) <= plus_percent(refund, pct)  # never above the uplift
    assert uplift_cap_paise(refund, pct) % 100 == 0 or uplift_cap_paise(refund, pct) == refund


@pytest.mark.parametrize("bad", [(34.5, 10), (3450, 10.0), (3450, -1), (True, 10)])
def test_uplift_cap_rejects_non_integer_input(bad):
    with pytest.raises((TypeError, ValueError)):
        uplift_cap_paise(*bad)


# --- the cap ---------------------------------------------------------------------------------


def test_cap_is_the_refund_cap_plus_the_percent_floored_to_the_rupee(tenant):
    _, s = _settings(tenant)
    pct = s["voucher_uplift_max_pct"]
    uplifted = 3450 * (100 + pct) // 100
    assert replacement_cap_paise(_facts(s, 3450)) == max(3450, uplifted - uplifted % 100)


def test_owners_example_rs_34_50_refund_at_10_percent_is_rs_37_00(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    assert replacement_cap_paise(_facts(s, 3450)) == 3700  # Rs 37.95 rounded down


def test_a_floor_below_the_refund_falls_back_to_the_refund(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=1)
    facts = _facts(s, 1050)  # Rs 10.50 + 1% = 1060, floored to 1000 < 1050
    assert replacement_cap_paise(facts) == 1050
    assert _check(facts, 1050)[2].ok and not _check(facts, 1051)[2].ok
    rng = get_action("free_item_voucher")().amount_range(facts)
    assert (rng.max_paise, rng.step_paise) == (1050, 1)  # the exact refund stays selectable


def test_zero_percent_means_never_more_than_the_refund(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=0)
    facts = _facts(s, 3450)
    assert replacement_cap_paise(facts) == 3450
    assert _check(facts, 3450)[2].ok and not _check(facts, 3451)[2].ok


def test_no_bonus_once_the_customer_used_their_uplifts(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    limit = s["voucher_uplift_max_per_90d"]
    assert replacement_cap_paise(_facts(s, 3450, used=limit - 1)) == 3700
    assert replacement_cap_paise(_facts(s, 3450, used=limit)) == 3450
    assert replacement_cap_paise(_facts(s, 3450, used=limit + 5)) == 3450


def test_a_per_90d_limit_of_zero_gives_no_bonus(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10, voucher_uplift_max_per_90d=0)
    assert replacement_cap_paise(_facts(s, 3450)) == 3450


def test_a_stored_pack_without_the_new_keys_gives_no_bonus(tenant):
    _, s = _settings(tenant)
    old = {k: v for k, v in s.items() if not k.startswith("voucher_uplift_")}
    assert replacement_cap_paise(_facts(old, 3450)) == 3450


def test_a_standalone_voucher_has_no_replacement_cap(tenant):
    _, s = _settings(tenant)
    facts = Facts(settings=s, order_total_paise=ORDER)
    assert replacement_cap_paise(facts) is None
    _, _, result = _check(facts, ORDER)
    assert result.ok and "voucher_replacement_cap_paise" not in result.checks


# --- validation ------------------------------------------------------------------------------


def test_validation_rejects_a_voucher_above_the_bound_with_a_plain_reason(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    facts = _facts(s, 3450)
    assert _check(facts, 3700)[2].ok
    _, _, result = _check(facts, 3701)
    assert not result.ok
    assert any("refund it replaces" in e and "₹37.00" in e for e in result.errors)
    assert result.checks["replaces_refund_paise"] == 3450
    assert result.checks["voucher_replacement_cap_paise"] == 3700


def test_the_owner_case_a_full_order_voucher_for_a_half_refund_is_refused(tenant):
    _, s = _settings(tenant)
    refund_cap = percent_of(ORDER, 50)
    facts = _facts(s, refund_cap)
    if replacement_cap_paise(facts) >= ORDER:
        pytest.skip("this pack's bonus already reaches the order total")
    assert not _check(facts, ORDER)[2].ok  # 2x the refund: never


def test_the_bound_never_lifts_the_voucher_limit_or_the_order_total(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    # A refund cap bigger than the voucher limit: the voucher limit still wins.
    big = _facts(s, s["voucher_max_paise"], total=10 * s["voucher_max_paise"])
    assert not _check(big, s["voucher_max_paise"] + 100)[2].ok
    # A refund cap equal to the order total: the order total still wins.
    full = _facts(s, ORDER)
    assert replacement_cap_paise(full) > ORDER
    assert _check(full, ORDER)[2].ok and not _check(full, ORDER + 1)[2].ok


def test_amount_range_tops_out_at_the_bound_in_single_paise(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    action = get_action("free_item_voucher")()
    rng = action.amount_range(_facts(s, 3450))
    assert (rng.min_paise, rng.max_paise, rng.step_paise) == (1000, 3700, 1)
    assert rng.replaces_refund_paise == 3450
    capped = action.amount_range(_facts(s, 3450, used=s["voucher_uplift_max_per_90d"]))
    assert capped.max_paise == 3450  # an equal-value switch stays possible
    vmax = s["voucher_max_paise"]
    big = action.amount_range(_facts(s, vmax, total=10 * vmax))
    assert big.max_paise == vmax


def test_amount_range_for_a_standalone_voucher_is_unchanged(tenant):
    _, s = _settings(tenant)
    rng = get_action("free_item_voucher")().amount_range(Facts(settings=s, order_total_paise=6950))
    assert (rng.max_paise, rng.step_paise, rng.replaces_refund_paise) == (6900, 100, None)


def test_no_range_when_the_bound_is_below_the_smallest_voucher(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=0)
    assert get_action("free_item_voucher")().amount_range(_facts(s, 999)) is None


# --- auto-approval ---------------------------------------------------------------------------


def test_an_uplifted_voucher_is_never_auto_approved(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    facts = _facts(s, 3450)
    action, at_refund, result = _check(facts, 3450)
    assert result.ok and not result.checks["voucher_uplifted"]
    assert action.can_auto_approve(at_refund, facts)  # under the auto cap, not a bonus
    _, uplifted, result = _check(facts, 3451)
    assert result.ok and result.checks["voucher_uplifted"]
    assert not action.can_auto_approve(uplifted, facts)  # always a person


def test_auto_approval_of_a_standalone_voucher_is_unchanged(tenant):
    _, s = _settings(tenant)
    facts = Facts(settings=s, order_total_paise=100_000)
    action = get_action("free_item_voucher")()
    cap = s["voucher_auto_approve_max_paise"]
    ok = action.Input(transaction_id=uuid.uuid4(), value_paise=cap, reason="x")
    over = action.Input(transaction_id=uuid.uuid4(), value_paise=cap + 100, reason="x")
    assert action.can_auto_approve(ok, facts) and not action.can_auto_approve(over, facts)


# --- the resolver's sizing (customer choice) -------------------------------------------------


def test_resolver_voucher_in_place_of_a_refund_is_bounded_in_whole_rupees(tenant):
    _, s = _settings(tenant, voucher_uplift_max_pct=10, voucher_percent=100)
    r = _voucher("o", ORDER, s, "x", refund_bound=_refund_bound(_facts(s, 3450)))
    assert r.params["value_paise"] == 3700  # Rs 37.95 rounded down to the rupee
    assert r.basis[-1] == {
        "code": "voucher_refund_bound",
        "params": {"refund_paise": 3450, "cap_paise": 3700},
    }


def test_resolver_without_a_refund_to_compare_keeps_todays_sizing(tenant):
    _, s = _settings(tenant, voucher_percent=100)
    plain = Facts(settings=s, order_total_paise=ORDER)
    assert _refund_bound(plain) is None
    r = _voucher("o", ORDER, s, "x", refund_bound=_refund_bound(plain))
    assert r.params["value_paise"] == min(ORDER, s["voucher_auto_approve_max_paise"])
    assert all(b["code"] != "voucher_refund_bound" for b in r.basis)


def test_resolver_bound_that_does_not_bind_changes_nothing(tenant):
    _, s = _settings(tenant, voucher_percent=100)
    facts = _facts(s, ORDER)  # refund cap = the whole order: the order total binds first
    r = _voucher("o", ORDER, s, "x", refund_bound=_refund_bound(facts))
    assert r.params["value_paise"] == min(ORDER, s["voucher_auto_approve_max_paise"])
    assert all(b["code"] != "voucher_refund_bound" for b in r.basis)


def test_facts_bound_is_immutable_and_explicit(tenant):
    _, s = _settings(tenant)
    plain = Facts(settings=s, order_total_paise=ORDER)
    bound = replace(plain, voucher_replaces_refund_paise=3450)
    assert (
        plain.voucher_replaces_refund_paise is None and bound.voucher_replaces_refund_paise == 3450
    )


# --- review follow-ups: one checks key, redaction, lock order ---------------------------------


def test_the_uplift_checks_key_is_one_shared_name_and_survives_audit_redaction(tenant):
    from app.actions.free_item_voucher import VOUCHER_UPLIFTED
    from app.core.audit import redact

    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    _, _, result = _check(_facts(s, 3450), 3500)
    assert result.checks[VOUCHER_UPLIFTED] is True
    payload = {"checks": dict(result.checks)}
    assert redact(payload) == payload  # nothing the bonus count reads is redacted


class _Stop(Exception):
    pass


@pytest.mark.parametrize(
    "action,decision,want",
    [
        ("free_item_voucher", "approved", ["case", "customer"]),
        ("free_item_voucher", "rejected", ["case"]),
        ("refund", "approved", ["case"]),
    ],
)
def test_approving_a_bounded_voucher_locks_case_then_customer(monkeypatch, action, decision, want):
    """Two cases of one customer must not both pass the per-customer bonus count: approving a
    voucher takes the customer lock after the case lock and before any check (as auto_decide)."""
    from app.engine import approvals

    order: list[str] = []
    proposal = type("P", (), {"id": uuid.uuid4(), "case_id": uuid.uuid4(), "action": action})()
    monkeypatch.setattr(approvals, "scoped_proposal", lambda *a: proposal)
    monkeypatch.setattr(approvals, "lock_case", lambda *a: order.append("case"))
    monkeypatch.setattr(approvals, "lock_customer_of_case", lambda *a: order.append("customer"))

    def stop(*a):
        raise _Stop

    monkeypatch.setattr(approvals, "_authority", stop)
    monkeypatch.setattr(approvals, "evaluate_proposal", stop)
    with pytest.raises(_Stop):
        ctx = type("Ctx", (), {"user_id": uuid.uuid4()})()
        approvals.decide(None, ctx, proposal.id, decision, None)
    assert order == want


# --- the base is the refund actually replaced, not the refund cap ------------------------------


def _total_for_cap(s, cap_paise):
    """An order total whose refund cap (refund_max_percent of it) is exactly `cap_paise`."""
    pct = s["refund_max_percent"]
    assert (cap_paise * 100) % pct == 0
    return cap_paise * 100 // pct


def _bound_with(monkeypatch, s, total, *, chain=None, offers=False, offered=None, used=0):
    from app.engine import voucher_bound

    monkeypatch.setattr(voucher_bound, "chain_refund_paise", lambda *a: chain)
    monkeypatch.setattr(voucher_bound, "rule_offers_refund", lambda *a: offers)
    monkeypatch.setattr(voucher_bound, "offered_refund_paise", lambda *a: offered)
    monkeypatch.setattr(voucher_bound, "uplifts_90d", lambda *a: used)
    facts = Facts(settings=s, order_total_paise=total, refundable_paise=total)
    return voucher_bound.bound_facts(
        None, facts, category="c", customer_id=uuid.uuid4(), after=uuid.uuid4(), order_id=None
    )


def test_a_rs_230_refund_under_a_rs_770_cap_allows_at_most_rs_264_at_15_percent(
    tenant, monkeypatch
):
    """The browser case: the voucher is measured against the Rs 230 refund being switched,
    not the Rs 770 the refund cap would allow, nor the Rs 300 voucher limit."""
    _, s = _settings(tenant, voucher_uplift_max_pct=15, voucher_max_paise=30000)
    facts = _bound_with(monkeypatch, s, _total_for_cap(s, 77000), chain=23000)
    assert facts.voucher_replaces_refund_paise == 23000
    assert replacement_cap_paise(facts) == 26400  # 26450 rounded down to Rs 264.00
    rng = get_action("free_item_voucher")().amount_range(facts)
    assert (rng.max_paise, rng.replaces_refund_paise) == (26400, 23000)
    assert not _check(facts, 26401)[2].ok and _check(facts, 26400)[2].ok


def test_a_refund_proposed_at_the_cap_keeps_the_cap_as_base(tenant, monkeypatch):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    total = _total_for_cap(s, 3450)
    facts = _bound_with(monkeypatch, s, total, chain=3450)
    assert facts.voucher_replaces_refund_paise == 3450
    assert replacement_cap_paise(facts) == 3700
    rng = get_action("free_item_voucher")().amount_range(facts)
    assert rng.max_paise == min(3700, total)  # the order total still applies on top


def test_a_replaced_refund_above_the_cap_is_measured_at_the_cap(tenant, monkeypatch):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    facts = _bound_with(monkeypatch, s, _total_for_cap(s, 3000), chain=5000)
    assert facts.voucher_replaces_refund_paise == 3000


def test_a_customer_choice_is_measured_against_the_refund_offered(tenant, monkeypatch):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    total = _total_for_cap(s, 77000)
    facts = _bound_with(monkeypatch, s, total, offers=True, offered=23000)
    assert facts.voucher_replaces_refund_paise == 23000
    assert replacement_cap_paise(facts) == 25300


def test_the_refund_cap_is_used_only_when_no_concrete_refund_exists(tenant, monkeypatch):
    _, s = _settings(tenant, voucher_uplift_max_pct=10)
    total = _total_for_cap(s, 3450)
    facts = _bound_with(monkeypatch, s, total, offers=True, offered=None)
    assert facts.voucher_replaces_refund_paise == 3450


def test_no_refund_anywhere_leaves_a_standalone_voucher(tenant, monkeypatch):
    _, s = _settings(tenant)
    facts = _bound_with(monkeypatch, s, ORDER, chain=None, offers=False)
    assert facts.voucher_replaces_refund_paise is None


def test_the_offered_refund_is_priced_like_the_resolvers_refund_option(tenant, monkeypatch):
    from app.core.verticals import RefundPercentOption, rule_options
    from app.engine import voucher_bound

    pack, s = _settings(tenant)
    choice = next(
        (
            (cat, o)
            for cat, rule in pack.remedies.items()
            for o in rule_options(rule)
            if isinstance(o, RefundPercentOption)
        ),
        None,
    )
    if choice is None:
        pytest.skip("this pack offers no percent refund")
    category, option = choice
    monkeypatch.setattr(voucher_bound, "tenant_pack", lambda session: pack)
    s = {**s, "refund_channel": "tenant_gateway"}
    facts = Facts(settings=s, order_total_paise=154000, refundable_paise=154000)
    pct = min(option.refund_percent, s["refund_max_percent"])
    want = percent_of(154000, pct)
    assert voucher_bound.offered_refund_paise(None, category, facts, None) == want
    tight = replace(facts, refundable_paise=1000)  # the refundable balance caps it, as a refund
    assert voucher_bound.offered_refund_paise(None, category, tight, None) == 1000
