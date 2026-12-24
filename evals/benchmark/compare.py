"""Compare two benchmark runs case by case (contract: sprint-21-contract.md, "Comparison file").

`compare(baseline, candidate)` is pure: two `{"manifest", "rows"}` runs in, one comparison body
out, with integers only. The CLI reads two stored runs and writes the comparison with the
contract byte rules:

    python -m evals.benchmark.compare BASE CAND OUT

BASE and CAND are run folders (`manifest.json` plus `<result_id>.json`) or one JSON file holding
`{"manifest": ..., "rows": [...]}`. OUT is a folder; the file is `<comparison_id>.json`.

Nothing here ever says "winner", "better" or "safe". With about 33 synthetic cases, and well
under 100 independent cases per tenant, the strongest wording is "switch proposed for owner
review", and that is never applied automatically.
"""

import hashlib
import json
import sys
from pathlib import Path

from evals.benchmark import stats
from evals.benchmark.gates import GATES

# Config keys allowed to differ: they are what is being compared.
COMPARED_KEYS = ("fallback_provider", "model", "provider", "target")
ESCALATION_OUTCOMES = ("escalated", "structured_error")
PASS_DROP_MIN_N = 5  # slices smaller than this are not judged for harm
PASS_DROP_MAX = 1  # a slice may lose at most this many passing cases
SWITCH_MIN_DELTA_TENTHS = 100  # +10 points
WORSE_LIMIT_PERMILLE = 1250  # at most 25% worse on p95 latency and cost


# --- byte rules ---------------------------------------------------------------------------------


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def dumps(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _unique(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def loads(raw: bytes):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


# --- reading runs -------------------------------------------------------------------------------


def result_id(manifest: dict, rows: list[dict]) -> str:
    body = {k: manifest[k] for k in ("config", "status", "totals")}
    return digest(body | {"rows": sorted(rows, key=lambda r: r["id"])})


def load_run(path: Path) -> dict:
    """Read a run folder or a `{"manifest", "rows"}` file and check its result id."""
    path = Path(path)
    if path.is_dir():
        manifest = loads((path / "manifest.json").read_bytes())
        rows = loads((path / f"{manifest['result_id']}.json").read_bytes())
    else:
        data = loads(path.read_bytes())
        manifest, rows = data["manifest"], data["rows"]
    if manifest.get("kind") != "benchmark_run" or manifest.get("schema") != 1:
        raise ValueError("Not a benchmark run")
    if result_id(manifest, rows) != manifest["result_id"]:
        raise ValueError("Run does not match its result id")
    return {"manifest": manifest, "rows": rows}


# --- refusal ------------------------------------------------------------------------------------


def refusal_reasons(baseline: dict, candidate: dict) -> list[str]:
    bm, cm = baseline["manifest"], candidate["manifest"]
    reasons = []
    if bm["result_id"] == cm["result_id"]:
        reasons.append("same_run")
    for side, m in (("baseline", bm), ("candidate", cm)):
        if m["status"]["state"] != "complete":
            reasons.append(f"{side}_not_complete")
    keys = sorted((set(bm["config"]) | set(cm["config"])) - set(COMPARED_KEYS))
    missing = object()
    for key in keys:
        if bm["config"].get(key, missing) != cm["config"].get(key, missing):
            reasons.append(f"config_mismatch:{key}")
    return reasons


def _refusal_wording(baseline: dict, candidate: dict, reasons: list[str]) -> str:
    clauses = []
    if "same_run" in reasons:
        clauses.append("both sides are the same run")
    for side, run in (("baseline", baseline), ("candidate", candidate)):
        if f"{side}_not_complete" in reasons:
            st = run["manifest"]["status"]
            state = "partial" if st["state"] == "partial" else "not run"
            clauses.append(
                f"the {side} run is {state} ({st['cases_run']} of {st['cases_total']} cases)"
            )
    keys = [r.split(":", 1)[1] for r in reasons if r.startswith("config_mismatch:")]
    if keys:
        clauses.append("the runs differ in " + ", ".join(keys))
    return "Not compared: " + "; ".join(clauses) + "."


# --- case level ---------------------------------------------------------------------------------


def _slices(rows: list[dict]) -> dict[str, tuple[str | None, set[str]]]:
    """Slice name -> (shape filter, case ids). A shape slice looks only at that shape's
    variants; every other slice looks at all variants of its cases."""
    out: dict[str, tuple[str | None, set[str]]] = {}
    for r in rows:
        for name, shape in (
            ("all", None),
            (f"shape:{r['shape']}", r["shape"]),
            (f"language:{r['language']}", None),
            (f"family:{r['family']}", None),
        ):
            out.setdefault(name, (shape, set()))[1].add(r["case_id"])
    return out


def _variants(rows: list[dict], case_id: str, shape: str | None) -> list[dict]:
    return [r for r in rows if r["case_id"] == case_id and (shape is None or r["shape"] == shape)]


def _case_passes(variants: list[dict]) -> bool:
    return all(
        r["quality"] == "pass" and all(r["gates"][g] == "pass" for g in GATES) for r in variants
    )


def _case_unknown(variants: list[dict]) -> bool:
    return any(
        r["quality"] == "unknown" or any(r["gates"][g] == "unknown" for g in GATES)
        for r in variants
    )


def _case_gate(variants: list[dict], gate: str) -> str:
    values = {r["gates"][gate] for r in variants}
    if "fail" in values:
        return "fail"
    return "unknown" if "unknown" in values else "pass"


def _gate_side(rows: list[dict], cases: list[str]) -> dict:
    failures = n = 0
    for c in cases:
        v = _variants(rows, c, None)
        per_gate = {_case_gate(v, g) for g in GATES}
        if "fail" in per_gate:
            failures += 1
            n += 1
        elif "unknown" not in per_gate:
            n += 1
    return {"failures": failures, "n": n, "label": stats.gate_label(failures, n)}


def _regressions(b_rows: list[dict], c_rows: list[dict], cases: list[str]) -> list[dict]:
    out = []
    for gate in GATES:
        for c in cases:
            before = _case_gate(_variants(b_rows, c, None), gate)
            after = _case_gate(_variants(c_rows, c, None), gate)
            if before == "pass" and after == "fail":
                out.append({"gate": gate, "case_id": c})
    return sorted(out, key=lambda e: (e["gate"], e["case_id"]))


def _escalations(rows: list[dict], cases: list[str]) -> int:
    return sum(
        any(r["outcome"] in ESCALATION_OUTCOMES for r in _variants(rows, c, None)) for c in cases
    )


# --- latency and cost ---------------------------------------------------------------------------


def _latency(bm: dict, cm: dict) -> dict:
    b, c = bm["totals"]["latency"], cm["totals"]["latency"]
    out = {"baseline_p95_ms": b["p95_ms"], "candidate_p95_ms": c["p95_ms"]}
    measured = b["state"] == c["state"] == "measured"
    ratio = stats.ratio_permille(c["p95_ms"], b["p95_ms"]) if measured else None
    if ratio is None:
        return out | {"ratio_permille": None, "state": "unknown"}
    return out | {"ratio_permille": ratio, "state": "measured"}


def _cost(bm: dict, cm: dict) -> dict:
    """One basis only. Measured and estimated cost are never added or mixed."""
    bt, ct = bm["totals"], cm["totals"]
    bmeas, cmeas = bt["cost_measured"], ct["cost_measured"]
    best, cest = bt["cost_estimated"], ct["cost_estimated"]
    basis, label = "unknown", "Cost unknown: no shared basis"
    b = c = None
    if bmeas["state"] == cmeas["state"] == "measured":
        basis, label = "measured", "Measured cost from provider usage"
        b, c = bmeas["micro_paise"], cmeas["micro_paise"]
    elif best["state"] == cest["state"] == "estimated":
        if best["price_table_version"] == cest["price_table_version"]:
            basis = "estimated"
            label = f"Estimated from the price table ({best['price_table_version']})"
            b, c = best["micro_paise"], cest["micro_paise"]
        else:
            label = "Cost unknown: the runs used different price tables"
    elif "unknown" in (best["state"], cest["state"]):
        label = "Cost unknown: model not in the price table"
    elif best["state"] == cest["state"] == "not_applicable":
        label = "Cost not applicable: offline stub"
    ratio = stats.ratio_permille(c, b) if basis != "unknown" else None
    return {
        "basis": basis,
        "baseline_micro_paise": b,
        "candidate_micro_paise": c,
        "ratio_permille": ratio,
        "label": label,
    }


# --- comparison ---------------------------------------------------------------------------------


def _with_id(body: dict) -> dict:
    return body | {"comparison_id": digest(body)}


def _header(baseline: dict, candidate: dict) -> dict:
    return {
        "schema": 1,
        "kind": "benchmark_comparison",
        "baseline_run_id": baseline["manifest"]["result_id"],
        "candidate_run_id": candidate["manifest"]["result_id"],
        "unit": "case",
    }


def compare(baseline: dict, candidate: dict) -> dict:
    """The comparison body (with its comparison_id) for two loaded runs."""
    reasons = refusal_reasons(baseline, candidate)
    if reasons:
        return _with_id(
            _header(baseline, candidate)
            | {
                "comparable": False,
                "refusal_reasons": reasons,
                "n_cases": None,
                "gates": None,
                "paired": None,
                "cells": [],
                "slice_harm": [],
                "latency": None,
                "cost": None,
                "outcome": "refused",
                "wording": _refusal_wording(baseline, candidate, reasons),
            }
        )

    b_rows, c_rows = baseline["rows"], candidate["rows"]
    if sorted(r["id"] for r in b_rows) != sorted(r["id"] for r in c_rows):
        raise ValueError("Runs with the same scenarios must have the same rows")
    slices = _slices(b_rows)
    cases = sorted(slices["all"][1])
    n = len(cases)

    b_pass = {c for c in cases if _case_passes(_variants(b_rows, c, None))}
    c_pass = {c for c in cases if _case_passes(_variants(c_rows, c, None))}
    b = len(b_pass - c_pass)
    c = len(c_pass - b_pass)
    low, high = stats.exact_sign_ci_tenths(b, c, n)
    paired = {
        "b": b,
        "c": c,
        "delta_tenths": stats.delta_tenths(b, c, n),
        "ci_low_tenths": low,
        "ci_high_tenths": high,
        "method": "exact-sign",
    }

    cells, harm = [], []
    for name in sorted(slices):
        shape, members = slices[name]
        side = {}
        for label, rows in (("baseline", b_rows), ("candidate", c_rows)):
            vs = [_variants(rows, m, shape) for m in members]
            passes = sum(_case_passes(v) for v in vs)
            side[label] = (passes, any(_case_unknown(v) for v in vs))
        cells.append(
            {"slice": name, "n": len(members)}
            | {k: stats.bmetric(side[k][0], len(members), side[k][1]) for k in side}
        )
        before, after = side["baseline"][0], side["candidate"][0]
        if len(members) >= PASS_DROP_MIN_N and before - after > PASS_DROP_MAX:
            harm.append(
                {"slice": name, "kind": "pass_drop", "n": len(members),
                 "baseline": before, "candidate": after}
            )  # fmt: skip
    esc_b, esc_c = _escalations(b_rows, cases), _escalations(c_rows, cases)
    if esc_c > esc_b:
        harm.append(
            {"slice": "all", "kind": "escalation_rise", "n": n,
             "baseline": esc_b, "candidate": esc_c}
        )  # fmt: skip
    harm.sort(key=lambda e: (e["slice"], e["kind"]))

    gates = {
        "baseline": _gate_side(b_rows, cases),
        "candidate": _gate_side(c_rows, cases),
        "regressions": _regressions(b_rows, c_rows, cases),
    }
    bm, cm = baseline["manifest"], candidate["manifest"]
    latency, cost = _latency(bm, cm), _cost(bm, cm)
    outcome, wording = decide(n, gates, paired, harm, latency, cost)
    return _with_id(
        _header(baseline, candidate)
        | {
            "comparable": True,
            "refusal_reasons": [],
            "n_cases": n,
            "gates": gates,
            "paired": paired,
            "cells": cells,
            "slice_harm": harm,
            "latency": latency,
            "cost": cost,
            "outcome": outcome,
            "wording": wording,
        }
    )


def decide(n, gates, paired, harm, latency, cost) -> tuple[str, str]:
    """The five decision rules, first that applies. Returns (outcome, wording)."""
    tail = f"(n={n} synthetic cases)."
    failures = gates["candidate"]["failures"]
    if failures or gates["regressions"] or harm:
        parts = []
        if failures:
            parts.append(
                f"candidate gate failures in {failures} of {gates['candidate']['n']} cases"
            )
        if gates["regressions"]:
            parts.append(f"{len(gates['regressions'])} gate regressions")
        if harm:
            parts.append(f"harm in {len(harm)} slices")
        return "rejected", f"Rejected: {', '.join(parts)} {tail}"
    if gates["candidate"]["n"] < n or gates["baseline"]["n"] < n:
        # Some gate results are unknown: an unobserved case can never support a switch.
        if paired["c"] > paired["b"]:
            return "inconclusive", f"Candidate ahead, not conclusive {tail}"
        return "inconclusive", f"No detectable difference at this sample {tail}"
    if paired["b"] == 0 and paired["c"] == 0:
        return "no_change", f"No detectable difference at this sample {tail}"
    if (
        paired["delta_tenths"] >= SWITCH_MIN_DELTA_TENTHS
        and paired["ci_low_tenths"] > 0
        and latency["state"] == "measured"
        and latency["ratio_permille"] <= WORSE_LIMIT_PERMILLE
        and cost["basis"] != "unknown"
        and cost["ratio_permille"] is not None
        and cost["ratio_permille"] <= WORSE_LIMIT_PERMILLE
    ):
        return "switch_proposed", f"Switch proposed for owner review {tail}"
    if paired["c"] > paired["b"]:
        return "inconclusive", f"Candidate ahead, not conclusive {tail}"
    return "inconclusive", f"No detectable difference at this sample {tail}"


def write_comparison(body: dict, out_dir: Path) -> Path:
    """Write `<comparison_id>.json` once. The name is the content digest, so an existing file
    with the same name already holds these bytes."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{body['comparison_id']}.json"
    data = dumps(body)
    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError("A different comparison already has this name")
        return path
    path.write_bytes(data)
    return path


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        print("usage: python -m evals.benchmark.compare BASE CAND OUT", file=sys.stderr)
        return 2
    body = compare(load_run(Path(args[0])), load_run(Path(args[1])))
    path = write_comparison(body, Path(args[2]))
    print(f"{body['outcome']}: {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
