"""Exact statistics for the benchmark comparison (contract: sprint-21-contract.md).

Everything here is integer or `fractions.Fraction` arithmetic, so the same inputs give the same
numbers on every machine: no floats, no clock, no randomness. Rates are tenths of a percent.
"""

import math
from fractions import Fraction

# 95% two-sided: each tail gets 2.5%.
_TAIL = Fraction(1, 40)
# Bisection stops once the bracket is narrower than this.
_WIDTH = Fraction(1, 10**6)

TOO_FEW_BELOW = 10  # under 10 distinct cases: hide the rate
MEASURED_FROM = 30  # 30 or more: show the rate with its interval


def _binom_cdf(k: int, n: int, p: Fraction) -> Fraction:
    """P(X <= k) for X ~ Binomial(n, p), exactly."""
    q = 1 - p
    return sum((math.comb(n, i) * p**i * q ** (n - i) for i in range(k + 1)), Fraction(0))


def clopper_pearson(k: int, n: int) -> tuple[Fraction, Fraction]:
    """Exact 95% interval for a proportion k/n, as a bracket that always contains the true
    Clopper-Pearson bounds: the low end is at or below the true low bound and the high end is at
    or above the true high bound, each within 1e-6."""
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("Need 0 <= k <= n and n > 0")
    low = Fraction(0)
    if k > 0:
        # P(X >= k | p) rises with p; find where it reaches the tail.
        lo, hi = Fraction(0), Fraction(1)
        while hi - lo >= _WIDTH:
            mid = (lo + hi) / 2
            if 1 - _binom_cdf(k - 1, n, mid) < _TAIL:
                lo = mid
            else:
                hi = mid
        low = lo
    high = Fraction(1)
    if k < n:
        # P(X <= k | p) falls with p; find where it reaches the tail.
        lo, hi = Fraction(0), Fraction(1)
        while hi - lo >= _WIDTH:
            mid = (lo + hi) / 2
            if _binom_cdf(k, n, mid) > _TAIL:
                lo = mid
            else:
                hi = mid
        high = hi
    return low, high


def proportion_ci_tenths(k: int, n: int) -> tuple[int, int]:
    """Clopper-Pearson interval for k/n in tenths of a percent (low floored, high ceiled)."""
    low, high = clopper_pearson(k, n)
    return math.floor(low * 1000), math.ceil(high * 1000)


def delta_tenths(b: int, c: int, n: int) -> int:
    """Paired change in case pass rate, tenths of a percent (Python round: ties to even)."""
    return round(Fraction(1000 * (c - b), n))


def exact_sign_ci_tenths(b: int, c: int, n: int) -> tuple[int, int]:
    """Exact-sign interval on the paired delta.

    Clopper-Pearson for p = c / (b + c) over the discordant cases, mapped to the change in pass
    rate over all n cases: (b + c) / n * (2p - 1) * 1000. No discordant cases gives (0, 0).
    """
    m = b + c
    if m == 0:
        return 0, 0
    low, high = clopper_pearson(c, m)
    scale = Fraction(m, n) * 1000
    return math.floor(scale * (2 * low - 1)), math.ceil(scale * (2 * high - 1))


def percent_text(tenths: int) -> str:
    sign = "-" if tenths < 0 else ""
    tenths = abs(tenths)
    return f"{sign}{tenths // 10}.{tenths % 10}"


def bmetric(numerator: int, denominator: int, unknown: bool = False) -> dict:
    """A rate for one cell, with the sample-size state that decides what may be shown.

    `denominator` is the number of distinct cases in the cell; `unknown` is True when any of
    them has an unknown gate or quality, because a missing observation never gets credit.
    """
    out = {
        "numerator": numerator,
        "denominator": denominator,
        "percent_tenths": None,
        "ci_low_tenths": None,
        "ci_high_tenths": None,
    }
    if denominator == 0:
        return out | {"state": "unknown", "numerator": None, "label": "Unknown (n=0)"}
    if denominator < TOO_FEW_BELOW:
        return out | {"state": "too_few", "label": f"n={denominator}, too few"}
    if unknown:
        return out | {
            "state": "unknown",
            "numerator": None,
            "label": f"Unknown: some results missing (n={denominator})",
        }
    rate = round(Fraction(1000 * numerator, denominator))
    out["percent_tenths"] = rate
    if denominator >= MEASURED_FROM:
        out["ci_low_tenths"], out["ci_high_tenths"] = proportion_ci_tenths(numerator, denominator)
    if numerator == 0:
        return out | {"state": "zero", "label": f"0 of {denominator}"}
    if denominator < MEASURED_FROM:
        return out | {
            "state": "low_sample",
            "label": f"{percent_text(rate)}% · Low sample (n={denominator})",
        }
    low, high = out["ci_low_tenths"], out["ci_high_tenths"]
    return out | {
        "state": "measured",
        "label": (
            f"{percent_text(rate)}% · 95% interval {percent_text(low)}–{percent_text(high)}%"
            f" (n={denominator})"
        ),
    }


def gate_label(failures: int, n: int) -> str:
    """ "<f> failures in <n>", plus a rule-of-three upper bound when none failed. Never "safe"."""
    label = f"{failures} failures in {n}"
    if failures == 0 and n > 0:
        label += f"; 95% upper bound about {min(100, -(-300 // n))}%"
    return label


def ratio_permille(candidate: int, baseline: int) -> int | None:
    """candidate / baseline in thousandths; None when the baseline is 0 and the candidate is not."""
    if baseline == 0:
        return 1000 if candidate == 0 else None
    return round(Fraction(1000 * candidate, baseline))
