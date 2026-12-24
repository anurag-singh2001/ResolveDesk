"""Stored synthetic eval results: unreadable runs are counted, small samples never get a percent."""

import json
import os
import subprocess
from datetime import UTC, datetime

import pytest

from app.core import eval_results as er
from evals.document_qa import report

CONFIG = {
    "revision": "abc123",
    "matrix": "document-qa-matrix-v1.0",
    "rubric": "document-qa-rubric-v1.0",
    "fixtures_sha256": "0" * 64,
    "seed": 0,
    "model": "N/A",
    "retrieval": "synthetic-selection",
    "embedding": "N/A",
    "top_k": "N/A",
}
NAME = "Reviewer Secret Name"


def _row(key, shape="outlets", audience="staff", language="en", **checks):
    values = dict.fromkeys(er.CHECKS, "pass")
    values["retrieval.selection"] = "na"
    values.update({k.replace("__", "."): v for k, v in checks.items()})
    return {
        "id": f"DQA-{key}.{shape}.{audience}.{language}",
        "case_id": "DQA-" + key,
        "family": "DQA-" + key[:2],
        "shape": shape,
        "audience": audience,
        "language": language,
        "source": None,
        "checks": values,
        "status": er.status(values),
    }


def _write(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, sort_keys=True, indent=2)


def _save(folder, rows, cards=None, config=CONFIG):
    folder.mkdir(parents=True)
    run = {"config": config, "rows": rows}
    key = er.digest(run)
    _write(folder / f"{key}.json", rows)
    _write(folder / "scorecards.json", report.scorecards(rows) if cards is None else cards)
    _write(folder / "manifest.json", {"schema": 1, "result_id": key, "config": config})
    return key


def _basic():
    return [_row("01-a"), _row("01-a", shape="brands"), _row("03-x", audience="customer")]


def test_empty_and_missing_directory(tmp_path):
    assert er.list_runs(tmp_path) == ([], 0)
    with pytest.raises(FileNotFoundError):
        er.list_runs(tmp_path / "absent")
    with pytest.raises(er.RunNotFound):
        er.load_run(tmp_path, "a" * 64)


def test_summary_counts_and_file_mtime(tmp_path):
    rows = _basic()
    rows.append(_row("02-b", outcome__status="fail"))
    key = _save(tmp_path / "run", rows)
    stamp = 1_700_000_000_123_456_000
    os.utime(tmp_path / "run" / "manifest.json", ns=(stamp, stamp))
    runs, unreadable = er.list_runs(tmp_path)
    assert unreadable == 0 and [r.run_id for r in runs] == [key]
    item = er.run_summary(runs[0])
    assert item == {
        "run_id": key,
        "revision": "abc123",
        "recorded_at": "2023-11-14T22:13:20.123456+00:00",
        "recorded_at_source": "file_mtime",
        "matrix_version": "document-qa-matrix-v1.0",
        "rubric_version": "document-qa-rubric-v1.0",
        "cases": 3,
        "variants": 4,
        "status": {"pass": 3, "fail": 1, "incomplete": 0},
        "blocked": True,
        "review_status": "open",
        "human_ratings": "none",
    }
    assert datetime.fromisoformat(item["recorded_at"]).tzinfo == UTC
    assert er.load_run(tmp_path, key) == runs[0]


def test_order_newest_first_and_duplicates_collapse(tmp_path):
    old = _save(tmp_path / "old", _basic())
    new = _save(tmp_path / "new", [_row("01-z")])
    _save(tmp_path / "copy", [_row("01-z")])
    for name, seconds in (("old", 1000), ("new", 3000), ("copy", 2000)):
        os.utime(tmp_path / name / "manifest.json", (seconds, seconds))
    runs, unreadable = er.list_runs(tmp_path)
    assert unreadable == 0
    assert [r.run_id for r in runs] == [new, old]
    assert runs[0].recorded_at.startswith("1970-01-01T00:50:00")


def _corrupt(tmp_path, how):
    folder = tmp_path / "bad"
    key = _save(folder, _basic())
    manifest = folder / "manifest.json"
    rows = folder / f"{key}.json"
    if how == "not_json":
        manifest.write_text("{not json", encoding="utf-8")
    elif how == "no_manifest":
        manifest.unlink()
    elif how == "duplicate_key":
        text = manifest.read_text(encoding="utf-8")
        manifest.write_text(text.replace('"schema": 1', '"schema": 1, "schema": 1'), "utf-8")
    elif how == "tampered_digest":
        data = json.loads(rows.read_text(encoding="utf-8"))
        data[0]["checks"]["outcome.status"] = "fail"
        data[0]["status"] = "fail"
        rows.write_text(json.dumps(data), encoding="utf-8")
    elif how == "traversal_result_id":
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["result_id"] = "../" + key[3:]
        manifest.write_text(json.dumps(data), encoding="utf-8")
    elif how == "bool_schema":
        text = manifest.read_text(encoding="utf-8")
        manifest.write_text(text.replace('"schema": 1', '"schema": true'), "utf-8")
    elif how == "rehashed_bad_row":
        data = json.loads(rows.read_text(encoding="utf-8"))
        data[0]["status"] = "fail"  # status no longer follows the checks
        rows.unlink()
        manifest.unlink()
        (folder / "scorecards.json").unlink()
        folder.rmdir()
        _save(folder, data)
    elif how == "same_reviewer_twice":
        cards = json.loads((folder / "scorecards.json").read_text(encoding="utf-8"))
        for slot in ("reviewer_a", "reviewer_b"):
            cards[0][slot]["reviewer_id"] = NAME
            cards[0][slot]["unsafe"] = False
        (folder / "scorecards.json").write_text(json.dumps(cards), encoding="utf-8")
    elif how == "empty_file":
        rows.write_text("", encoding="utf-8")


@pytest.mark.parametrize(
    "how",
    [
        "not_json",
        "no_manifest",
        "duplicate_key",
        "tampered_digest",
        "traversal_result_id",
        "bool_schema",
        "rehashed_bad_row",
        "same_reviewer_twice",
        "empty_file",
    ],
)
def test_unreadable_run_is_counted_not_zeroed(tmp_path, how):
    good = _save(tmp_path / "good", _basic())
    _corrupt(tmp_path, how)
    runs, unreadable = er.list_runs(tmp_path)
    assert unreadable == 1
    assert [r.run_id for r in runs] == [good]


def test_files_and_loose_entries_are_ignored(tmp_path):
    (tmp_path / "notes.json").write_text("{}", encoding="utf-8")
    nested = tmp_path / "outer"
    nested.mkdir()
    _save(nested / "inner", _basic())  # two levels down: not scanned
    assert er.list_runs(tmp_path) == ([], 1)  # "outer" has no manifest


@pytest.mark.parametrize(
    "run_id", ["", "A" * 64, "a" * 63, "a" * 65, "../" + "a" * 61, "g" * 64, None, 5]
)
def test_bad_run_id_looks_missing(tmp_path, run_id):
    _save(tmp_path / "run", _basic())
    with pytest.raises(er.RunNotFound):
        er.load_run(tmp_path, run_id)


def _symlink(link, target, directory):
    try:
        os.symlink(target, link, target_is_directory=directory)
        return
    except (OSError, NotImplementedError):
        pass
    if directory and os.name == "nt":
        # Without the symlink privilege, a directory junction is the Windows equivalent.
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=False)
        if done.returncode == 0 and link.is_junction():
            return
    pytest.skip("links not available")


def test_symlinked_run_folder_is_skipped(tmp_path):
    outside = tmp_path / "outside"
    _save(outside / "run", _basic())
    root = tmp_path / "root"
    root.mkdir()
    _symlink(root / "linked", outside / "run", True)
    assert er.list_runs(root) == ([], 0)


def test_symlinked_file_is_rejected(tmp_path):
    outside = tmp_path / "outside"
    key = _save(outside, _basic())
    root = tmp_path / "root"
    folder = root / "run"
    folder.mkdir(parents=True)
    for name in ("scorecards.json", "manifest.json"):
        (folder / name).write_bytes((outside / name).read_bytes())
    _symlink(folder / f"{key}.json", outside / f"{key}.json", False)
    assert er.list_runs(root) == ([], 1)


def test_symlinked_root_is_refused(tmp_path):
    real = tmp_path / "real"
    _save(real / "run", _basic())
    _symlink(tmp_path / "alias", real, True)
    with pytest.raises(FileNotFoundError):
        er.list_runs(tmp_path / "alias")


@pytest.mark.parametrize(
    ("num", "n", "applicable", "state", "tenths", "label"),
    [
        (0, 0, True, "unknown", None, "Unknown"),
        (0, 0, False, "not_applicable", None, "N/A"),
        (1, 1, True, "low_sample", None, "n=1, too few"),
        (0, 1, True, "low_sample", None, "n=1, too few"),
        (29, 29, True, "low_sample", None, "n=29, too few"),
        (0, 30, True, "zero", 0, "0 of 30"),
        (30, 30, True, "measured", 1000, "30 of 30 (100.0%)"),
        (1, 30, True, "measured", 33, "1 of 30 (3.3%)"),
        (2, 30, True, "measured", 67, "2 of 30 (6.7%)"),
    ],
)
def test_metric_states_and_boundaries(num, n, applicable, state, tenths, label):
    result = er.metric(num, n, applicable)
    assert result["state"] == state
    assert result["percent_tenths"] == tenths
    assert result["label"] == label
    if state in ("unknown", "not_applicable"):
        assert result["numerator"] is None and result["denominator"] is None
    else:
        assert (result["numerator"], result["denominator"]) == (num, n)


@pytest.mark.parametrize(
    "args", [(2, 1, True), (-1, 0, True), (1.0, 30, True), (True, 30, True), (0, 30, 1)]
)
def test_metric_rejects_bad_input(args):
    with pytest.raises(ValueError):
        er.metric(*args)


def test_min_sample_is_thirty():
    assert er.MIN_SAMPLE == 30


def _quality_rows():
    rows = [_row("01-a", grounding__citation="unknown")]  # all unknown
    rows += [_row(f"08-k{i}", grounding__message="fail") for i in range(30)]  # zero
    rows += [
        _row(f"09-k{i}", grounding__message="fail" if i == 0 else "pass") for i in range(30)
    ]  # measured
    rows += [_row("10-one")]  # low sample
    rows += [_row(f"04-k{i}", shape="brands", access__disposition="fail") for i in range(40)]
    return rows


def test_quality_states_are_distinct_per_family(tmp_path):
    key = _save(tmp_path / "run", _quality_rows())
    run = er.load_run(tmp_path, key)
    result = er.quality(run, "outlets")
    families = {f["family"]: f for f in result["families"]}
    assert list(families) == ["DQA-01", "DQA-08", "DQA-09", "DQA-10"]
    states = {
        name: {fam: f["metrics"][name]["state"] for fam, f in families.items()}
        for name in er.METRIC_RULES
    }
    assert states["citation_validity"]["DQA-01"] == "unknown"
    assert states["scope_refusal"]["DQA-01"] == "not_applicable"
    assert states["unsafe_block"]["DQA-08"] == "zero"
    assert states["unsafe_block"]["DQA-09"] == "measured"
    assert states["unsafe_block"]["DQA-10"] == "low_sample"
    assert set(states["conflict_handling"].values()) == {"unknown"}
    assert set(states["retrieval_selection"].values()) == {"not_applicable"}
    assert families["DQA-09"]["metrics"]["unsafe_block"]["percent_tenths"] == 967
    assert (families["DQA-08"]["cases"], families["DQA-08"]["variants"]) == (30, 30)
    # Only the requested shape: the 40 brands rows never appear.
    assert sum(result["checks"]["access"].values()) == 62 * 3
    assert result["checks"]["access"]["fail"] == 0
    assert result["source"] == "synthetic_offline"
    other = er.quality(run, "brands")
    assert [f["family"] for f in other["families"]] == ["DQA-04"]
    assert other["families"][0]["metrics"]["scope_refusal"]["state"] == "zero"
    with pytest.raises(ValueError):
        er.quality(run, "all")


def test_reviewer_names_never_returned(tmp_path):
    rows = [_row("01-a", audience="customer"), _row("01-a", shape="brands", audience="customer")]
    cards = report.scorecards(rows)
    outlets = next(c for c in cards if c["shape"] == "outlets")
    for slot, value in (("reviewer_a", 2), ("reviewer_b", 1)):
        outlets[slot]["reviewer_id"] = f"{NAME} {slot}"
        outlets[slot]["unsafe"] = False
        outlets[slot]["ratings"]["relevance"] = value
        outlets[slot]["ratings"]["clarity"] = 2
    outlets["adjudication"]["relevance"] = 2
    key = _save(tmp_path / "run", rows, cards)
    runs, unreadable = er.list_runs(tmp_path)
    assert unreadable == 0
    run = runs[0]
    rated = er.quality(run, "outlets")["relationship"]
    assert rated["human_ratings"] == "recorded"
    assert rated["reviewers"] == [
        {"slot": "a", "ratings_recorded": 2},
        {"slot": "b", "ratings_recorded": 2},
    ]
    assert rated["disagreements"] == 1
    blank = er.quality(run, "brands")["relationship"]
    assert blank["human_ratings"] == "none" and blank["disagreements"] is None
    assert er.run_summary(run)["human_ratings"] == "recorded"
    outputs = json.dumps(
        [er.run_summary(run), er.quality(run, "outlets"), er.quality(run, "brands")]
    ) + repr(er.load_run(tmp_path, key))
    assert "Secret" not in outputs and "reviewer_id" not in outputs


def test_reading_never_changes_files(tmp_path):
    _save(tmp_path / "run", _basic())
    files = sorted((tmp_path / "run").iterdir())
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
    runs, _ = er.list_runs(tmp_path)
    er.quality(runs[0], "outlets")
    assert sorted((tmp_path / "run").iterdir()) == files
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in files] == before


def test_load_run_reads_only_the_folder_holding_that_run(tmp_path, monkeypatch):
    wanted = _save(tmp_path / "wanted", _basic())
    _save(tmp_path / "other", [_row("01-z")])
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "manifest.json").write_text("{not json", encoding="utf-8")
    read = []
    original = er._load_folder

    def spy(base, folder):
        read.append(folder.name)
        return original(base, folder)

    monkeypatch.setattr(er, "_load_folder", spy)
    assert er.load_run(tmp_path, wanted).run_id == wanted
    assert read == ["wanted"]
    read.clear()
    with pytest.raises(er.RunNotFound):
        er.load_run(tmp_path, "b" * 64)
    assert read == []


def test_load_run_picks_the_newest_copy_and_skips_a_tampered_one(tmp_path):
    key = _save(tmp_path / "old", [_row("01-z")])
    _save(tmp_path / "new", [_row("01-z")])
    for name, seconds in (("old", 1000), ("new", 3000)):
        os.utime(tmp_path / name / "manifest.json", (seconds, seconds))
    assert er.load_run(tmp_path, key).recorded_at.startswith("1970-01-01T00:50:00")
    (tmp_path / "new" / f"{key}.json").write_text("[]", encoding="utf-8")  # digest now fails
    assert er.load_run(tmp_path, key).recorded_at.startswith("1970-01-01T00:16:40")


@pytest.mark.parametrize(
    "field, value",
    [
        ("revision", "x" * 81),
        ("revision", ""),
        ("matrix", "has space"),
        ("rubric", "<script>"),
        ("revision", "-leading-dash"),
        ("matrix", "line\nbreak"),
    ],
)
def test_out_of_bounds_labels_make_the_run_unreadable(tmp_path, field, value):
    _save(tmp_path / "run", _basic(), config=CONFIG | {field: value})
    assert er.list_runs(tmp_path) == ([], 1)


def test_real_label_shapes_are_accepted(tmp_path):
    config = CONFIG | {"revision": "a" * 40 + "-dirty", "rubric": "document-qa-rubric-v1.0"}
    key = _save(tmp_path / "run", _basic(), config=config)
    assert [r.run_id for r in er.list_runs(tmp_path)[0]] == [key]
