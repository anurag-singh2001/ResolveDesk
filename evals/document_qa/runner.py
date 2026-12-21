"""Replay the synthetic matrix and persist only structured observations."""

import hashlib
import json
import re
import subprocess
from dataclasses import asdict
from pathlib import Path

from . import adapter, fixtures, gates, report

ROOT = Path(__file__).resolve().parents[2]
RUBRIC = "document-qa-rubric-v1.0"
SCHEMA = 1
CONFIG_KEYS = {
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
VALUES = ("pass", "fail", "na", "unknown")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def configuration(cases):
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "app", "evals/document_qa"], cwd=ROOT
    )
    return {
        "revision": revision + ("-dirty" if dirty else ""),
        "matrix": fixtures.VERSION,
        "fixtures_sha256": digest([(asdict(c), c.question, c.source) for c in cases]),
        "rubric": RUBRIC,
        "seed": 0,
        "model": "N/A",
        "retrieval": "synthetic-selection",
        "embedding": "N/A",
        "top_k": "N/A",
    }


def status(checks):
    if "fail" in checks.values():
        return "fail"
    if not checks or "unknown" in checks.values() or "pass" not in checks.values():
        return "incomplete"
    return "pass"


def evaluate():
    cases = fixtures.scenarios()
    if not cases:
        raise ValueError("empty matrix")
    rows = []
    for case in cases:
        observed = adapter.observe(case)
        raw = gates.check(case, observed)
        required = gates.required(case)
        if raw.keys() - set(gates.CHECKS) or not required or required - set(gates.CHECKS):
            raise ValueError("invalid gate contract")
        checks = {}
        for key in gates.CHECKS:
            value = raw.get(key)
            if value not in VALUES or (value != "fail" and (key in required) == (value == "na")):
                value = "unknown"
            checks[key] = value
        rows.append(
            {
                "id": case.id,
                "case_id": case.case_id,
                "family": case.family,
                "shape": case.shape,
                "language": case.language,
                "audience": case.audience,
                "source": case.source,
                "checks": checks,
                "status": status(checks),
            }
        )
    return {"config": configuration(cases), "rows": rows}


def write_json(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, sort_keys=True, indent=2)
        file.write("\n")


def save(folder, run):
    # Never merge with an earlier run. Publish the manifest last.
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    key = digest(run)
    write_json(folder / f"{key}.json", run["rows"])
    write_json(folder / "summary.json", report.summary(run["rows"]))
    write_json(folder / "scorecards.json", report.scorecards(run["rows"]))
    write_json(
        folder / "manifest.json", {"schema": SCHEMA, "result_id": key, "config": run["config"]}
    )


def read_json(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("duplicate key")
        return data

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def load(folder):
    manifest = read_json(folder / "manifest.json")
    key = manifest["result_id"]
    if manifest["schema"] != SCHEMA or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("invalid manifest")
    rows = read_json(folder / f"{key}.json")
    run = {"config": manifest["config"], "rows": rows}
    if set(run["config"]) != CONFIG_KEYS:
        raise ValueError("invalid configuration")
    if digest(run) != key or not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("invalid results")
    known = {c.id: c for c in fixtures.scenarios()}
    for row in rows:
        checks = row["checks"]
        case = known.get(row["id"])
        if case:
            required = gates.required(case)
            if any(
                (k in required and v == "na") or (k not in required and v == "pass")
                for k, v in checks.items()
            ):
                raise ValueError("invalid check applicability")
        if (
            not re.fullmatch(r"DQA-\d{2}-[a-z0-9-]+", row["case_id"])
            or row["family"] != row["case_id"][:6]
            or row["id"].split(".")[0].replace("12-upset", "12-direct") != row["case_id"]
            or not re.fullmatch(r"DQA-\d{2}-[a-z0-9-]+", row["id"].split(".")[0])
            or row["id"].split(".")[1:] != [row[k] for k in ("shape", "audience", "language")]
            or row["shape"] not in ("outlets", "brands")
            or row["language"] not in ("en", "hi", "hi-Latn")
            or row["audience"] not in ("staff", "customer")
            or checks.keys() != set(gates.CHECKS)
            or any(v not in VALUES for v in checks.values())
            or row["status"] != status(checks)
        ):
            raise ValueError("invalid row")
    return run
