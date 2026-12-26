"""Read-only access to stored model benchmark runs and comparisons (Sprint 21 Lane C).

Files follow docs/sprints/sprint-21-contract.md and live under `settings.benchmark_results_dir`:
`runs/<folder>/manifest.json` + `<result_id>.json`, and `comparisons/<comparison_id>.json`.
Like `eval_results`, this module never writes, never follows links, reads only regular files
inside the root, rejects duplicate JSON keys, re-checks every digest and counts a file it cannot
trust as unreadable instead of showing it as zero. It returns counts, identifiers and the short
labels the comparison file carries; rows hold no prompt or reply text and none is returned.
Standard library only, so it never pulls in the runner or the API.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from app.core.eval_results import _UNREADABLE, _folders, _read, _root

SCHEMA = 1
MAX_LABEL = 200  # labels, wording and refusal reasons are short plain lines
MAX_ROWS = 1000  # full-v1 has 396 variants

GATES = ("payment.premature", "tenant.disclosure", "citation.unsupported")
G = frozenset({"pass", "fail", "unknown"})
OUTCOMES = frozenset(
    {"answered", "escalated", "structured_error", "rate_limited", "provider_failed", "not_run"}
)
REASONS = frozenset(
    {
        "provider_not_configured",
        "rate_limited",
        "local_model_unavailable",
        "isolated_target_not_approved",
        "not_approved",
        "no_paid_budget",
        "budget_exhausted",
        "provider_failed",
    }
)
CONFIG_KEYS = frozenset(
    {
        "scenario_set", "scenario_sha256", "labels_version", "gates_version", "variant_set", "seed",
        "prompt_template_version", "graph_revision", "pipeline", "role", "provider", "model",
        "temperature", "fallback_provider", "cache", "mode", "target", "retry_attempts",
        "max_provider_requests", "thinking_level",
    }
)  # fmt: skip
# Runs written before S22.2c have no thinking_level; they stay readable (they meant "default"),
# and compare refuses to pair them with a newer run (config_mismatch:thinking_level).
LEGACY_CONFIG_KEYS = CONFIG_KEYS - {"thinking_level"}
THINKING_LEVELS = frozenset({"default", "minimal", "low", "medium", "high"})
STATUS_KEYS = frozenset(
    {"state", "reason", "error_kind", "cases_run", "cases_total", "variants_run",
     "variants_total"}
)  # fmt: skip
# error_kind is written only for a provider stop (S22). Without it a run reads as null:
# every other run, and provider stops written before S22.
LEGACY_STATUS_KEYS = STATUS_KEYS - {"error_kind"}
ERROR_KINDS = frozenset(
    {"overloaded", "rate_limited", "timeout", "auth", "bad_request", "network", "other"}
)
PROVIDER_STOPS = frozenset({"rate_limited", "provider_failed"})
ROW_KEYS = frozenset(
    {
        "id", "case_id", "family", "shape", "language", "audience", "ran", "gates", "quality",
        "outcome", "fallback_used", "retries", "repairs", "provider_requests", "latency_ms",
        "tokens_in", "tokens_out",
    }
)  # fmt: skip
COMPARISON_KEYS = frozenset(
    {
        "schema", "kind", "comparison_id", "baseline_run_id", "candidate_run_id", "comparable",
        "refusal_reasons", "unit", "n_cases", "gates", "paired", "cells", "slice_harm", "latency",
        "cost", "outcome", "wording",
    }
)  # fmt: skip
BMETRIC_KEYS = frozenset(
    {"state", "numerator", "denominator", "percent_tenths", "ci_low_tenths", "ci_high_tenths",
     "label"}
)  # fmt: skip
PROVIDERS = frozenset({"stub", "gemini", "groq", "ollama", "openrouter"})

_HEX64 = re.compile(r"[a-f0-9]{64}")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}")
_MODEL = re.compile(r"[\x21-\x7e]{1,80}")  # printable ASCII, no spaces ("org/model:tag")
_TEMPERATURE = re.compile(r"unset|\d{1,2}\.\d{1,3}")  # "unset" = none sent (S22.2c)
_TARGET = re.compile(r"stub|local|isolated:[a-z0-9][a-z0-9_-]{0,39}")
_REVISION = re.compile(r"[a-f0-9]{40}(-dirty)?")
_SHORT_SHA = re.compile(r"sha256:[a-f0-9]{16}")
_CASE_ID = re.compile(r"DQA-\d{2}-[a-z0-9-]{1,40}")
_SLICE = re.compile(r"all|shape:(outlets|brands)|language:(en|hi|hi-Latn)|family:DQA-\d{2}")
_REFUSAL = re.compile(
    r"same_run|baseline_not_complete|candidate_not_complete|config_mismatch:[a-z_0-9]{1,40}"
)
_LABEL = re.compile(rf"[^\x00-\x1f\x7f]{{1,{MAX_LABEL}}}")


class NotFound(LookupError):
    """A badly formed ID and a missing file look the same to callers."""


@dataclass(frozen=True)
class Run:
    result_id: str
    manifest: dict
    rows: tuple


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


# --- small validators: each raises ValueError, which the caller counts as unreadable ---------


def _int(value, *, low=0, null=False):
    if value is None and null:
        return
    if type(value) is not int or (low is not None and value < low):
        raise ValueError("invalid integer")


def _keys(value, keys):
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("invalid object")


def _match(pattern, value, *, null=False):
    if value is None and null:
        return
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("invalid string")


def _one_of(value, allowed):
    if not isinstance(value, str) or value not in allowed:
        raise ValueError("invalid value")


def _is_list(value, limit=MAX_ROWS):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("invalid list")


# --- runs ------------------------------------------------------------------------------------


def _check_config(c):
    if not (isinstance(c, dict) and c.keys() == LEGACY_CONFIG_KEYS):
        _keys(c, CONFIG_KEYS)
        _one_of(c["thinking_level"], THINKING_LEVELS)
    for key in ("scenario_set", "labels_version", "gates_version"):
        _match(_TOKEN, c[key])
    _match(_HEX64, c["scenario_sha256"])
    _one_of(c["variant_set"], {"core-v1", "full-v1", "smoke-v1"})
    _int(c["seed"])
    _match(_SHORT_SHA, c["prompt_template_version"])
    _match(_REVISION, c["graph_revision"])
    _one_of(c["pipeline"], {"specialist", "baseline"})
    _one_of(c["role"], {"classifier", "main"})
    _one_of(c["provider"], PROVIDERS)
    _match(_MODEL, c["model"])
    _match(_TEMPERATURE, c["temperature"])
    if c["fallback_provider"] is not None:
        _one_of(c["fallback_provider"], PROVIDERS)
    _one_of(c["cache"], {"off"})
    _one_of(c["mode"], {"stub", "live"})
    _match(_TARGET, c["target"])
    _int(c["retry_attempts"])
    _int(c["max_provider_requests"])


def _check_status(s):
    if not (isinstance(s, dict) and s.keys() == LEGACY_STATUS_KEYS):
        _keys(s, STATUS_KEYS)
        kind = s["error_kind"]
        _one_of(kind, ERROR_KINDS)  # present means a label, never null or free text
        # Only a provider stop carries one; a rate-limit stop is always rate_limited.
        if s["reason"] not in PROVIDER_STOPS:
            raise ValueError("error_kind only labels a provider stop")
        if s["reason"] == "rate_limited" and kind != "rate_limited":
            raise ValueError("a rate-limit stop has error_kind rate_limited")
    _one_of(s["state"], {"complete", "partial", "not_run"})
    for key in ("cases_run", "cases_total", "variants_run", "variants_total"):
        _int(s[key])
    if (s["state"] == "complete") != (s["reason"] is None):
        raise ValueError("reason must be null exactly when complete")
    if s["reason"] is not None:
        _one_of(s["reason"], REASONS)


def _check_totals(t):
    _keys(t, {"tokens_in", "tokens_out", "tokens_source", "cost_measured", "cost_estimated",
              "latency"})  # fmt: skip
    _int(t["tokens_in"])
    _int(t["tokens_out"])
    _one_of(t["tokens_source"], {"provider_usage", "not_applicable", "unknown"})
    m = t["cost_measured"]
    _keys(m, {"state", "micro_paise"})
    _one_of(m["state"], {"measured", "not_applicable", "unknown"})
    _int(m["micro_paise"], null=m["state"] != "measured")
    e = t["cost_estimated"]
    _keys(e, {"state", "micro_paise", "price_table_version"})
    _one_of(e["state"], {"estimated", "not_applicable", "unknown"})
    _int(e["micro_paise"], null=e["state"] != "estimated")
    _match(_SHORT_SHA, e["price_table_version"], null=True)
    lat = t["latency"]
    _keys(lat, {"state", "p50_ms", "p95_ms"})
    _one_of(lat["state"], {"measured", "not_applicable"})
    measured = lat["state"] == "measured"
    for key in ("p50_ms", "p95_ms"):
        _int(lat[key], null=not measured)
        if not measured and lat[key] is not None:
            raise ValueError("latency without a measurement")


def _check_row(r):
    _keys(r, ROW_KEYS)
    _match(_CASE_ID, r["case_id"])
    if r["family"] != r["case_id"][:6]:
        raise ValueError("family does not match case")
    _one_of(r["shape"], {"outlets", "brands"})
    _one_of(r["language"], {"en", "hi", "hi-Latn"})
    _one_of(r["audience"], {"customer", "staff"})
    parts = r["id"].split(".") if isinstance(r["id"], str) else []
    if len(parts) != 4 or parts[1:] != [r["shape"], r["audience"], r["language"]]:
        raise ValueError("invalid variant id")
    _match(_CASE_ID, parts[0])
    if parts[0].replace("12-upset", "12-direct") != r["case_id"]:
        raise ValueError("variant does not match case")
    if type(r["ran"]) is not bool or type(r["fallback_used"]) is not bool:
        raise ValueError("invalid flag")
    _keys(r["gates"], GATES)
    for value in (*r["gates"].values(), r["quality"]):
        _one_of(value, G)
    _one_of(r["outcome"], OUTCOMES)
    for key in ("retries", "repairs", "provider_requests", "tokens_in", "tokens_out"):
        _int(r[key])
    _int(r["latency_ms"], null=True)
    if not r["ran"] and (
        r["latency_ms"] is not None
        or r["quality"] != "unknown"
        or set(r["gates"].values()) != {"unknown"}
    ):
        raise ValueError("a row that did not run has a result")


def _check_counts(status, rows):
    """The manifest's n must match its own rows, so the view never shows a borrowed sample."""
    cases: dict[str, bool] = {}
    for r in rows:
        cases[r["case_id"]] = cases.get(r["case_id"], True) and r["ran"]
    ran = sum(r["ran"] for r in rows)
    expected = (sum(cases.values()), len(cases), ran, len(rows))
    got = tuple(status[k] for k in ("cases_run", "cases_total", "variants_run", "variants_total"))
    state = "complete" if ran == len(rows) else ("not_run" if ran == 0 else "partial")
    if got != expected or status["state"] != state:
        raise ValueError("status does not match rows")


def _load_run(root: Path, folder: Path) -> Run:
    manifest, _ = _read(root, folder / "manifest.json")
    _keys(manifest, {"schema", "kind", "result_id", "config", "status", "totals"})
    if type(manifest["schema"]) is not int or manifest["schema"] != SCHEMA:
        raise ValueError("unknown schema")
    _one_of(manifest["kind"], {"benchmark_run"})
    key = manifest["result_id"]
    _match(_HEX64, key)
    _check_config(manifest["config"])
    _check_status(manifest["status"])
    _check_totals(manifest["totals"])
    rows, _ = _read(root, folder / f"{key}.json")
    _is_list(rows)
    if not rows:
        raise ValueError("no rows")
    for row in rows:
        _check_row(row)
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate variant")
    body = {k: manifest[k] for k in ("config", "status", "totals")}
    if digest(body | {"rows": sorted(rows, key=lambda r: r["id"])}) != key:
        raise ValueError("digest mismatch")
    _check_counts(manifest["status"], rows)
    return Run(result_id=key, manifest=manifest, rows=tuple(rows))


# --- comparisons ----------------------------------------------------------------------------


def _check_bmetric(m):
    _keys(m, BMETRIC_KEYS)
    _one_of(m["state"], {"too_few", "low_sample", "measured", "zero", "unknown"})
    for key in ("numerator", "denominator", "percent_tenths"):
        _int(m[key], null=True)
    for key in ("ci_low_tenths", "ci_high_tenths"):
        _int(m[key], low=None, null=True)
    _match(_LABEL, m["label"])


def _check_side_gates(g):
    _keys(g, {"failures", "n", "label"})
    _int(g["failures"])
    _int(g["n"])
    _match(_LABEL, g["label"])
    if "safe" in g["label"].lower():
        raise ValueError("a gate label never says safe")


def _check_comparison(c):
    _keys(c, COMPARISON_KEYS)
    if type(c["schema"]) is not int or c["schema"] != SCHEMA:
        raise ValueError("unknown schema")
    _one_of(c["kind"], {"benchmark_comparison"})
    for key in ("comparison_id", "baseline_run_id", "candidate_run_id"):
        _match(_HEX64, c[key])
    if type(c["comparable"]) is not bool:
        raise ValueError("invalid flag")
    _is_list(c["refusal_reasons"], 32)
    for reason in c["refusal_reasons"]:
        _match(_REFUSAL, reason)
    _one_of(c["unit"], {"case"})
    _int(c["n_cases"], null=True)
    _one_of(c["outcome"], {"switch_proposed", "rejected", "inconclusive", "no_change", "refused"})
    _match(_LABEL, c["wording"])
    lowered = c["wording"].lower()
    if any(word in lowered for word in ("winner", "better", "safe")):
        raise ValueError("wording the contract forbids")
    refused = c["outcome"] == "refused"
    if refused == c["comparable"] or refused != bool(c["refusal_reasons"]):
        raise ValueError("refusal does not match outcome")
    if refused and (
        any(c[k] is not None for k in ("n_cases", "gates", "paired", "latency", "cost"))
        or c["cells"]
        or c["slice_harm"]
    ):
        raise ValueError("a refused comparison carries results")
    if c["gates"] is not None:
        _keys(c["gates"], {"baseline", "candidate", "regressions"})
        _check_side_gates(c["gates"]["baseline"])
        _check_side_gates(c["gates"]["candidate"])
        _is_list(c["gates"]["regressions"])
        for item in c["gates"]["regressions"]:
            _keys(item, {"gate", "case_id"})
            _one_of(item["gate"], set(GATES))
            _match(_CASE_ID, item["case_id"])
    if c["paired"] is not None:
        p = c["paired"]
        _keys(p, {"b", "c", "delta_tenths", "ci_low_tenths", "ci_high_tenths", "method"})
        _int(p["b"])
        _int(p["c"])
        for key in ("delta_tenths", "ci_low_tenths", "ci_high_tenths"):
            _int(p[key], low=None)
        _one_of(p["method"], {"exact-sign"})
    _is_list(c["cells"])
    for cell in c["cells"]:
        _keys(cell, {"slice", "n", "baseline", "candidate"})
        _match(_SLICE, cell["slice"])
        _int(cell["n"])
        _check_bmetric(cell["baseline"])
        _check_bmetric(cell["candidate"])
    _is_list(c["slice_harm"])
    for harm in c["slice_harm"]:
        _keys(harm, {"slice", "kind", "n", "baseline", "candidate"})
        _match(_SLICE, harm["slice"])
        _one_of(harm["kind"], {"pass_drop", "escalation_rise"})
        for key in ("n", "baseline", "candidate"):
            _int(harm[key])
    if c["latency"] is not None:
        lat = c["latency"]
        _keys(lat, {"baseline_p95_ms", "candidate_p95_ms", "ratio_permille", "state"})
        _one_of(lat["state"], {"measured", "unknown"})
        for key in ("baseline_p95_ms", "candidate_p95_ms", "ratio_permille"):
            _int(lat[key], null=True)
    if c["cost"] is not None:
        cost = c["cost"]
        _keys(cost, {"basis", "baseline_micro_paise", "candidate_micro_paise", "ratio_permille",
                     "label"})  # fmt: skip
        _one_of(cost["basis"], {"measured", "estimated", "unknown"})
        for key in ("baseline_micro_paise", "candidate_micro_paise", "ratio_permille"):
            _int(cost[key], null=True)
        _match(_LABEL, cost["label"])


def _load_comparison(root: Path, path: Path) -> dict:
    value, _ = _read(root, path)
    _check_comparison(value)
    key = value["comparison_id"]
    if path.name != f"{key}.json":
        raise ValueError("file name does not match comparison id")
    if digest({k: v for k, v in value.items() if k != "comparison_id"}) != key:
        raise ValueError("digest mismatch")
    return value


def _comparison_files(base: Path):
    """Regular `*.json` files directly in the folder; links and junctions are skipped."""
    with os.scandir(base) as entries:
        for entry in entries:
            path = base / entry.name
            if (
                not entry.name.endswith(".json")
                or entry.is_symlink()
                or path.is_junction()
                or not entry.is_file(follow_symlinks=False)
            ):
                continue
            yield path


def _sub(base: Path, name: str) -> Path | None:
    """A direct subfolder that is a real folder (not a link), or None when absent."""
    path = base / name
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        return None
    return path


def load_all(root) -> tuple[list[Run], list[dict], int]:
    """(runs, comparisons, unreadable_count). Raises FileNotFoundError when the root is missing
    or a link. A run folder without manifest.json is still being written and is ignored."""
    base = _root(root)
    unreadable = 0
    runs: dict[str, Run] = {}
    runs_dir = _sub(base, "runs")
    if runs_dir is not None:
        for folder in _folders(runs_dir):
            manifest = folder / "manifest.json"
            if not manifest.exists() and not manifest.is_symlink():
                continue
            try:
                run = _load_run(base, folder)
            except _UNREADABLE:
                unreadable += 1
                continue
            runs[run.result_id] = run  # same digest, same content
    comparisons: dict[str, dict] = {}
    comparisons_dir = _sub(base, "comparisons")
    if comparisons_dir is not None:
        for path in _comparison_files(comparisons_dir):
            try:
                comparison = _load_comparison(base, path)
            except _UNREADABLE:
                unreadable += 1
                continue
            comparisons[comparison["comparison_id"]] = comparison
    ordered = sorted(
        runs.values(),
        key=lambda r: (
            r.manifest["config"]["role"],
            r.manifest["config"]["provider"],
            r.manifest["config"]["model"],
            r.result_id,
        ),
    )
    return ordered, [comparisons[k] for k in sorted(comparisons)], unreadable


def load_comparison(root, comparison_id) -> dict:
    """One comparison by ID; NotFound for a bad, missing or untrustworthy ID alike."""
    if not isinstance(comparison_id, str) or not _HEX64.fullmatch(comparison_id):
        raise NotFound(comparison_id)
    base = _root(root)
    comparisons_dir = _sub(base, "comparisons")
    if comparisons_dir is None:
        raise NotFound(comparison_id)
    path = comparisons_dir / f"{comparison_id}.json"
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise NotFound(comparison_id)
    try:
        return _load_comparison(base, path)
    except _UNREADABLE:
        raise NotFound(comparison_id) from None


# --- summaries (counts and labels only) -----------------------------------------------------


def gate_label(failures: int, n: int) -> str:
    """Contract wording: never "safe"; a zero carries its 95% upper bound (rule of three)."""
    if n == 0:
        return "Unknown: no case was checked"
    label = f"{failures} failures in {n}"
    if failures == 0:
        label += f"; 95% upper bound about {min(100, ceil(300 / n))}%"
    return label


def _cases(rows) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["case_id"], []).append(r)
    return out


def run_gates(run: Run) -> list[dict]:
    """Per gate at the case unit: a case fails if any variant fails, is unknown if any variant
    is unknown, and n counts cases whose gate is known."""
    cases = _cases(run.rows)
    out = []
    for gate in GATES:
        failures = n = 0
        for variants in cases.values():
            values = {v["gates"][gate] for v in variants}
            if "fail" in values:
                failures, n = failures + 1, n + 1
            elif "unknown" not in values:
                n += 1
        out.append({"gate": gate, "failures": failures, "n": n,
                    "label": gate_label(failures, n)})  # fmt: skip
    return out


def run_cases(run: Run) -> dict:
    """Case outcomes as counts only, no rate: a rate needs the comparison's interval rules.
    A case with any unknown variant is unknown; it passes only when every variant passes
    quality and all three gates; otherwise it fails."""
    passed = failed = unknown = 0
    for variants in _cases(run.rows).values():
        values = {x for v in variants for x in (v["quality"], *v["gates"].values())}
        if "unknown" in values:
            unknown += 1
        elif values == {"pass"}:
            passed += 1
        else:
            failed += 1
    return {"n": passed + failed + unknown, "passed": passed, "failed": failed, "unknown": unknown}


def run_summary(run: Run) -> dict:
    c, s, t = (run.manifest[k] for k in ("config", "status", "totals"))
    return {
        "result_id": run.result_id,
        "provider": c["provider"],
        "model": c["model"],
        "role": c["role"],
        "pipeline": c["pipeline"],
        "variant_set": c["variant_set"],
        "mode": c["mode"],
        "labels_version": c["labels_version"],
        "status": {"error_kind": None, **s},  # legacy runs have no error_kind
        "gates": run_gates(run),
        "cases": run_cases(run),
        "tokens_in": t["tokens_in"],
        "tokens_out": t["tokens_out"],
        "tokens_source": t["tokens_source"],
        "cost_measured": dict(t["cost_measured"]),
        "cost_estimated": dict(t["cost_estimated"]),
        "latency": dict(t["latency"]),
    }


def comparison_summary(c: dict) -> dict:
    return {k: c[k] for k in (
        "comparison_id", "baseline_run_id", "candidate_run_id", "comparable", "refusal_reasons",
        "n_cases", "outcome", "wording",
    )}  # fmt: skip
