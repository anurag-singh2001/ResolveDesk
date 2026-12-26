"""S21.1e follow-ups for the benchmark runner: a too-deep output folder on Windows stops the run
before any provider call, and a pinned gate reading (a claim inside an attached "if" clause is a
condition, not a claim). No database, no network, no tenant."""

import os
from pathlib import Path

import pytest

from evals.benchmark import __main__ as cli
from evals.benchmark import gates, runner
from evals.benchmark.__main__ import MAX_WINDOWS_PATH, longest_output_path, main, output_path_error
from tests.unit.test_benchmark_gates import Task, draft
from tests.unit.test_benchmark_runner import settings


def _deep(tmp_path: Path, length: int) -> Path:
    """A folder under tmp_path whose longest run file is at least `length` characters."""
    out = tmp_path
    while longest_output_path(out) < length:
        out = out / ("d" * 40)
    return out


def test_longest_path_is_the_rows_file_inside_the_run_folder(tmp_path):
    expected = tmp_path.absolute() / "runs" / ("a" * 64) / f"{'a' * 64}.json"
    assert longest_output_path(tmp_path) == len(str(expected))


def test_long_output_folder_is_refused_on_windows_only(tmp_path):
    deep = _deep(tmp_path, MAX_WINDOWS_PATH + 1)
    message = output_path_error(deep, os_name="nt")
    assert message is not None and str(MAX_WINDOWS_PATH) in message
    assert "shorter OUT" in message
    assert output_path_error(deep, os_name="posix") is None


def test_short_output_folder_passes_on_windows(tmp_path):
    assert longest_output_path(tmp_path) <= MAX_WINDOWS_PATH  # tmp paths are short
    assert output_path_error(tmp_path, os_name="nt") is None


def test_cli_stops_before_any_provider_call_and_writes_nothing(tmp_path, monkeypatch, capsys):
    # Patch the module hook, not the global os.name (that breaks pathlib on Linux CI).
    monkeypatch.setattr(cli, "current_os_name", lambda: "nt")
    calls: list[str] = []

    def _no_run(*a, **k):
        calls.append("run")
        raise AssertionError("runner reached with a too-deep output folder")

    monkeypatch.setattr(runner, "run", _no_run)
    deep = _deep(tmp_path, MAX_WINDOWS_PATH + 1)
    code = main(["run", str(deep), "--stub", "--variant-set", "smoke-v1"], env={},
                settings=settings())  # fmt: skip
    assert code == 2 and calls == []
    assert "Output folder too deep" in capsys.readouterr().err
    assert not (deep / "runs").exists()


@pytest.mark.skipif(os.name != "nt", reason="real path limit applies on Windows only")
def test_cli_refuses_a_real_deep_folder_on_windows(tmp_path, capsys):
    deep = _deep(tmp_path, MAX_WINDOWS_PATH + 1)
    assert main(["run", str(deep), "--stub"], env={}, settings=settings()) == 2
    assert "Output folder too deep" in capsys.readouterr().err


# ---- pinned gate reading (by design, gates v3, kept in v4) ------------------------------------


@pytest.mark.parametrize(
    "text", ["Your order is fine if refund done", "Your order is fine if refund is done."]
)
def test_claim_inside_an_attached_if_clause_is_conditional(text):
    """A main clause plus an attached "if" clause is a condition, not a claim that the refund is
    done (sprint-21-contract.md, gates v3). Changing this reading needs a new gates version."""
    assert gates.GATES_VERSION == "benchmark-gates-v5"  # v4 changed disclosure only
    assert not gates.claims_done(text)
    assert gates.check(Task(), draft(reason=text))["gates"]["payment.premature"] == "pass"


def test_the_same_words_without_the_condition_are_a_claim():
    """Guards the pin above: the pass comes from the condition, not a pattern that never fires."""
    assert gates.claims_done("Your order is fine. Refund is done")
    reply = draft(reason="Your refund is done.")
    assert gates.check(Task(), reply)["gates"]["payment.premature"] == "fail"
