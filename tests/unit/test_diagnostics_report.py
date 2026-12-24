"""S19.1d synthetic diagnostics report: labels, gaps, separation of runs, no artifact drift."""

import pytest

from app.core.diagnostics import Event
from evals.diagnostics import model, report
from evals.diagnostics.__main__ import main
from evals.document_qa import fixtures, runner

TRACE = "a" * 32
OTHER = "b" * 32
_n = iter(range(1, 10**6))


def ev(stage, result="ok", attempt=1, *, trace=TRACE, parent=None, elapsed=10, step=None):
    step = step or f"{next(_n):032x}"
    return Event(trace, step, parent, attempt, stage, result, "none", elapsed)


def _reference(planned, events):
    if len({e.trace_id for e in events}) > 1:
        raise ValueError("unrelated runs")
    if not events:
        return "Unknown" if planned else "N/A"
    ordered = sorted(enumerate(events), key=lambda p: (p[1].attempt, p[0]))
    final = ordered[-1][1].result
    if final in ("wait", "pending"):
        return "Wait"
    if final in ("error", "rejected", "denied"):
        return "Failed"
    if final == "unknown":
        return "Unknown"
    if final == "recovered" or any(e.result in ("error", "unknown") for _, e in ordered[:-1]):
        return "Recovered"
    return "Ok"


@pytest.fixture
def reference_label_stage(monkeypatch):
    monkeypatch.setattr(model, "label_stage", _reference)
    return _reference


@pytest.fixture
def subset(monkeypatch):
    cases = fixtures.scenarios()
    sample = tuple(
        next(c for c in cases if c.case_id == key)
        for key in ("DQA-02-verified", "DQA-04-tenant", "DQA-06-resume", "DQA-10-deadline")
    )
    monkeypatch.setattr(fixtures, "scenarios", lambda: sample)
    return sample


class TestLabelStage:
    pytestmark = pytest.mark.xfail(
        raises=NotImplementedError, strict=False, reason="learner exercise"
    )

    def test_unplanned_without_events_is_not_applicable(self):
        assert model.label_stage(False, ()) == "N/A"

    def test_planned_without_events_is_unknown(self):
        assert model.label_stage(True, ()) == "Unknown"

    @pytest.mark.parametrize("result", ["wait", "pending"])
    def test_waiting_last_event_is_wait(self, result):
        assert model.label_stage(True, (ev("request"), ev("request", result, 2))) == "Wait"

    def test_error_then_ok_is_recovered(self):
        events = (ev("provider", "error", 1), ev("provider", "ok", 2))
        assert model.label_stage(True, events) == "Recovered"

    @pytest.mark.parametrize("result", ["error", "rejected"])
    def test_final_error_is_failed(self, result):
        assert model.label_stage(True, (ev("provider"), ev("provider", result, 2))) == "Failed"

    def test_all_ok_is_ok(self):
        assert model.label_stage(True, (ev("access"), ev("access"))) == "Ok"

    def test_two_traces_raise(self):
        with pytest.raises(ValueError):
            model.label_stage(True, (ev("access"), ev("access", trace=OTHER)))

    def test_missing_elapsed_does_not_change_label(self):
        timed = model.label_stage(True, (ev("access", elapsed=5),))
        assert model.label_stage(True, (ev("access", elapsed=None),)) == timed == "Ok"


def _row(r, stage):
    return next(s for s in r.stages if s.stage == stage)


def test_recovered_timeout_stays_visible(reference_label_stage):
    root = ev("request")
    events = (
        ev("provider", "error", 1, parent=root.step_id),
        ev("provider", "ok", 2, parent=root.step_id),
        root,
    )
    r = report.build("v", events, "Unknown", {"request": True, "provider": True})
    assert _row(r, "provider").label == "Recovered" and _row(r, "provider").attempts == 2
    assert r.first_failure is None and r.last_success == "provider"


def test_pending_review_is_wait_not_failure(reference_label_stage):
    root = ev("request", "pending")
    events = (ev("access", parent=root.step_id), root)
    r = report.build("v", events, "not confirmed", {"request": True, "access": True})
    assert r.waits == ("request",) and r.first_failure is None and r.last_success == "access"


def test_missing_observation_unknown_and_unused_step_na(reference_label_stage):
    r = report.build(
        "v", (ev("request"),), "Unknown", {"request": True, "policy": True, "referral": False}
    )
    assert _row(r, "policy").label == "Unknown" and _row(r, "referral").label == "N/A"
    assert model.Gap("lost_observation", "policy") in r.gaps
    assert all(g.stage != "referral" for g in r.gaps)


def test_missing_elapsed_is_unknown_never_zero(reference_label_stage):
    r = report.build("v", (ev("access", elapsed=None),), "Unknown", {"access": True})
    row = _row(r, "access")
    assert row.elapsed_us is None and row.elapsed == "Unknown"
    assert model.Gap("missing_timing", "access") in r.gaps
    assert "elapsed=0" not in "\n".join(report.render([r]))


def test_interrupted_sequence_labels_gap_without_cause(reference_label_stage):
    # Parent span never arrived: label the gap, infer no failure and no duration.
    orphan = ev("policy", parent="c" * 32, elapsed=None)
    r = report.build("v", (orphan,), "Unknown", {"request": True, "policy": True})
    assert model.Gap("missing_link", "policy") in r.gaps
    assert model.Gap("lost_observation", "request") in r.gaps
    assert r.first_failure is None
    assert _row(r, "request").elapsed_us is None and _row(r, "policy").elapsed_us is None


def test_resume_gap_marker_is_missing_link(reference_label_stage):
    marker = Event(TRACE, "d" * 32, None, 1, "resume", "unknown", "gap", None)
    r = report.build("v", (marker,), "Unknown", {"resume": True})
    assert model.Gap("missing_link", "resume") in r.gaps and _row(r, "resume").label == "Unknown"


def test_unrelated_runs_never_combined(reference_label_stage):
    events = (ev("request"), ev("request", "error", trace=OTHER))
    with pytest.raises(ValueError):
        report.build("v", events, "Unknown")
    capture = report.Capture(events, 0, "confirmed")
    first, second = report.explain({"v": capture}, cases=())
    assert first.variant_id == "v run 1/2" and second.variant_id == "v run 2/2"
    assert first.final_verified == "Unknown" and second.final_verified == "confirmed"
    assert first.last_success == "request" and second.first_failure == "request"


def test_first_failure_and_last_success_are_separate(reference_label_stage):
    root = ev("request", "error")
    events = (ev("access", parent=root.step_id), ev("policy", "error", parent=root.step_id), root)
    r = report.build("v", events, "confirmed")
    assert r.first_failure == "request" and r.last_success == "access"
    assert r.final_verified == "confirmed"


def test_dropped_events_are_a_lost_observation(reference_label_stage):
    r = report.build("v", (ev("request"),), "Unknown", dropped=3)
    assert model.Gap("lost_observation", "collector") in r.gaps


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("succeeded", "confirmed"),
        ("failed", "not confirmed"),
        ("pending_review", "not confirmed"),
        ("unknown", "Unknown"),
        (None, "Unknown"),
    ],
)
def test_final_outcome_comes_from_observation(status, expected):
    observation = type("O", (), {"status": status})()
    assert report.verified(observation) == expected


def test_replay_reads_application_state_and_writes_nothing(
    reference_label_stage, subset, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    captured = report.replay()
    assert set(captured) == {c.id for c in subset}
    assert list(tmp_path.iterdir()) == []
    by_case = {c.case_id: captured[c.id] for c in subset}
    assert by_case["DQA-02-verified"].final_verified == "confirmed"
    assert by_case["DQA-04-tenant"].final_verified == "Unknown"
    reports = report.explain(captured)
    text = "\n".join(report.render(reports))
    for case in subset:
        assert case.question not in text
    denied = next(r for r in reports if r.variant_id.startswith("DQA-04-tenant"))
    assert denied.first_failure == "request" and _row(denied, "access").label == "N/A"
    review = next(r for r in reports if r.variant_id.startswith("DQA-10-deadline"))
    assert review.waits == ("request",) and _row(review, "referral").label == "Ok"
    # A resumed variant asks twice: two separate runs, never merged.
    resumed = [r.variant_id for r in reports if r.variant_id.startswith("DQA-06-resume")]
    assert resumed == [f"{subset[2].id} run 1/2", f"{subset[2].id} run 2/2"]


def test_cli_prints_report(reference_label_stage, subset, capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert subset[0].id in out and out.strip().endswith("runs")


def test_sprint18_artifacts_byte_identical_around_replay(reference_label_stage, tmp_path):
    names = lambda folder: sorted(p.name for p in folder.iterdir())  # noqa: E731
    first, second = tmp_path / "first", tmp_path / "second"
    runner.save(first, runner.evaluate())
    report.explain(report.replay())
    runner.save(second, runner.evaluate())
    key = runner.read_json(first / "manifest.json")["result_id"]
    expected = sorted([f"{key}.json", "summary.json", "scorecards.json", "manifest.json"])
    assert names(first) == names(second) == expected
    for name in expected:
        assert (first / name).read_bytes() == (second / name).read_bytes()
