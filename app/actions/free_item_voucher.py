import uuid

from pydantic import Field

from app.actions._pending import NotYetExecutable
from app.actions.base import (
    Action,
    ActionInput,
    AmountRange,
    Facts,
    Risk,
    ValidationResult,
    register_action,
)
from app.core.money import format_inr, uplift_cap_paise

MIN_VOUCHER_PAISE = 1000  # Rs 10: below this a voucher is not worth issuing, a person looks
VOUCHER_STEP_PAISE = 100  # whole rupees
# The checks key marking a voucher worth more than the refund it replaces. Approvals store the
# checks in their audit event, and app/engine/voucher_bound.py counts this key (one name only).
VOUCHER_UPLIFTED = "voucher_uplifted"


def replacement_cap_paise(facts: Facts) -> int | None:
    """The most a voucher may be when it replaces a refund, or None for a standalone voucher.

    The replaced refund plus voucher_uplift_max_pct, rounded down to a whole rupee but never
    below the refund (app/core/money.py `uplift_cap_paise`), while the customer has had
    fewer than voucher_uplift_max_per_90d such bonuses; after that, the refund itself. The
    replaced refund is the refund proposal switched from, or the refund offered alongside
    (app/engine/voucher_bound.py), never more than the order's refund cap. The order
    total and voucher_max_paise still apply on top (in `validate`). A pack stored before these
    settings existed lacks them: .get(..., 0) means no bonus, the safe side."""
    base = facts.voucher_replaces_refund_paise
    if base is None:
        return None
    s = facts.settings
    pct = s.get("voucher_uplift_max_pct", 0)
    if facts.voucher_uplifts_90d >= s.get("voucher_uplift_max_per_90d", 0):
        pct = 0
    return uplift_cap_paise(base, pct)


def is_uplifted(value_paise: int, facts: Facts) -> bool:
    """Worth more than the refund it replaces: never approved without a person."""
    base = facts.voucher_replaces_refund_paise
    return base is not None and value_paise > base


class VoucherInput(ActionInput):
    transaction_id: uuid.UUID
    value_paise: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)


@register_action
class FreeItemVoucher(NotYetExecutable, Action):
    """A voucher for a future order. May be auto-approved up to a tenant setting."""

    name = "free_item_voucher"
    risk = Risk.MEDIUM
    Input = VoucherInput
    amount_field = "value_paise"
    auto_approvable = True
    counts_as_grant = True
    bounded_by_refund = True

    def validate(self, ctx, inp: VoucherInput, facts: Facts) -> ValidationResult:
        cap = facts.settings["voucher_max_paise"]
        errors = [] if inp.value_paise <= cap else ["voucher exceeds the voucher limit"]
        checks: dict = {"value_paise": inp.value_paise, "voucher_max_paise": cap}
        total = facts.order_total_paise
        if total is None:  # fail closed: a voucher always belongs to an order we can read
            errors.append("order total unknown, so the voucher cannot be checked")
        else:
            checks["order_total_paise"] = total  # shown next to the value to the approver
            if inp.value_paise > total:
                errors.append("voucher exceeds what the customer paid for the order")
        if facts.vouchers_on_order:
            errors.append("this order already has a voucher")
        bound = replacement_cap_paise(facts)
        if bound is not None:  # in place of a refund: shown to the approver with the amount
            checks["replaces_refund_paise"] = facts.voucher_replaces_refund_paise
            checks["voucher_replacement_cap_paise"] = bound
            checks[VOUCHER_UPLIFTED] = is_uplifted(inp.value_paise, facts)
            checks["voucher_uplifts_90d"] = facts.voucher_uplifts_90d
            if inp.value_paise > bound:
                errors.append(
                    "voucher is worth more than the refund it replaces allows "
                    f"(at most {format_inr(bound)})"
                )
        return ValidationResult(ok=not errors, errors=errors, checks=checks)

    def can_auto_approve(self, inp: VoucherInput, facts: Facts) -> bool:
        if is_uplifted(inp.value_paise, facts):
            return False  # a bonus over the refund always waits for a person
        return inp.value_paise <= facts.settings["voucher_auto_approve_max_paise"]

    def amount_range(self, facts: Facts) -> AmountRange | None:
        if facts.order_total_paise is None:
            return None
        top = min(facts.settings["voucher_max_paise"], facts.order_total_paise)
        bound = replacement_cap_paise(facts)
        if bound is not None:
            # In place of a refund the steps are single paise: a Rs 34.50 refund must be
            # switchable to a Rs 34.50 voucher (the bound is a whole rupee or the refund itself).
            top = min(top, bound)
            if top < MIN_VOUCHER_PAISE:
                return None
            return AmountRange(
                MIN_VOUCHER_PAISE, top, 1, replaces_refund_paise=facts.voucher_replaces_refund_paise
            )
        top -= top % VOUCHER_STEP_PAISE
        if top < MIN_VOUCHER_PAISE:
            return None
        return AmountRange(MIN_VOUCHER_PAISE, top, VOUCHER_STEP_PAISE)
