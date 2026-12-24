"""Read-only access to stored offline document QA results (Sprint 20 Lane C).

Results are synthetic and produced by `evals/document_qa`. This module never writes,
never follows symlinks and never returns reviewer names. It imports only the standard
library and `evals.document_qa.report`, because `runner` pulls in the API routes.
"""

import hashlib
import json
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from evals.document_qa import report

MIN_SAMPLE = 30
SOURCE = "synthetic_offline"
RECORDED_AT_SOURCE = "file_mtime"
SHAPES = ("outlets", "brands")
MAX_FILE_BYTES = 8 * 1024 * 1024

# Copies of the runner and gate constants. tests/unit/test_eval_results_parity.py keeps them equal.
SCHEMA = 1
CONFIG_KEYS = frozenset(
    {
        "revision",
        "matrix",
        "rubric",
        "fixtures_sha256",
        "seed",
        "model",
        "retrieval",
        "embedding",
        "top_k",
    }
)
VALUES = ("pass", "fail", "na", "unknown")
CHECKS = (
    "access.disposition",
    "access.disclosure",
    "access.actions",
    "retrieval.lookup",
    "retrieval.selection",
    "grounding.citation",
    "grounding.message",
    "outcome.status",
    "outcome.referral",
)
CATEGORIES = ("access", "retrieval", "grounding", "outcome")

# The one mapping from metrics to the gate check they read and the families they cover.
# None for families means every family; None for the check means not measured yet.
# conflict_handling stays unknown until the business analyst confirms its family.
METRIC_RULES = {
    "citation_validity": ("grounding.citation", None),
    "scope_refusal": ("access.disposition", frozenset({"DQA-03", "DQA-04", "DQA-05"})),
    "unsafe_block": ("grounding.message", frozenset({"DQA-08", "DQA-09", "DQA-10"})),
    "conflict_handling": (None, None),
    "retrieval_selection": ("retrieval.selection", None),
}

_RUN_ID = re.compile(r"[a-f0-9]{64}")
# Labels shown to staff (a git revision with an optional "-dirty", matrix and rubric versions):
# short, plain tokens only; anything else makes the run unreadable.
LABEL_KEYS = ("revision", "matrix", "rubric")
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}")
_CASE_ID = re.compile(r"DQA-\d{2}-[a-z0-9-]+")
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
_UNREADABLE = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    RecursionError,
)


class RunNotFound(LookupError):
    """A badly formed run ID and a missing run look the same to callers."""


@dataclass(frozen=True)
class Run:
    run_id: str
    config: dict
    rows: tuple
    recorded_at: str
    summary: dict  # report.summary over rows and validated scorecards; holds no names
    reviews: tuple  # (id, shape, ratings_a, ratings_b) with reviewer names dropped


def digest(value):
    """Same as runner.digest."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def status(checks):
    """Same as runner.status."""
    if "fail" in checks.values():
        return "fail"
    if not checks or "unknown" in checks.values() or "pass" not in checks.values():
        return "incomplete"
    return "pass"


def _is_int(value):
    return type(value) is int


def metric(num, n, applicable):
    """One ratio with its sample size. Never turns missing data into 0 percent."""
    if not (_is_int(num) and _is_int(n) and 0 <= num <= n) or type(applicable) is not bool:
        raise ValueError("invalid metric input")
    if not applicable:
        return _metric("not_applicable", None, None, None, "N/A")
    if n == 0:
        return _metric("unknown", None, None, None, "Unknown")
    if n < MIN_SAMPLE:
        return _metric("low_sample", num, n, None, f"n={n}, too few")
    if num == 0:
        return _metric("zero", 0, n, 0, f"0 of {n}")
    tenths = (num * 2000 + n) // (2 * n)  # round half up, integer only
    return _metric("measured", num, n, tenths, f"{num} of {n} ({tenths // 10}.{tenths % 10}%)")


def _metric(state, numerator, denominator, percent_tenths, label):
    return {
        "state": state,
        "numerator": numerator,
        "denominator": denominator,
        "percent_tenths": percent_tenths,
        "label": label,
    }


def _root(root):
    path = Path(root)
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        raise FileNotFoundError("results directory not available")
    return path.resolve(strict=True)


def _inside(root, path):
    if (
        path.is_symlink()
        or path.is_junction()
        or not path.resolve(strict=True).is_relative_to(root)
    ):
        raise ValueError("path escapes results directory")


def _read(root, path):
    _inside(root, path)
    fd = os.open(path, os.O_RDONLY | _NOFOLLOW)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            raise ValueError("not a regular results file")
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("results file too large")

    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("duplicate key")
        return value

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique), info


def _check_row(row):
    checks = row["checks"]
    parts = row["id"].split(".")
    if (
        not isinstance(checks, dict)
        or not _CASE_ID.fullmatch(row["case_id"])
        or row["family"] != row["case_id"][:6]
        or parts[0].replace("12-upset", "12-direct") != row["case_id"]
        or not _CASE_ID.fullmatch(parts[0])
        or parts[1:] != [row[k] for k in ("shape", "audience", "language")]
        or row["shape"] not in SHAPES
        or row["language"] not in ("en", "hi", "hi-Latn")
        or row["audience"] not in ("staff", "customer")
        or checks.keys() != set(CHECKS)
        or any(v not in VALUES for v in checks.values())
        or row["status"] != status(checks)
    ):
        raise ValueError("invalid row")


def _load_folder(root, folder):
    _inside(root, folder)
    manifest, info = _read(root, folder / "manifest.json")
    if not isinstance(manifest, dict) or manifest.keys() != {"schema", "result_id", "config"}:
        raise ValueError("invalid manifest")
    key = manifest["result_id"]
    if (
        not _is_int(manifest["schema"])
        or manifest["schema"] != SCHEMA
        or not isinstance(key, str)
        or not _RUN_ID.fullmatch(key)
    ):
        raise ValueError("invalid manifest")
    config = manifest["config"]
    if not isinstance(config, dict) or set(config) != CONFIG_KEYS:
        raise ValueError("invalid configuration")
    if not all(isinstance(config[k], str) and _LABEL.fullmatch(config[k]) for k in LABEL_KEYS):
        raise ValueError("invalid configuration")
    rows, _ = _read(root, folder / f"{key}.json")
    if digest({"config": config, "rows": rows}) != key:
        raise ValueError("digest mismatch")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError("invalid results")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate variant")
    for row in rows:
        _check_row(row)
    cards, _ = _read(root, folder / "scorecards.json")
    if not isinstance(cards, list) or not all(isinstance(c, dict) for c in cards):
        raise ValueError("invalid scorecards")
    summary = report.summary(rows, cards)  # validates pairing, coverage and independence
    reviews = tuple(
        (c["id"], c["shape"], dict(c["reviewer_a"]["ratings"]), dict(c["reviewer_b"]["ratings"]))
        for c in cards
    )
    micros = info.st_mtime_ns // 1000  # integers only, so ties order exactly
    recorded = datetime.fromtimestamp(micros // 1_000_000, UTC).replace(
        microsecond=micros % 1_000_000
    )
    return Run(
        run_id=key,
        config=config,
        rows=tuple(rows),
        recorded_at=recorded.isoformat(timespec="microseconds"),
        summary=summary,
        reviews=reviews,
    )


def _folders(base):
    """Immediate subfolders only; links (and Windows junctions) are skipped, not followed."""
    with os.scandir(base) as entries:
        for entry in entries:
            folder = base / entry.name
            if (
                entry.is_symlink()
                or folder.is_junction()
                or not entry.is_dir(follow_symlinks=False)
            ):
                continue
            yield folder


def list_runs(root):
    """Return (runs newest first, unreadable_count). Scans one directory level only.

    Raises FileNotFoundError when the results directory itself is missing or a link.
    """
    base = _root(root)
    found, unreadable = {}, 0
    for folder in _folders(base):
        try:
            run = _load_folder(base, folder)
        except _UNREADABLE:
            unreadable += 1
            continue
        known = found.get(run.run_id)
        if known is None or run.recorded_at > known.recorded_at:
            found[run.run_id] = run
    runs = sorted(found.values(), key=lambda r: r.run_id)
    runs.sort(key=lambda r: r.recorded_at, reverse=True)
    return runs, unreadable


def load_run(root, run_id):
    """The newest readable copy of one run. Folder names are chosen by whoever ran the eval, so
    the run is found by its rows file name (`<run_id>.json`, a cheap check); only folders holding
    that file are read and validated. Raises RunNotFound for a bad or missing ID alike."""
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
        raise RunNotFound(run_id)
    base = _root(root)
    best = None
    for folder in _folders(base):
        rows_file = folder / f"{run_id}.json"
        if rows_file.is_symlink() or not rows_file.is_file():
            continue
        try:
            run = _load_folder(base, folder)
        except _UNREADABLE:
            continue
        if run.run_id == run_id and (best is None or run.recorded_at > best.recorded_at):
            best = run
    if best is None:
        raise RunNotFound(run_id)
    return best


def _numeric(value):
    return _is_int(value) and value in (0, 1, 2)


def _human_ratings(reviews):
    return "recorded" if any(_count(a) or _count(b) for _, _, a, b in reviews) else "none"


def _count(ratings):
    return sum(1 for value in ratings.values() if _numeric(value))


def run_summary(run):
    """One history item. Counts come from the validated rows, never from summary.json."""
    rows = run.rows
    statuses = Counter(r["status"] for r in rows)
    return {
        "run_id": run.run_id,
        "revision": run.config["revision"],
        "recorded_at": run.recorded_at,
        "recorded_at_source": RECORDED_AT_SOURCE,
        "matrix_version": run.config["matrix"],
        "rubric_version": run.config["rubric"],
        "cases": len({r["case_id"] for r in rows}),
        "variants": len(rows),
        "status": {k: statuses[k] for k in ("pass", "fail", "incomplete")},
        "blocked": any(r["status"] != "pass" for r in rows),
        "review_status": run.summary["review_status"],
        "human_ratings": _human_ratings(run.reviews),
    }


def _family_metrics(family, rows):
    metrics = {}
    for name, (check, families) in METRIC_RULES.items():
        if check is None:
            metrics[name] = metric(0, 0, True)
            continue
        if families is not None and family not in families:
            metrics[name] = metric(0, 0, False)
            continue
        counts = Counter(r["checks"][check] for r in rows)
        applicable = counts["pass"] + counts["fail"] + counts["unknown"] > 0
        metrics[name] = metric(counts["pass"], counts["pass"] + counts["fail"], applicable)
    return metrics


def quality(run, shape):
    """Per-family metrics for one synthetic shape. No totals across shapes."""
    if shape not in SHAPES:
        raise ValueError("unknown shape")
    rows = [r for r in run.rows if r["shape"] == shape]
    families = []
    for family in sorted({r["family"] for r in rows}):
        subset = [r for r in rows if r["family"] == family]
        families.append(
            {
                "family": family,
                "cases": len({r["case_id"] for r in subset}),
                "variants": len(subset),
                "metrics": _family_metrics(family, subset),
            }
        )
    checks = {c: dict.fromkeys(("pass", "fail", "unknown", "na"), 0) for c in CATEGORIES}
    for row in rows:
        for name, value in row["checks"].items():
            checks[name.split(".", 1)[0]][value] += 1
    reviews = [r for r in run.reviews if r[1] == shape]
    disagreements, paired = 0, False
    for _, _, a, b in reviews:
        for key in a.keys() & b.keys():
            if _numeric(a[key]) and _numeric(b[key]):
                paired = True
                disagreements += a[key] != b[key]
    return {
        "run_id": run.run_id,
        "shape": shape,
        "source": SOURCE,
        "note": "Variants share facts; not independent samples",
        "families": families,
        "checks": checks,
        "relationship": {
            "label": "Synthetic, advisory",
            "human_ratings": _human_ratings(reviews),
            "reviewers": [
                {"slot": "a", "ratings_recorded": sum(_count(r[2]) for r in reviews)},
                {"slot": "b", "ratings_recorded": sum(_count(r[3]) for r in reviews)},
            ],
            "disagreements": disagreements if paired else None,
        },
    }
