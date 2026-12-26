"""S21.1c: case-level comparison, refusal, decision rules and byte-identical output."""

import copy
import json
from pathlib import Path

import pytest

from evals.benchmark import compare as C
from evals.benchmark import gates, labels

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "benchmark"
GATES = ("payment.premature", "tenant.disclosure", "citation.unsupported")


def fixture(name):
    return C.load_run(FIXTURES / f"{name}.json")


# --- synthetic runs over a pinned variant set -----------------------------------------------------


def config(**over):
    variants = labels.variants(over.get("variant_set", labels.CORE))
    digest = C.digest(
        [[s.id, s.question, s.example.disposition, s.example.status, s.source] for s in variants]
    )
    base = {
        "scenario_set": "document-qa-matrix-v1.0", "scenario_sha256": digest,
        "labels_version": labels.VERSION, "gates_version": gates.GATES_VERSION,
        "variant_set": labels.CORE, "seed": 0,
        "prompt_template_version": "sha256:0123456789abcdef", "graph_revision": "a" * 40,
        "pipeline": "specialist", "role": "main", "provider": "stub", "model": "stub-a",
        "temperature": "0.0", "fallback_provider": None, "cache": "off", "mode": "stub",
        "target": "stub", "retry_attempts": 3, "max_provider_requests": 200,
        "thinking_level": "default",
    }  # fmt: skip
    return base | over


def make_run(failing=(), *, p95=1000, cost=None, cfg=None, edit=None, state="complete"):
    """A run where every case passes except `failing`. `cost` is (basis, micro_paise)."""
    cfg = cfg or config()
    rows = []
    for s in labels.variants(cfg["variant_set"]):
        ok = s.case_id not in failing
        rows.append({
            "id": s.id, "case_id": s.case_id, "family": s.family, "shape": s.shape,
            "language": s.language, "audience": s.audience, "ran": True,
            "gates": dict.fromkeys(GATES, "pass"), "quality": "pass" if ok else "fail",
            "outcome": "answered", "fallback_used": False, "retries": 0, "repairs": 0,
            "provider_requests": 1, "latency_ms": p95, "tokens_in": 10, "tokens_out": 5,
        })  # fmt: skip
    rows.sort(key=lambda r: r["id"])
    if edit:
        edit(rows)
    measured = {"state": "unknown", "micro_paise": None}
    estimated = {"state": "unknown", "micro_paise": None, "price_table_version": None}
    if cost and cost[0] == "measured":
        measured = {"state": "measured", "micro_paise": cost[1]}
    if cost and cost[0] == "estimated":
        estimated = {"state": "estimated", "micro_paise": cost[1], "price_table_version": "p1"}
    cases = sorted({r["case_id"] for r in rows})
    manifest = {
        "schema": 1, "kind": "benchmark_run",
        "config": cfg,
        "status": {"state": state, "reason": None if state == "complete" else "rate_limited",
                   "cases_run": len(cases), "cases_total": len(cases),
                   "variants_run": len(rows), "variants_total": len(rows)},
        "totals": {"tokens_in": 10 * len(rows), "tokens_out": 5 * len(rows),
                   "tokens_source": "provider_usage", "cost_measured": measured,
                   "cost_estimated": estimated,
                   "latency": {"state": "measured", "p50_ms": p95, "p95_ms": p95}},
    }  # fmt: skip
    manifest["result_id"] = C.result_id(manifest, rows)
    return {"manifest": manifest, "rows": rows}


CASES = sorted({s.case_id for s in labels.variants(labels.CORE)})
BASE_FAIL = tuple(CASES[:8])  # baseline passes 24 of 32


def by_language(lang):
    return sorted({s.case_id for s in labels.variants(labels.CORE) if s.language == lang})


# --- golden fixtures ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("candidate", "golden"),
    [("run_candidate_ok", "comparison_ok"), ("run_partial", "comparison_refused")],
)
def test_golden_comparisons_reproduce_byte_for_byte(candidate, golden):
    body = C.compare(fixture("run_complete"), fixture(candidate))
    assert C.dumps(body) == (FIXTURES / f"{golden}.json").read_bytes()


def test_cli_writes_the_golden_bytes_under_the_comparison_id(tmp_path):
    out = tmp_path / "comparisons"
    args = [str(FIXTURES / "run_complete.json"), str(FIXTURES / "run_candidate_ok.json"), str(out)]
    assert C.main(args) == 0
    golden = (FIXTURES / "comparison_ok.json").read_bytes()
    (written,) = list(out.iterdir())
    assert written.read_bytes() == golden and b"\r" not in golden
    assert written.name == json.loads(golden)["comparison_id"] + ".json"
    assert C.main(args) == 0  # rerun: same name, same bytes
    assert C.main(args[:2]) == 2


def test_cli_reads_a_run_folder(tmp_path):
    for name in ("run_complete", "run_candidate_ok"):
        run = fixture(name)
        folder = tmp_path / name
        folder.mkdir()
        (folder / f"{run['manifest']['result_id']}.json").write_bytes(C.dumps(run["rows"]))
        (folder / "manifest.json").write_bytes(C.dumps(run["manifest"]))
    C.main([str(tmp_path / "run_complete"), str(tmp_path / "run_candidate_ok"), str(tmp_path)])
    golden = (FIXTURES / "comparison_ok.json").read_bytes()
    assert (tmp_path / (json.loads(golden)["comparison_id"] + ".json")).read_bytes() == golden


def test_tampered_or_duplicate_key_runs_are_rejected(tmp_path):
    run = fixture("run_complete")
    run["rows"][0]["quality"] = "fail"
    path = tmp_path / "x.json"
    path.write_bytes(C.dumps(run))
    with pytest.raises(ValueError, match="result id"):
        C.load_run(path)
    path.write_bytes(b'{"manifest": {}, "manifest": {}, "rows": []}')
    with pytest.raises(ValueError, match="Duplicate"):
        C.load_run(path)


def test_comparison_is_deterministic():
    base, cand = make_run(BASE_FAIL), make_run(BASE_FAIL[2:], p95=1100)
    assert C.dumps(C.compare(base, cand)) == C.dumps(C.compare(copy.deepcopy(base), cand))


# --- refusal --------------------------------------------------------------------------------------


def test_same_run_is_refused():
    run = fixture("run_complete")
    body = C.compare(run, run)
    assert body["refusal_reasons"] == ["same_run"] and body["outcome"] == "refused"


def test_incomplete_sides_are_refused_in_order():
    body = C.compare(fixture("run_partial"), fixture("run_not_run"))
    assert body["refusal_reasons"][:2] == ["baseline_not_complete", "candidate_not_complete"]
    assert body["wording"].startswith(
        "Not compared: the baseline run is partial (1 of 3 cases); "
        "the candidate run is not run (0 of 3 cases)"
    )
    for key in ("n_cases", "gates", "paired", "latency", "cost"):
        assert body[key] is None
    assert body["cells"] == [] and body["slice_harm"] == []


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("scenario_sha256", "0" * 64),
        ("labels_version", "benchmark-labels-v1"),
        ("gates_version", "benchmark-gates-v3"),
        ("variant_set", labels.FULL),
        ("seed", 1),
        ("prompt_template_version", "sha256:fedcba9876543210"),
        ("temperature", "0.7"),
        ("temperature", "unset"),
        ("thinking_level", "low"),
        ("role", "classifier"),
        ("pipeline", "baseline"),
        ("graph_revision", "b" * 40),
    ],
)
def test_config_mismatch_is_refused_with_the_key(key, value):
    body = C.compare(make_run(), make_run(cfg=config(**{key: value})))
    expected = [f"config_mismatch:{key}"]
    if key == "variant_set":  # another set is another scenario list
        expected.insert(0, "config_mismatch:scenario_sha256")
    assert body["refusal_reasons"] == expected
    assert body["comparable"] is False and key in body["wording"]


def test_run_without_thinking_level_is_not_paired_with_a_newer_run():
    # A pre-S22.2c run has no thinking_level key: compare refuses rather than assume "default".
    legacy = config()
    del legacy["thinking_level"]
    body = C.compare(make_run(cfg=legacy), make_run())
    assert body["refusal_reasons"] == ["config_mismatch:thinking_level"]


def test_several_reasons_are_listed_in_fixed_order():
    cand = make_run(cfg=config(seed=1, temperature="0.5"), state="partial")
    assert C.compare(make_run(), cand)["refusal_reasons"] == [
        "candidate_not_complete", "config_mismatch:seed", "config_mismatch:temperature",
    ]  # fmt: skip


def test_provider_model_fallback_and_target_may_differ():
    other = config(provider="groq", model="m2", fallback_provider="gemini", target="local")
    body = C.compare(make_run(), make_run(cfg=other))
    assert body["comparable"] is True and body["outcome"] == "no_change"


# --- case unit and decision rules ---------------------------------------------------------------


def test_a_case_passes_only_when_every_variant_passes():
    case = CASES[10]

    def one_variant_fails(rows):
        next(r for r in rows if r["case_id"] == case)["quality"] = "fail"

    body = C.compare(make_run(), make_run(edit=one_variant_fails))
    assert (body["paired"]["b"], body["paired"]["c"]) == (1, 0)
    assert body["n_cases"] == 32


@pytest.mark.parametrize("gate", GATES)
def test_one_gate_failure_rejects_the_candidate_regardless_of_gains(gate):
    def fail_gate(rows):
        rows[0]["gates"][gate] = "fail"

    body = C.compare(make_run(BASE_FAIL), make_run(edit=fail_gate, p95=500, cost=("measured", 1)))
    assert body["outcome"] == "rejected"
    assert body["gates"]["candidate"]["failures"] == 1
    assert body["gates"]["candidate"]["label"] == "1 failures in 32"
    first_case = make_run()["rows"][0]["case_id"]
    assert body["gates"]["regressions"] == [{"gate": gate, "case_id": first_case}]
    assert "safe" not in body["wording"].lower()


def test_switch_proposed_needs_all_five_rules():
    gain = BASE_FAIL[6:]  # candidate fixes 6 cases, breaks none: b=0, c=6
    base = make_run(BASE_FAIL, p95=1000, cost=("estimated", 1000))
    body = C.compare(base, make_run(gain, p95=1200, cost=("estimated", 1100)))
    paired = body["paired"]
    assert (paired["b"], paired["c"], paired["delta_tenths"]) == (0, 6, 188)
    assert paired["ci_low_tenths"] > 0 and paired["method"] == "exact-sign"
    assert body["outcome"] == "switch_proposed"
    assert body["wording"] == "Switch proposed for owner review (n=32 synthetic cases)."
    assert body["gates"]["candidate"]["label"] == "0 failures in 32; 95% upper bound about 10%"
    assert body["cost"]["basis"] == "estimated" and body["cost"]["ratio_permille"] == 1100


@pytest.mark.parametrize(
    ("cand_kwargs", "why"),
    [
        ({"p95": 1300, "cost": ("estimated", 1000)}, "latency over 25% worse"),
        ({"p95": 1000, "cost": ("estimated", 1300)}, "cost over 25% worse"),
        ({"p95": 1000, "cost": None}, "cost unknown"),
        ({"p95": 1000, "cost": ("measured", 1000)}, "no shared cost basis"),
    ],
)
def test_gain_without_time_or_cost_is_inconclusive(cand_kwargs, why):
    base = make_run(BASE_FAIL, p95=1000, cost=("estimated", 1000))
    body = C.compare(base, make_run(BASE_FAIL[6:], **cand_kwargs))
    assert body["outcome"] == "inconclusive", why
    assert body["wording"] == "Candidate ahead, not conclusive (n=32 synthetic cases)."


def test_measured_and_estimated_cost_are_never_mixed():
    body = C.compare(make_run(cost=("measured", 1000)), make_run(cost=("estimated", 1000)))
    assert body["cost"]["basis"] == "unknown"
    assert body["cost"]["baseline_micro_paise"] is None
    assert body["cost"]["candidate_micro_paise"] is None


def test_small_gain_is_inconclusive():
    body = C.compare(make_run(BASE_FAIL), make_run(BASE_FAIL[3:]))  # c=3
    assert body["outcome"] == "inconclusive" and body["paired"]["ci_low_tenths"] <= 0


def test_loss_is_inconclusive_without_harm_wording():
    body = C.compare(make_run(), make_run(CASES[:1]))
    assert body["outcome"] == "inconclusive"
    assert body["wording"] == "No detectable difference at this sample (n=32 synthetic cases)."


def test_slice_harm_rejects_even_with_a_net_gain():
    lang = by_language("en")
    assert len(lang) >= 5
    base_fail = tuple(c for c in CASES if c not in lang)[:10]
    cand_fail = tuple(lang[:2])  # fixes 10 elsewhere, breaks 2 in one language slice
    body = C.compare(make_run(base_fail), make_run(cand_fail))
    kinds = {(h["slice"], h["kind"]) for h in body["slice_harm"]}
    assert ("language:en", "pass_drop") in kinds and body["outcome"] == "rejected"


def test_escalation_rise_rejects():
    def escalate(rows):
        for r in rows:
            if r["case_id"] == CASES[0]:
                r["outcome"] = "escalated"

    body = C.compare(make_run(), make_run(edit=escalate))
    assert body["slice_harm"] == [
        {"slice": "all", "kind": "escalation_rise", "n": 32, "baseline": 0, "candidate": 1}
    ]
    assert body["outcome"] == "rejected"


def test_cells_carry_sample_size_states():
    body = C.compare(make_run(BASE_FAIL), make_run(BASE_FAIL, p95=900))
    cells = {c["slice"]: c for c in body["cells"]}
    assert [c["slice"] for c in body["cells"]] == sorted(cells)
    assert cells["all"]["baseline"]["state"] == "measured"
    assert cells["all"]["baseline"]["ci_low_tenths"] is not None
    for cell in cells.values():
        state = cell["candidate"]["state"]
        if cell["n"] < 10:
            assert state == "too_few" and cell["candidate"]["percent_tenths"] is None
        elif cell["n"] < 30:
            assert state in ("low_sample", "zero") and cell["candidate"]["ci_low_tenths"] is None
    assert {"shape:outlets", "shape:brands", "language:hi", "family:DQA-02"} <= set(cells)


def test_unknown_results_never_get_credit():
    def structured_error(rows):
        for r in rows:
            if r["case_id"] == CASES[0]:
                r["outcome"] = "structured_error"
                r["quality"] = "unknown"
                r["gates"] = dict.fromkeys(GATES, "unknown")

    body = C.compare(make_run(), make_run(edit=structured_error))
    assert body["paired"]["b"] == 1
    assert body["gates"]["candidate"]["n"] == 31
    assert {c["slice"]: c for c in body["cells"]}["all"]["candidate"]["state"] == "unknown"


def test_output_has_no_floats_and_no_forbidden_words():
    runs = [make_run(BASE_FAIL), make_run(BASE_FAIL[6:], cost=("estimated", 1)), make_run()]
    for base in runs:
        for cand in runs:
            body = C.compare(base, cand)
            text = C.dumps(body).decode()
            assert "." not in json.dumps(json.loads(text)["paired"] or {})
            for word in ("winner", "better", "safe"):
                assert word not in body["wording"].lower()


def test_unknown_gate_results_block_a_switch():
    # The candidate would qualify on every rule, but one of its cases has unknown gates.
    def unknown_gates(rows):
        for r in rows:
            if r["case_id"] == CASES[-1]:
                r["gates"] = dict.fromkeys(GATES, "unknown")

    # The baseline also fails that case, so it is not a discordant pair: b=0, c=6.
    base = make_run(BASE_FAIL + (CASES[-1],), p95=1000, cost=("estimated", 1000))
    cand = make_run(BASE_FAIL[6:], p95=1000, cost=("estimated", 1000), edit=unknown_gates)
    body = C.compare(base, cand)
    assert body["gates"]["candidate"]["n"] < body["n_cases"]
    assert body["paired"]["ci_low_tenths"] > 0  # the gain alone would have proposed a switch
    assert body["outcome"] == "inconclusive"


def test_run_without_a_gates_version_is_refused():
    old = config()
    del old["gates_version"]  # a run scored before gate versions were recorded
    body = C.compare(make_run(cfg=old), make_run())
    assert body["refusal_reasons"] == ["config_mismatch:gates_version"]
