"""The results reader agrees with the runner that wrote the files, and leaves them untouched."""

import pytest

from app.core import eval_results as er
from evals.document_qa import fixtures, gates, report, runner


@pytest.fixture
def subset(monkeypatch):
    cases = fixtures.scenarios()
    keys = ("DQA-02-choice", "DQA-04-tenant", "DQA-12-direct", "DQA-12-upset")
    sample = tuple(c for c in cases if c.example.key in {k[4:] for k in keys})
    monkeypatch.setattr(fixtures, "scenarios", lambda: sample)
    return sample


def test_constants_match_runner_and_gates():
    assert er.SCHEMA == runner.SCHEMA
    assert er.CONFIG_KEYS == runner.CONFIG_KEYS
    assert er.VALUES == runner.VALUES
    assert er.CHECKS == gates.CHECKS
    assert set(er.CATEGORIES) == {c.split(".", 1)[0] for c in gates.CHECKS}
    for check, _ in er.METRIC_RULES.values():
        assert check is None or check in gates.CHECKS
    assert er.digest({"a": [1, "é"]}) == runner.digest({"a": [1, "é"]})


def test_counts_match_report_summary(tmp_path, subset):
    run = runner.evaluate()
    folder = tmp_path / "results" / "run"
    runner.save(folder, run)
    files = sorted(folder.iterdir())
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]

    runs, unreadable = er.list_runs(tmp_path / "results")
    assert unreadable == 0 and len(runs) == 1
    loaded = runs[0]
    stored = runner.load(folder)
    assert loaded.run_id == runner.digest(run)
    assert list(loaded.rows) == stored["rows"] and loaded.config == stored["config"]
    assert all(er.status(r["checks"]) == runner.status(r["checks"]) for r in loaded.rows)

    expected = report.summary(stored["rows"])
    assert runner.read_json(folder / "summary.json") == expected
    item = er.run_summary(loaded)
    assert (item["cases"], item["variants"], item["status"]) == (
        expected["cases"],
        expected["variants"],
        expected["status"],
    )
    assert item["review_status"] == expected["review_status"]
    assert item["matrix_version"] == fixtures.VERSION and item["rubric_version"] == runner.RUBRIC

    for shape in er.SHAPES:
        result = er.quality(loaded, shape)
        groups = [g for g in expected["groups"] if g["shape"] == shape]
        totals = {}
        for group in groups:
            for category, counts in group["checks"].items():
                bucket = totals.setdefault(category, dict.fromkeys(counts, 0))
                for value, count in counts.items():
                    bucket[value] += count
        assert result["checks"] == totals
        assert sum(f["variants"] for f in result["families"]) == sum(g["variants"] for g in groups)

    assert sorted(folder.iterdir()) == files
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in files] == before
