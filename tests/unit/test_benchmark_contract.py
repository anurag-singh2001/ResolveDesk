"""Sprint 21 contract: golden fixtures follow the frozen shapes and byte rules, and the pinned
labels cover every synthetic case (docs/sprints/sprint-21-contract.md)."""

import hashlib
import json
from pathlib import Path

import pytest

from app.config import Settings
from evals.benchmark import gates, labels
from evals.document_qa.fixtures import EXAMPLES, LANGUAGES, scenarios

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "benchmark"
RUNS = ("run_complete", "run_partial", "run_not_run", "run_overloaded")
COMPARISONS = ("comparison_ok", "comparison_refused")
G = {"pass", "fail", "unknown"}
GATES = {"payment.premature", "tenant.disclosure", "citation.unsupported"}
CONFIG = {
    "scenario_set", "scenario_sha256", "labels_version", "gates_version", "variant_set", "seed",
    "prompt_template_version", "graph_revision", "pipeline", "role", "provider", "model",
    "temperature", "fallback_provider", "cache", "mode", "target", "retry_attempts",
    "max_provider_requests", "thinking_level",
}  # fmt: skip
REASONS = {
    None, "provider_not_configured", "rate_limited", "local_model_unavailable",
    "isolated_target_not_approved", "not_approved", "no_paid_budget", "budget_exhausted",
    "provider_failed",
}  # fmt: skip
ERROR_KINDS = {
    None, "overloaded", "rate_limited", "timeout", "auth", "bad_request", "network", "other"
}  # fmt: skip
PROVIDER_STOPS = {"rate_limited", "provider_failed"}
OUTCOMES = {
    "answered",
    "escalated",
    "structured_error",
    "rate_limited",
    "provider_failed",
    "not_run",
}
ROW = {
    "id", "case_id", "family", "shape", "language", "audience", "ran", "gates", "quality",
    "outcome", "fallback_used", "retries", "repairs", "provider_requests", "latency_ms",
    "tokens_in", "tokens_out",
}  # fmt: skip
COMPARISON = {
    "schema", "kind", "comparison_id", "baseline_run_id", "candidate_run_id", "comparable",
    "refusal_reasons", "unit", "n_cases", "gates", "paired", "cells", "slice_harm", "latency",
    "cost", "outcome", "wording",
}  # fmt: skip
BMETRIC = {
    "state", "numerator", "denominator", "percent_tenths", "ci_low_tenths", "ci_high_tenths",
    "label",
}  # fmt: skip


def canon(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def load(name):
    raw = (FIXTURES / f"{name}.json").read_bytes()

    def unique(pairs):
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("duplicate key")
        return dict(pairs)

    return raw, json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def no_floats(value):
    if isinstance(value, float):
        raise AssertionError(f"float in contract file: {value}")
    if isinstance(value, dict):
        for v in value.values():
            no_floats(v)
    if isinstance(value, list):
        for v in value:
            no_floats(v)


@pytest.mark.parametrize("name", RUNS + COMPARISONS)
def test_fixture_bytes_follow_the_byte_rules(name):
    raw, data = load(name)
    assert b"\r" not in raw and raw.endswith(b"}\n")
    assert raw == (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    no_floats(data)
    assert not keys(data) & {"timestamp", "created_at", "run_date", "prompt", "reply", "text"}
    # Rows carry identifiers only: no synthetic question text leaks into a results file.
    assert not any(s.question in raw.decode("utf-8") for s in scenarios())


def keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys(v) for v in value))
    return set()


@pytest.mark.parametrize("name", RUNS)
def test_run_fixture_shape_and_result_id(name):
    _, data = load(name)
    manifest, rows = data["manifest"], data["rows"]
    assert set(manifest) == {"schema", "kind", "result_id", "config", "status", "totals"}
    assert manifest["schema"] == 1 and manifest["kind"] == "benchmark_run"
    config, status, totals = manifest["config"], manifest["status"], manifest["totals"]
    assert set(config) == CONFIG
    assert config["labels_version"] == labels.VERSION and config["cache"] == "off"
    assert config["gates_version"] == gates.GATES_VERSION
    assert isinstance(config["temperature"], str) and config["variant_set"] in labels.VARIANT_SETS
    assert config["thinking_level"] in {"default", "minimal", "low", "medium", "high"}
    assert status["state"] in {"complete", "partial", "not_run"} and status["reason"] in REASONS
    assert (status["reason"] is None) == (status["state"] == "complete")
    if "error_kind" in status:  # written only for a provider stop (S22)
        assert status["error_kind"] in ERROR_KINDS - {None}
        assert status["reason"] in PROVIDER_STOPS
    assert set(totals) == {
        "tokens_in", "tokens_out", "tokens_source", "cost_measured", "cost_estimated", "latency"
    }  # fmt: skip
    assert totals["latency"]["state"] in {"measured", "not_applicable"}

    variants = labels.variants(config["variant_set"])
    assert [r["id"] for r in rows] == sorted(s.id for s in variants)
    digest = [
        [s.id, s.question, s.example.disposition, s.example.status, s.source] for s in variants
    ]
    assert config["scenario_sha256"] == hashlib.sha256(canon(digest)).hexdigest()
    body = {k: manifest[k] for k in ("config", "status", "totals")} | {"rows": rows}
    assert manifest["result_id"] == hashlib.sha256(canon(body)).hexdigest()

    by_id = {s.id: s for s in variants}
    for r in rows:
        s = by_id[r["id"]]
        assert set(r) == ROW and r["outcome"] in OUTCOMES
        assert (r["case_id"], r["family"], r["shape"], r["language"], r["audience"]) == (
            s.case_id, s.family, s.shape, s.language, s.audience
        )  # fmt: skip
        assert set(r["gates"]) == GATES and set(r["gates"].values()) <= G and r["quality"] in G
        if not r["ran"]:
            assert set(r["gates"].values()) == {"unknown"} and r["quality"] == "unknown"
            assert r["latency_ms"] is None

    ran = [r["ran"] for r in rows]
    assert status["variants_run"] == sum(ran) and status["variants_total"] == len(rows)
    assert status["cases_total"] == len({r["case_id"] for r in rows})
    complete = {c for c in {r["case_id"] for r in rows} if all(
        r["ran"] for r in rows if r["case_id"] == c
    )}  # fmt: skip
    assert status["cases_run"] == len(complete)
    assert (status["state"] == "not_run") == (status["variants_run"] == 0)
    assert totals["tokens_in"] == sum(r["tokens_in"] for r in rows)


@pytest.mark.parametrize("name", COMPARISONS)
def test_comparison_fixture_shape_and_id(name):
    _, data = load(name)
    _, baseline = load("run_complete")
    assert set(data) == COMPARISON and data["kind"] == "benchmark_comparison"
    assert data["unit"] == "case" and data["baseline_run_id"] == baseline["manifest"]["result_id"]
    body = {k: v for k, v in data.items() if k != "comparison_id"}
    assert data["comparison_id"] == hashlib.sha256(canon(body)).hexdigest()
    assert data["outcome"] in {
        "switch_proposed",
        "rejected",
        "inconclusive",
        "no_change",
        "refused",
    }
    for word in ("winner", "better", "safe"):
        assert word not in data["wording"].lower()
    if not data["comparable"]:
        assert data["outcome"] == "refused" and data["refusal_reasons"]
        assert data["cells"] == [] and data["paired"] is None and data["gates"] is None
        return
    assert data["paired"]["method"] == "exact-sign" and data["refusal_reasons"] == []
    assert data["n_cases"] == baseline["manifest"]["status"]["cases_total"]
    slices = [c["slice"] for c in data["cells"]]
    assert slices == sorted(slices) and "all" in slices
    for cell in data["cells"]:
        for side in ("baseline", "candidate"):
            m = cell[side]
            assert set(m) == BMETRIC and m["denominator"] == cell["n"]
            if cell["n"] < 10:
                assert m["state"] == "too_few" and m["percent_tenths"] is None
    if data["cost"]:
        assert data["cost"]["basis"] in {"measured", "estimated", "unknown"}


def test_refused_comparison_names_the_partial_side():
    _, data = load("comparison_refused")
    _, partial = load("run_partial")
    assert data["candidate_run_id"] == partial["manifest"]["result_id"]
    assert data["refusal_reasons"] == ["candidate_not_complete"]


def test_labels_cover_every_case_and_disposition():
    for s in scenarios():
        label = labels.classifier_label(s)
        assert label.accepted is None or set(label.accepted) <= set(labels.SHARED_CATEGORIES)
        assert labels.resolver_actions(s)
    assert {e.prompt for e in EXAMPLES} == set(labels.CLASSIFIER_LABELS)


def test_variant_sets_are_pinned():
    core = labels.variants(labels.CORE)
    assert len(core) == 66 and {s.audience for s in core} == {"customer"}
    assert len({s.case_id for s in core}) == 32
    assert {s.shape for s in core} == {"outlets", "brands"}
    for case in {s.case_id for s in core}:
        rows = [s for s in core if s.case_id == case]
        assert len({s.language for s in rows}) == 1
        assert {s.shape for s in rows} == {"outlets", "brands"}
    assert {s.language for s in core} == set(LANGUAGES)
    assert len(labels.variants(labels.FULL)) == 396
    assert len({s.case_id for s in labels.variants(labels.FULL)}) == 33
    smoke = labels.variants(labels.SMOKE)
    assert len(smoke) == 6 and set(smoke) <= set(core)
    assert labels.variants(labels.CORE) == core  # deterministic
    with pytest.raises(ValueError):
        labels.variants("core-v2")


def test_benchmark_results_dir_is_optional():
    assert Settings.model_fields["benchmark_results_dir"].default is None
