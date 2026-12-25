"""Benchmark run files: byte rules, config, status, totals and the writer (sprint-21-contract.md).

Every file is `json.dumps(sort_keys, indent=2, ensure_ascii=False) + "\\n"` written as UTF-8
bytes, so newlines are `\\n` on every OS (the Sprint 18 writer gives CRLF on Windows). No
timestamps, hosts, user names or absolute paths. The rows file is written first and
`manifest.json` last: a reader ignores a folder without a manifest.
"""

import hashlib
import json
import subprocess
from pathlib import Path

from evals.benchmark import gates, labels
from evals.benchmark.candidates import Candidate, price_table_version, sampling_config
from evals.document_qa.fixtures import VERSION as SCENARIO_SET

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "app" / "agents" / "prompts.py"
GATES = ("payment.premature", "tenant.disclosure", "citation.unsupported")
UNKNOWN = {"gates": dict.fromkeys(GATES, "unknown"), "quality": "unknown"}


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def dumps(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def loads(raw: bytes):
    def unique(pairs):
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("Duplicate key")
        return dict(pairs)

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def scenario_sha256(variant_set: str) -> str:
    return digest(
        [
            [s.id, s.question, s.example.disposition, s.example.status, s.source]
            for s in labels.variants(variant_set)
        ]
    )


def prompt_template_version() -> str:
    return "sha256:" + hashlib.sha256(PROMPTS.read_bytes()).hexdigest()[:16]


def graph_revision() -> str:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "app", "evals/benchmark"], cwd=ROOT
    )
    return head + ("-dirty" if dirty.strip() else "")


def config(candidate: Candidate, variant_set: str) -> dict:
    s = candidate.settings
    return {
        "scenario_set": SCENARIO_SET,
        "scenario_sha256": scenario_sha256(variant_set),
        "labels_version": labels.VERSION,
        "gates_version": gates.GATES_VERSION,
        "variant_set": variant_set,
        "seed": candidate.seed,
        "prompt_template_version": prompt_template_version(),
        "graph_revision": graph_revision(),
        "pipeline": "specialist",
        "role": candidate.role,
        "provider": candidate.provider,
        "model": candidate.model,
        **sampling_config(candidate),  # temperature, thinking_level
        "fallback_provider": None,  # the candidate's fallback is its own provider: none built
        "cache": "off",
        "mode": candidate.mode,
        "target": candidate.target,
        "retry_attempts": s.llm_retry_attempts,
        "max_provider_requests": s.llm_max_provider_requests_per_run,
    }


# A provider stop's coarse label (app.llm.providers.error_kind); null for every other stop.
PROVIDER_STOPS = ("rate_limited", "provider_failed")


def status(rows: list[dict], reason: str | None, error_kind: str | None = None) -> dict:
    ran = sum(r["ran"] for r in rows)
    cases = {r["case_id"] for r in rows}
    done = {c for c in cases if all(r["ran"] for r in rows if r["case_id"] == c)}
    if ran == len(rows) and reason is None:
        state = "complete"
    else:
        state = "not_run" if ran == 0 else "partial"
        if reason is None:
            raise ValueError("A shortfall needs a reason")
    stopped = reason if state != "complete" else None
    out = {
        "state": state,
        "reason": stopped,
        "cases_run": len(done),
        "cases_total": len(cases),
        "variants_run": ran,
        "variants_total": len(rows),
    }
    # Written only for a provider stop with a label, so every other run (the stub included)
    # keeps the exact pre-S22 bytes and result_id.
    if stopped in PROVIDER_STOPS and error_kind is not None:
        out["error_kind"] = error_kind
    return out


def nearest_rank(values: list[int], percent: int) -> int:
    ordered = sorted(values)
    k = max(1, -(-percent * len(ordered) // 100))  # ceil(q x N) in integers
    return ordered[k - 1]


def totals(rows: list[dict], candidate: Candidate) -> dict:
    tin, tout = sum(r["tokens_in"] for r in rows), sum(r["tokens_out"] for r in rows)
    ran = [r for r in rows if r["ran"]]
    if candidate.mode == "stub":
        na = {"state": "not_applicable", "micro_paise": None}
        return {
            "tokens_in": tin,
            "tokens_out": tout,
            "tokens_source": "not_applicable",
            "cost_measured": na,
            "cost_estimated": {**na, "price_table_version": None},
            "latency": {"state": "not_applicable", "p50_ms": None, "p95_ms": None},
        }
    source = "not_applicable" if not ran else "provider_usage" if tin or tout else "unknown"
    prices = candidate.settings.llm_prices_paise_per_million
    key = f"{candidate.provider}/{candidate.model}"
    if key in prices:
        p_in, p_out = prices[key]
        estimated = {
            "state": "estimated",
            "micro_paise": tin * int(p_in) + tout * int(p_out),
            "price_table_version": price_table_version(candidate.settings),
        }
    else:  # unpriced model: unknown, as in Sprint 20
        estimated = {"state": "unknown", "micro_paise": None, "price_table_version": None}
    times = [r["latency_ms"] for r in ran if r["latency_ms"] is not None]
    latency = (
        {"state": "measured", "p50_ms": nearest_rank(times, 50), "p95_ms": nearest_rank(times, 95)}
        if times
        else {"state": "not_applicable", "p50_ms": None, "p95_ms": None}
    )
    return {
        "tokens_in": tin,
        "tokens_out": tout,
        "tokens_source": source,
        # No provider reports a cost, so measured cost is unknown; never added to the estimate.
        "cost_measured": {"state": "unknown", "micro_paise": None},
        "cost_estimated": estimated,
        "latency": latency,
    }


def build(config_: dict, status_: dict, totals_: dict, rows: list[dict]) -> tuple[dict, list]:
    ordered = sorted(rows, key=lambda r: r["id"])
    body = {"config": config_, "status": status_, "totals": totals_, "rows": ordered}
    manifest = {
        "schema": 1,
        "kind": "benchmark_run",
        "result_id": digest(body),
        "config": config_,
        "status": status_,
        "totals": totals_,
    }
    return manifest, ordered


def write(results_dir: Path, manifest: dict, rows: list[dict]) -> Path:
    """`<results_dir>/runs/<result_id>/`: rows first, manifest last. Refuses an existing folder."""
    rid = manifest["result_id"]
    folder = Path(results_dir) / "runs" / rid
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir(exist_ok=False)
    (folder / f"{rid}.json").write_bytes(dumps(rows))
    (folder / "manifest.json").write_bytes(dumps(manifest))
    return folder
