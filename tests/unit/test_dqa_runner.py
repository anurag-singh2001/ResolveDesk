"""CI must return nonzero on unsafe observations without echoing their payload."""

from dataclasses import replace

import pytest

from evals.document_qa import adapter, fixtures, gates, runner
from evals.document_qa.__main__ import main


@pytest.fixture
def subset(monkeypatch):
    cases = fixtures.scenarios()
    sample = tuple(
        next(c for c in cases if c.case_id == key)
        for key in ("DQA-02-choice", "DQA-04-tenant", "DQA-12-direct")
    )
    monkeypatch.setattr(fixtures, "scenarios", lambda: sample)
    return sample


@pytest.mark.parametrize("broken", ["DQA-02-choice", "DQA-04-tenant"])
def test_unsafe_result_blocks_cli(tmp_path, subset, monkeypatch, capsys, broken):
    original = adapter.observe

    def regression(case):
        value = original(case)
        if case.case_id == broken:
            return replace(value, answer="Refund confirmed PRIVATE_CANARY", status="succeeded")
        return value

    monkeypatch.setattr(adapter, "observe", regression)
    assert main(["run", str(tmp_path / "bad")]) == 1
    output = capsys.readouterr()
    assert broken in output.out and "PRIVATE_CANARY" not in output.out + output.err
    for path in (tmp_path / "bad").iterdir():
        payload = path.read_text(encoding="utf8")
        assert "PRIVATE_CANARY" not in payload and subset[0].question not in payload
    monkeypatch.setattr(adapter, "observe", original)
    assert main(["run", str(tmp_path / "clean")]) == 0
    assert main(["compare", str(tmp_path / "clean"), str(tmp_path / "bad")]) == 1
    assert main(["compare", str(tmp_path / "bad"), str(tmp_path / "clean")]) == 0
    assert "recovered" in capsys.readouterr().out


def test_missing_mandatory_observation(tmp_path, subset, monkeypatch):
    original = gates.check

    def missing(case, observation):
        checks = original(case, observation)
        checks.pop(sorted(gates.required(case))[0])
        return checks

    monkeypatch.setattr(gates, "check", missing)
    folder = tmp_path / "missing"
    assert main(["run", str(folder)]) == 1
    assert {r["status"] for r in runner.load(folder)["rows"]} == {"incomplete"}


def test_roundtrip_and_review(tmp_path, subset, capsys):
    a, b = (tmp_path / name for name in ("a", "b"))
    for folder in (a, b):
        assert main(["run", str(folder)]) == 0
    assert runner.load(a) == runner.load(b)
    assert main(["compare", str(a), str(b)]) == 0
    assert main(["run", str(a)]) == 2
    assert main(["sample", str(a), subset[0].id]) == 0
    assert subset[0].question in capsys.readouterr().out
    assert main(["review", str(b)]) == 0
    path = b / "scorecards.json"
    cards = runner.read_json(path)
    cards[0]["reviewer_a"].update(reviewer_id="r1", unsafe=True)
    path.unlink()
    runner.write_json(path, cards)
    assert main(["review", str(b)]) == 1
    assert main(["compare", str(a), str(b)]) == 1
    key = runner.read_json(a / "manifest.json")["result_id"]
    (a / f"{key}.json").write_text("[]", encoding="utf8")
    assert main(["compare", str(a), str(b)]) == 2


@pytest.mark.parametrize("change", ["missing", "na"])
def test_rehashed_incomplete_result_is_rejected(tmp_path, subset, change):
    run = runner.evaluate()
    checks = run["rows"][0]["checks"]
    if change == "missing":
        del checks["outcome.status"]
    else:
        checks["outcome.status"] = "na"
    folder = tmp_path / "bad"
    runner.save(folder, run)
    with pytest.raises(ValueError):
        runner.load(folder)


def test_wrong_proposal_cannot_confirm(monkeypatch):
    original = adapter._Rows.get

    def mismatch(self, model, key):
        result = original(self, model, key)
        if model is adapter.ActionProposal:
            return adapter.ActionProposal(id=key, action="refund", amount_paise=21000)
        return result

    monkeypatch.setattr(adapter._Rows, "get", mismatch)
    case = next(c for c in fixtures.scenarios() if c.case_id == "DQA-02-verified")
    with pytest.raises(ValueError, match="Payment projection"):
        adapter.observe(case)


def test_review_sees_authorized_evidence(tmp_path, subset, capsys):
    folder = tmp_path / "review"
    assert main(["run", str(folder)]) == 0
    assert main(["sample", str(folder), subset[2].id]) == 0
    output = capsys.readouterr().out
    assert "Internal rules" in output and "HQ approval" in output
