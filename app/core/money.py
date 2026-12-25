"""Money is integer paise (hard rule 3). Helpers never accept or return floats."""

PAISE_PER_RUPEE = 100


def require_paise(value: object, *, allow_zero: bool = True) -> int:
    """The value itself if it is an int amount of paise; raises otherwise (bool/float rejected)."""
    if type(value) is not int:
        raise TypeError(f"money must be integer paise, got {type(value).__name__}")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"invalid amount: {value} paise")
    return value


def percent_of(amount_paise: int, percent: int) -> int:
    """floor(amount * percent / 100) in integer arithmetic: never rounds a refund up."""
    require_paise(amount_paise)
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("percent must be an integer from 0 to 100")
    return amount_paise * percent // 100


def plus_percent(amount_paise: int, percent: int) -> int:
    """floor(amount * (100 + percent) / 100) in integer arithmetic: an amount plus a small
    bonus, never rounded up (a voucher in place of a refund, owner decision 2026-12-24)."""
    require_paise(amount_paise)
    if type(percent) is not int or percent < 0:
        raise ValueError("percent must be a non-negative integer")
    return amount_paise * (100 + percent) // 100


def uplift_cap_paise(amount_paise: int, percent: int) -> int:
    """The most a voucher in place of a refund of `amount_paise` may be: the refund plus
    `percent`, rounded DOWN to a whole rupee, but never below the refund itself (owner
    decision 2026-12-25). Rs 230 at 15% -> 26450 -> Rs 264.00; Rs 10.50 at 1% -> 1060 ->
    1000 -> the refund, 1050. Integer arithmetic only; the one place this bound is computed."""
    uplifted = plus_percent(amount_paise, percent)
    return max(amount_paise, uplifted - uplifted % PAISE_PER_RUPEE)


def format_inr(amount_paise: int) -> str:
    """₹1,234.50 style, Indian digit grouping (12,34,567.00)."""
    require_paise(amount_paise)
    rupees, paise = divmod(amount_paise, PAISE_PER_RUPEE)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    return f"₹{digits}.{paise:02d}"


def share_tenths(part_paise: int, whole_paise: int) -> int | None:
    """part / whole in tenths of a percent, rounded half up with integer maths only.

    None when the whole is zero: "no revenue" must never read as 0%. 23 means 2.3%.
    """
    require_paise(part_paise)
    require_paise(whole_paise)
    if whole_paise == 0:
        return None
    return (part_paise * 2000 + whole_paise) // (2 * whole_paise)


def format_tenths_percent(tenths: int) -> str:
    """23 -> "2.3%", from integer tenths of a percent (no float formatting)."""
    if type(tenths) is not int or tenths < 0:
        raise ValueError("tenths must be a non-negative integer")
    return f"{tenths // 10}.{tenths % 10}%"
