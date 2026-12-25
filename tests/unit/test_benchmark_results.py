"""Sprint 21 benchmark reader (app.core.benchmark_results): accepts every golden fixture, and
counts tampered, linked, escaping, oversized or duplicate-key files as unreadable, never as zero.
No tenant is involved: the files hold synthetic cases only."""

import copy
import json
import os
from pathlib import Path

import pytest

from app.core import benchmark_results as br
from app.core import eval_results

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "benchmark"
RUNS = ("run_complete", "run_partial", "run_not_run")
COMPARISONS = ("comparison_ok", "comparison_refused")


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def dump(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def save_run(root: Path, name: str, value=None, folder=None) -> Path:
    value = value or fixture(name)
    path = root / "runs" / (folder or name)
    path.mkdir(parents=True)
    (path / f"{value['manifest']['result_id']}.json").write_bytes(dump(value["rows"]))
    (path / "manifest.json").write_bytes(dump(value["manifest"]))
    return path


def save_comparison(root: Path, name: str, value=None) -> Path:
    value = value or fixture(name)
    (root / "comparisons").mkdir(parents=True, exist_ok=True)
    path = root / "comparisons" / f"{value['comparison_id']}.json"
    path.write_bytes(dump(value))
    return path


def reseal_run(value):
    """Recompute result_id so only the change under test differs (a self-consistent file)."""
    m = value["manifest"]
    body = {k: m[k] for k in ("config", "status", "totals")}
    m["result_id"] = br.digest(body | {"rows": sorted(value["rows"], key=lambda r: r["id"])})
    return value


def reseal_comparison(value):
    value["comparison_id"] = br.digest({k: v for k, v in value.items() if k != "comparison_id"})
    return value


@pytest.fixture
def full(tmp_path):
    for name in RUNS:
        save_run(tmp_path, name)
    for name in COMPARISONS:
        save_comparison(tmp_path, name)
    return tmp_path


def test_every_golden_fixture_is_read(full):
    runs, comparisons, unreadable = br.load_all(full)
    assert unreadable == 0
    assert {r.result_id for r in runs} == {fixture(n)["manifest"]["result_id"] for n in RUNS}
    assert {c["comparison_id"] for c in comparisons} == {
        fixture(n)["comparison_id"] for n in COMPARISONS
    }
    for name in COMPARISONS:
        value = fixture(name)
        assert br.load_comparison(full, value["comparison_id"]) == value


def test_summaries_follow_status_and_sample_rules(full):
    runs, comparisons, _ = br.load_all(full)
    by_state = {r.manifest["status"]["state"]: br.run_summary(r) for r in runs}
    complete, partial, not_run = by_state["complete"], by_state["partial"], by_state["not_run"]
    for summary in by_state.values():
        cases = summary["cases"]
        assert cases["n"] == 3 == cases["passed"] + cases["failed"] + cases["unknown"]
        assert "pass_rate" not in summary and "percent_tenths" not in str(summary)
    assert complete["cases"]["unknown"] == 0
    assert partial["cases"]["unknown"] == 2  # cases that did not run are not credited
    assert not_run["cases"] == {"n": 3, "passed": 0, "failed": 0, "unknown": 3}
    assert [g["n"] for g in not_run["gates"]] == [0, 0, 0]
    for summary in by_state.values():
        for gate in summary["gates"]:
            assert "safe" not in gate["label"].lower()
    assert complete["gates"][0]["label"] == "0 failures in 3; 95% upper bound about 100%"
    assert not_run["status"]["reason"] == fixture("run_not_run")["manifest"]["status"]["reason"]
    assert not_run["latency"]["p95_ms"] is None
    for c in comparisons:
        assert set(br.comparison_summary(c)) <= set(c)


def test_case_counts_follow_the_case_unit():
    def row(case, quality="pass", gate="pass"):
        gates = dict.fromkeys(br.GATES, "pass") | {"tenant.disclosure": gate}
        return {"case_id": case, "quality": quality, "gates": gates}

    rows = (
        row("DQA-01-a"), row("DQA-01-a"),                    # pass: every variant passes
        row("DQA-02-b"), row("DQA-02-b", quality="fail"),    # fail: one variant fails quality
        row("DQA-03-c", gate="fail"),                        # fail: a gate fails
        row("DQA-04-d", gate="fail"), row("DQA-04-d", quality="unknown"),  # any unknown wins
    )  # fmt: skip
    counts = br.run_cases(br.Run(result_id="0" * 64, manifest={}, rows=rows))
    assert counts == {"n": 4, "passed": 1, "failed": 2, "unknown": 1}


def test_gate_labels():
    assert br.gate_label(0, 30) == "0 failures in 30; 95% upper bound about 10%"
    assert br.gate_label(2, 30) == "2 failures in 30"


def test_missing_root_is_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        br.load_all(tmp_path / "absent")


def test_empty_root_and_unfinished_folder(tmp_path):
    assert br.load_all(tmp_path) == ([], [], 0)
    folder = save_run(tmp_path, "run_complete")
    (folder / "manifest.json").unlink()  # still being written: ignored, not counted
    assert br.load_all(tmp_path) == ([], [], 0)


def _tampered_runs():
    def edit_rows(v):
        v["rows"][0]["tokens_in"] += 1

    def edit_status(v):
        v["manifest"]["status"]["cases_run"] = 2

    def text_in_row(v):
        v["rows"][0]["reply"] = "free text"

    def float_tokens(v):
        v["manifest"]["totals"]["tokens_in"] = 1.5

    def bad_model(v):
        v["manifest"]["config"]["model"] = "a model with spaces"

    def counts_lie(v):  # self-consistent digest, but n does not match the rows
        v["manifest"]["status"]["variants_total"] = 99
        reseal_run(v)

    def ran_false_with_result(v):
        v["rows"][0]["ran"] = False
        reseal_run(v)

    def bad_thinking_level(v):  # S22.2c: only the five known levels
        v["manifest"]["config"]["thinking_level"] = "extreme"
        reseal_run(v)

    def bad_temperature(v):
        v["manifest"]["config"]["temperature"] = "warm"
        reseal_run(v)

    def bad_error_kind(v):  # S22: only the coarse labels, never free text
        v["manifest"]["status"]["error_kind"] = "HTTP 503 from host"
        reseal_run(v)

    def error_kind_without_provider_stop(v):  # a complete run carries no error kind
        v["manifest"]["status"]["error_kind"] = "overloaded"
        reseal_run(v)

    return [edit_rows, edit_status, text_in_row, float_tokens, bad_model, counts_lie,
            ran_false_with_result, bad_thinking_level, bad_temperature, bad_error_kind,
            error_kind_without_provider_stop]  # fmt: skip


@pytest.mark.parametrize("change", _tampered_runs())
def test_tampered_run_is_counted_unreadable(tmp_path, change):
    value = copy.deepcopy(fixture("run_complete"))
    change(value)
    save_run(tmp_path, "run_complete", value)
    save_run(tmp_path, "run_partial")
    runs, _, unreadable = br.load_all(tmp_path)
    assert unreadable == 1 and len(runs) == 1


@pytest.mark.parametrize(
    "edit",
    [
        {"temperature": "unset", "thinking_level": "minimal"},
        {"temperature": "1.0", "thinking_level": "medium"},
        {"thinking_level": None},  # written before S22.2c: no thinking_level key
    ],
)
def test_gemini_knob_configs_are_readable(tmp_path, edit):
    value = copy.deepcopy(fixture("run_complete"))
    config = value["manifest"]["config"]
    for key, v in edit.items():
        if v is None:
            del config[key]
        else:
            config[key] = v
    save_run(tmp_path, "run_complete", reseal_run(value))
    runs, _, unreadable = br.load_all(tmp_path)
    assert unreadable == 0 and len(runs) == 1


def _tampered_comparisons():
    def wording(v):
        v["wording"] = "The candidate is better."

    def winner(v):
        v["wording"] = "Candidate is the winner."
        reseal_comparison(v)

    def safe_gate(v):
        v["gates"]["candidate"]["label"] = "safe"
        reseal_comparison(v)

    def refused_but_comparable(v):
        v["comparable"] = False
        reseal_comparison(v)

    def control_chars(v):
        v["wording"] = "line\nbreak"
        reseal_comparison(v)

    def too_long(v):
        v["wording"] = "x" * (br.MAX_LABEL + 1)
        reseal_comparison(v)

    return [wording, winner, safe_gate, refused_but_comparable, control_chars, too_long]


@pytest.mark.parametrize("change", _tampered_comparisons())
def test_tampered_comparison_is_unreadable_and_not_found(tmp_path, change):
    value = copy.deepcopy(fixture("comparison_ok"))
    change(value)
    save_comparison(tmp_path, "comparison_ok", value)
    _, comparisons, unreadable = br.load_all(tmp_path)
    assert (comparisons, unreadable) == ([], 1)
    with pytest.raises(br.NotFound):
        br.load_comparison(tmp_path, value["comparison_id"])


def test_comparison_under_the_wrong_name_is_unreadable(tmp_path):
    value = fixture("comparison_ok")
    (tmp_path / "comparisons").mkdir()
    (tmp_path / "comparisons" / f"{'b' * 64}.json").write_bytes(dump(value))
    assert br.load_all(tmp_path)[1:] == ([], 1)
    with pytest.raises(br.NotFound):
        br.load_comparison(tmp_path, "b" * 64)


def test_duplicate_keys_are_rejected(tmp_path):
    folder = save_run(tmp_path, "run_complete")
    raw = (folder / "manifest.json").read_text(encoding="utf-8")
    (folder / "manifest.json").write_text(raw.replace('"schema": 1', '"schema": 1, "schema": 1'))
    path = save_comparison(tmp_path, "comparison_ok")
    raw = path.read_text(encoding="utf-8")
    path.write_text(raw.replace('"unit": "case"', '"unit": "case", "unit": "case"'))
    assert br.load_all(tmp_path) == ([], [], 2)


def test_oversized_files_are_unreadable(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_results, "MAX_FILE_BYTES", 256)
    save_run(tmp_path, "run_complete")
    save_comparison(tmp_path, "comparison_ok")
    assert br.load_all(tmp_path) == ([], [], 2)


@pytest.mark.parametrize(
    "bad", ["a" * 63, "A" * 64, "../" + "a" * 61, "a" * 64 + ".json", "", "g" * 64, None]
)
def test_bad_and_missing_ids_are_the_same_not_found(full, bad):
    with pytest.raises(br.NotFound):
        br.load_comparison(full, bad)


def test_missing_id_is_not_found(full):
    with pytest.raises(br.NotFound):
        br.load_comparison(full, "c" * 64)


def _symlink(target: Path, link: Path, directory=False):
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")


def test_linked_run_folder_is_skipped_and_linked_files_are_unreadable(tmp_path):
    outside = tmp_path / "outside"
    root = tmp_path / "root"
    real = save_run(outside, "run_complete")
    (root / "runs").mkdir(parents=True)
    _symlink(real, root / "runs" / "linked", directory=True)
    assert br.load_all(root) == ([], [], 0)  # a linked folder is not followed

    folder = root / "runs" / "own"
    folder.mkdir()
    value = fixture("run_complete")
    (folder / f"{value['manifest']['result_id']}.json").write_bytes(dump(value["rows"]))
    _symlink(real / "manifest.json", folder / "manifest.json")
    assert br.load_all(root) == ([], [], 1)


def test_linked_comparison_is_skipped_and_not_found(tmp_path):
    outside = tmp_path / "outside"
    root = tmp_path / "root"
    real = save_comparison(outside, "comparison_ok")
    (root / "comparisons").mkdir(parents=True)
    _symlink(real, root / "comparisons" / real.name)
    assert br.load_all(root) == ([], [], 0)
    with pytest.raises(br.NotFound):
        br.load_comparison(root, fixture("comparison_ok")["comparison_id"])


def test_junction_run_folder_is_skipped(tmp_path):
    """Windows junctions need no privilege, so this runs where symlinks are skipped."""
    winapi = pytest.importorskip("_winapi")
    if not hasattr(winapi, "CreateJunction"):
        pytest.skip("no junctions here")
    real = save_run(tmp_path / "outside", "run_complete")
    root = tmp_path / "root"
    (root / "runs").mkdir(parents=True)
    winapi.CreateJunction(str(real), str(root / "runs" / "joined"))
    winapi.CreateJunction(str(real.parent), str(root / "comparisons"))
    assert br.load_all(root) == ([], [], 0)
    winapi.CreateJunction(str(root / "runs"), str(tmp_path / "root-link"))
    with pytest.raises(FileNotFoundError):
        br.load_all(tmp_path / "root-link")


def test_linked_root_is_file_not_found(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    _symlink(real, tmp_path / "link", directory=True)
    with pytest.raises(FileNotFoundError):
        br.load_all(tmp_path / "link")


def _partial_with(change):
    value = copy.deepcopy(fixture("run_partial"))
    change(value["manifest"]["status"])
    return reseal_run(value)


@pytest.mark.parametrize(
    "change",
    [
        lambda st: st.update(error_kind=None),  # present means a label, never null
        lambda st: st.update(error_kind="overloaded"),  # a rate-limit stop is rate_limited
        lambda st: st.update(error_kind=503),
    ],
)
def test_reader_rejects_a_wrong_error_kind(tmp_path, change):
    save_run(tmp_path, "run_partial", _partial_with(change))
    assert br.load_all(tmp_path) == ([], [], 1)


def test_reader_accepts_error_kind_and_legacy_runs_without_it(tmp_path):
    save_run(tmp_path, "run_overloaded")
    save_run(tmp_path, "run_legacy", _partial_with(lambda st: st.pop("error_kind")))
    runs, _, unreadable = br.load_all(tmp_path)
    assert unreadable == 0 and len(runs) == 2
    kinds = sorted(str(br.run_summary(r)["status"]["error_kind"]) for r in runs)
    assert kinds == ["None", "overloaded"]  # a legacy run reads as null
