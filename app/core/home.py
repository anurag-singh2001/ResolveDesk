"""HQ home (S23.H1-H3): the pure rules behind GET /home, kept apart from SQL so they are
unit-tested without a database. Integer maths only: counts, tenths and paise, never floats.

- rank_needs: one urgency order for approvals, campaign approvals, signals and privacy requests.
- baseline_days / median_tenths / compare: "yesterday beside the usual level", where the usual
  level is the median of the same weekday over the previous four weeks.
- late_threshold_minutes: the existing late-tier rule (the first tier that earns a remedy).
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.core.eval_results import MIN_SAMPLE

BASELINE_WEEKS = 4
TOO_FEW = "Too few to judge"
GROUP_BY_VALUES = ("brand", "location")
DEFAULT_GROUP_BY = "location"
DEFAULT_DUE_SOON_DAYS = 7
MAX_DUE_SOON_DAYS = 90  # sanity bound on the setting, like the privacy target itself
# Within the same deadline, the order kinds are listed in: a person's money decision first.
# Case categories that are questions, not complaints: "Complaints" leaves them out. A generic
# category every pack lists, never a tenant name.
NOT_COMPLAINTS = ("status_question",)
# "Fix this week" shows only a signal opened within this many days; an older one is no longer
# this week's news (owner answer, 25 December 2026).
FIX_WINDOW_DAYS = 7
KIND_ORDER = {"privacy_request": 0, "campaign_approval": 1, "approval": 2, "signal": 3}


# --- "Needs you now" ranking ---------------------------------------------------------------


@dataclass(frozen=True)
class NeedsKey:
    """What ranking needs to know about one item. `due_at` is the item's own deadline: the
    privacy target date, a campaign proposal's expiry, or an approval's decision SLA. Signals
    have none. `weight` breaks ties among undated items (a signal's drop in basis points)."""

    kind: str
    id: str
    since: datetime
    due_at: datetime | None = None
    weight: int = 0


def rank_needs[T](items: Iterable[T], key: Callable[[T], NeedsKey]) -> list[T]:
    """Most urgent first: anything with a deadline, nearest (or most overdue) deadline first;
    then undated items, largest weight first. Ties: oldest first, then kind, then id, so the
    order is stable for the same data."""

    def sort_key(item: T):
        k = key(item)
        dated = k.due_at is not None
        # Dated and undated items never tie on the first element, so the second one compares
        # datetimes with datetimes and weights with weights only.
        return (
            0 if dated else 1,
            k.due_at if dated else -k.weight,
            k.since,
            KIND_ORDER.get(k.kind, 9),
            k.id,
        )

    return sorted(items, key=sort_key)


# --- Yesterday beside the usual level ------------------------------------------------------


def baseline_days(day: date, weeks: int = BASELINE_WEEKS) -> list[date]:
    """The same weekday in each of the `weeks` weeks before `day`, newest first."""
    return [day - timedelta(days=7 * k) for k in range(1, weeks + 1)]


def median_tenths(values: Sequence[int]) -> int | None:
    """Median in tenths (an even count averages the middle two: 3 and 4 -> 35). None if empty."""
    if not values:
        return None
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2:
        return s[mid] * 10
    return (s[mid - 1] + s[mid]) * 5


def _round_div(num: int, den: int) -> int:
    """num / den rounded half away from zero, integers only (den > 0)."""
    q = (abs(num) * 2 + den) // (2 * den)
    return q if num >= 0 else -q


def format_tenths(tenths: int) -> str:
    """35 -> "3.5", 40 -> "4", -125 -> "-12.5"."""
    sign = "-" if tenths < 0 else ""
    whole, frac = divmod(abs(tenths), 10)
    return f"{sign}{whole}" if frac == 0 else f"{sign}{whole}.{frac}"


def history_complete(base: Sequence[date], first_day: date | None) -> bool:
    """True only when every baseline day is on or after the first day with data. A week before
    the group (or channel) had any orders is unknown, not zero, so it must never pull the median
    down (rule 7): with any such week the comparison says "too few to judge"."""
    return first_day is not None and all(d >= first_day for d in base)


def compare(
    actual: int, baseline: Sequence[int], baseline_orders: int, complete: bool = True
) -> dict[str, Any]:
    """Yesterday's count against the median of the baseline days.

    The count itself is always shown by the caller. Only this comparison says "too few to
    judge": when the baseline days together had fewer than MIN_SAMPLE orders, or when some of
    them fall before the data's history began (`complete` False). A small or new outlet still
    sees what happened, but no "up 50%" from a handful of orders or from weeks with no data."""
    usual = median_tenths(baseline)
    if not complete or baseline_orders < MIN_SAMPLE or usual is None:
        return {
            "state": "low_sample",
            "usual_tenths": None,
            "change_percent_tenths": None,
            "direction": None,
            "label": TOO_FEW,
        }
    diff = actual * 10 - usual
    direction = "up" if diff > 0 else "down" if diff < 0 else "same"
    if usual == 0:
        # From a usual level of zero any change is unbounded: say so in words, not as a percent.
        change = None
        label = "Same as usual (none)" if diff == 0 else "Usually none"
    else:
        change = _round_div(diff * 1000, usual)  # tenths of a percent
        label = (
            "Same as usual"
            if diff == 0
            else f"{'+' if change > 0 else ''}{format_tenths(change)}% vs usual "
            f"{format_tenths(usual)}"
        )
    return {
        "state": "measured",
        "usual_tenths": usual,
        "change_percent_tenths": change,
        "direction": direction,
        "label": label,
    }


# --- Settings read by the home page --------------------------------------------------------


def group_by_setting(settings: Mapping[str, Any]) -> str:
    """`home_group_by` from the pack (kitchen: brand, coffee chain: location). A pack loaded
    before the setting existed, or a bad value, falls back to per-location rows."""
    value = settings.get("home_group_by")
    return value if value in GROUP_BY_VALUES else DEFAULT_GROUP_BY


def due_soon_days(settings: Mapping[str, Any]) -> int:
    """`privacy_due_soon_days`: a privacy request this many days or fewer from its target date
    (or past it) is listed under "Needs you now". A bool or bad value means the default."""
    days = settings.get("privacy_due_soon_days")
    ok = isinstance(days, int) and not isinstance(days, bool) and 0 <= days <= MAX_DUE_SOON_DAYS
    return days if ok else DEFAULT_DUE_SOON_DAYS


def late_threshold_minutes(tiers: Sequence[Mapping[str, Any]], on: date) -> int:
    """Minutes late from which an order counts as late on the home page: the lowest
    `min_minutes_late` among the late tiers in force on `on` that earn a remedy (anything but
    an apology). This is the existing rule the resolver applies, so the home page and the
    remedy never disagree on what "late" means. With no remedy tier in force, any delay
    (one minute or more past the promised time) counts."""

    def in_force(t: Mapping[str, Any]) -> bool:
        start, end = t.get("effective_from"), t.get("effective_to")
        return (start is None or date.fromisoformat(start) <= on) and (
            end is None or on < date.fromisoformat(end)
        )

    minutes = [
        int(t["min_minutes_late"])
        for t in tiers or ()
        if in_force(t) and t.get("remedy") != "apology"
    ]
    return max(1, min(minutes)) if minutes else 1
