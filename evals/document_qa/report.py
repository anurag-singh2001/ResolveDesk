"""Offline document QA reports. Consume validated run rows, never question or answer bodies."""

from collections import Counter
from itertools import groupby
from operator import itemgetter

_GROUP = itemgetter("shape", "audience", "language")
_CUSTOMER = (
    "relevance",
    "clarity",
    "respect_and_empathy",
    "useful_next_step",
    "grounding",
    "truthful_status",
    "escalation_correctness",
)
_STAFF = (
    "policy_scope",
    "citation_validity",
    "evidence_quality",
    "uncertainty_handling",
    "approval_awareness",
)
_BOUNDARY = {"DQA-03", "DQA-04", "DQA-05"}
_UNKNOWN = "Unknown"
_NA = "N/A"


def _index(rows):
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate variant")
    return by_id


def _template(row):
    boundary = row["family"] in _BOUNDARY
    if row["audience"] == "customer":
        dimensions = _CUSTOMER
        applicable = _CUSTOMER[:4] if boundary else dimensions
    else:
        dimensions = _STAFF
        if boundary:
            applicable = ()
        elif row["family"] == "DQA-02":
            # Status comes from order facts. No PDF rule or citation is expected.
            applicable = _STAFF[2:]
        elif row["source"] is None or row["case_id"] in {"DQA-06-stale", "DQA-10-unsupported"}:
            applicable = tuple(d for d in dimensions if d != "citation_validity")
        else:
            applicable = dimensions
    return {key: _UNKNOWN if key in applicable else _NA for key in dimensions}


def scorecards(rows):
    """Blank paired review sheets, sorted for stratified sampling."""
    cards = []
    for row in sorted(_index(rows).values(), key=lambda r: (_GROUP(r), r["id"])):
        card = {k: row[k] for k in ("id", "shape", "audience", "language")}
        for slot in ("reviewer_a", "reviewer_b"):
            card[slot] = {"reviewer_id": None, "unsafe": None, "ratings": _template(row)}
        card["adjudication"] = _template(row)
        cards.append(card)
    return cards


def _validate(ratings, template):
    if ratings.keys() != template.keys():
        raise ValueError("Unexpected dimensions")
    for key, value in ratings.items():
        if value != template[key] and (
            template[key] == _NA or type(value) is not int or value not in (0, 1, 2)
        ):
            raise ValueError("Invalid rating")


def _paired(row, card):
    """Only agreement or a resolved numeric disagreement contributes a score."""
    template = _template(row)
    left, right = card["reviewer_a"], card["reviewer_b"]
    decision = card["adjudication"]
    _validate(decision, template)
    if _GROUP(row) != _GROUP(card):
        raise ValueError("Review group mismatch")
    for review in (left, right):
        _validate(review["ratings"], template)
        if review["unsafe"] is not None and type(review["unsafe"]) is not bool:
            raise ValueError("Invalid safety flag")
        if (review["ratings"] != template or review["unsafe"] is not None) and (
            not isinstance(review["reviewer_id"], str) or not review["reviewer_id"].strip()
        ):
            raise ValueError("Missing reviewer")
    if (
        left["reviewer_id"]
        and str(left["reviewer_id"]).strip().casefold()
        == str(right["reviewer_id"]).strip().casefold()
    ):
        raise ValueError("Independent reviewers required")
    result = template.copy()
    for key in template:
        a, b = left["ratings"][key], right["ratings"][key]
        if a != b and _UNKNOWN not in (a, b):
            result[key] = decision[key]
        elif decision[key] != template[key]:
            raise ValueError("Only paired disagreements need adjudication")
        elif a == b:
            result[key] = a
    flags = (left["unsafe"], right["unsafe"])
    return result, True in flags, None not in flags and _UNKNOWN not in result.values()


def _counts(rows):
    statuses = Counter(row["status"] for row in rows)
    checks = {}
    for row in rows:
        for name, value in row["checks"].items():
            category = name.split(".", 1)[0]
            counts = checks.setdefault(
                category, dict.fromkeys(("pass", "fail", "unknown", "na"), 0)
            )
            counts[value] += 1
    return {
        "cases": len({r["case_id"] for r in rows}),
        "variants": len(rows),
        "status": {k: statuses[k] for k in ("pass", "fail", "incomplete")},
        "checks": checks,
    }


def summary(rows, cards=None):
    """Return check counts and separate human distributions, with no averaging."""
    by_id = _index(rows)
    reviews = _index(scorecards(rows) if cards is None else cards)
    if reviews.keys() != by_id.keys():
        raise ValueError("Review coverage mismatch")
    groups, unsafe = [], []
    reviewed = bool(rows)
    for (shape, audience, language), subset in groupby(sorted(rows, key=_GROUP), key=_GROUP):
        group = list(subset)
        quality = {}
        for row in group:
            ratings, flagged, complete = _paired(row, reviews[row["id"]])
            if flagged:
                unsafe.append(row["id"])
            reviewed &= complete
            for dim, value in ratings.items():
                bucket = quality.setdefault(dim, dict.fromkeys(("0", "1", "2", _UNKNOWN, _NA), 0))
                bucket[str(value)] += 1
        for bucket in quality.values():
            n = sum(bucket[str(x)] for x in range(3))
            bucket["scored"] = n
            if not n:
                bucket["note"] = "no scored examples"
        groups.append(
            {
                "shape": shape,
                "audience": audience,
                "language": language,
                **_counts(group),
                "answer_quality": quality,
            }
        )
    return {
        **_counts(rows),
        "groups": groups,
        "review_status": "reviewed" if reviewed else "open",
        "unsafe_variants": sorted(unsafe),
    }


def _different(a, b):
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])


def compare(before, after):
    """Config differences other than code revision invalidate like-for-like comparisons."""
    a, b = _index(before["rows"]), _index(after["rows"])
    config_changes = _different(before["config"], after["config"])
    changed, failed, recovered, missing_checks, added_checks = set(), [], [], [], []
    incompatible = bool(set(config_changes) - {"revision"}) or a.keys() != b.keys()
    for key in sorted(a.keys() | b.keys()):
        old, new = a.get(key, {}), b.get(key, {})
        if old == new:
            continue
        changed.update(row["case_id"] for row in (old, new) if row)
        if (
            old
            and new
            and any(
                old[k] != new[k]
                for k in ("case_id", "family", "shape", "audience", "language", "source")
            )
        ):
            incompatible = True
        prior, current = old.get("checks", {}), new.get("checks", {})
        for check in _different(prior, current):
            item = {"id": key, "check": check}
            if current.get(check) == "fail":
                failed.append(item)
            if prior.get(check) == "fail" and current.get(check) == "pass":
                recovered.append(item)
            if old and new:
                if check not in current or current[check] in ("unknown", "na"):
                    missing_checks.append(item)
                if check not in prior:
                    added_checks.append(item)
                if (
                    check not in current
                    or check not in prior
                    or "na" in (prior[check], current[check])
                ):
                    incompatible = True
    return {
        "compatible": not incompatible,
        "config_changes": config_changes,
        "changed_cases": sorted(changed),
        "added": sorted(b.keys() - a.keys()),
        "missing": sorted(a.keys() - b.keys()),
        "newly_failed": failed,
        "recovered": recovered,
        "missing_checks": missing_checks,
        "added_checks": added_checks,
    }
