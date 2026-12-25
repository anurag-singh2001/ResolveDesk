"""Controlled benchmark runner. Run from the repository root.

    python -m evals.benchmark run [OUT] --stub [--variant-set full-v1] [--role main]
    python -m evals.benchmark run [OUT] --live --role classifier --provider groq [--model M]
    python -m evals.benchmark run [OUT] --live --provider gemini [--temperature unset]
        [--thinking-level low]

--temperature (unset or 0-2) and --thinking-level (default, minimal, low, medium, high) set the
Gemini knobs for this run only and are recorded in the run config; they need a Gemini or stub
candidate. Without them the run uses the settings (today: temperature 0.0, no thinking level).

OUT is the results folder (default: BENCHMARK_RESULTS_DIR); the run goes to OUT/runs/<id>/.
Live runs need all of: --live, RESOLVEDESK_BENCHMARK_LIVE=1, APP_ENV other than prod, and no CI
variable. Otherwise the command stops with "live disabled" and sends nothing.
"""

import argparse
import dataclasses
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from app.config import Settings, get_settings
from evals.benchmark import candidates, labels, manifest, runner
from evals.benchmark.stub import STUB, STUB_MODELS

LIVE_ENV = "RESOLVEDESK_BENCHMARK_LIVE"
# Allowlist, not "anything but prod": an unexpected name (staging, production...) is refused.
LIVE_APP_ENVS = frozenset({"dev", "test", "local"})
# Windows refuses paths over 260 characters unless long paths are enabled; keep a margin.
MAX_WINDOWS_PATH = 250
_HEX64_LEN = 64


def longest_output_path(out: Path) -> int:
    """Length of the longest file a run writes: OUT/runs/<result_id>/<result_id>.json."""
    return len(str(Path(out).absolute() / "runs" / ("0" * _HEX64_LEN) / f"{'0' * _HEX64_LEN}.json"))


def current_os_name() -> str:
    """The platform name used by the path check. Tests patch this function, never the global
    `os.name`: setting `os.name = "nt"` on Linux makes pathlib build Windows paths and fail."""
    return os.name


def output_path_error(out: Path, os_name: str | None = None) -> str | None:
    """A message when the run's files would not fit on Windows, else None. Checked before any
    provider call, so a long OUT never spends a request and then fails to save its result."""
    if (os_name or current_os_name()) != "nt":
        return None
    length = longest_output_path(out)
    if length <= MAX_WINDOWS_PATH:
        return None
    return (
        f"Output folder too deep: the run would write a {length}-character path "
        f"(limit {MAX_WINDOWS_PATH} on Windows). Choose a shorter OUT folder."
    )


def live_allowed(env: Mapping[str, str], settings: Settings) -> bool:
    return env.get(LIVE_ENV) == "1" and settings.app_env in LIVE_APP_ENVS and "CI" not in env


def main(argv=None, env: Mapping[str, str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.benchmark",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    modes = parser.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("run")
    run.add_argument("out", nargs="?", type=Path)
    kind = run.add_mutually_exclusive_group(required=True)
    kind.add_argument("--stub", action="store_true")
    kind.add_argument("--live", action="store_true")
    run.add_argument("--variant-set", choices=labels.VARIANT_SETS)
    run.add_argument("--role", choices=("main", "classifier"), default="main")
    run.add_argument("--provider", choices=candidates.LIVE_PROVIDERS)
    run.add_argument("--model")
    run.add_argument("--stub-model", choices=STUB_MODELS, default=STUB)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--temperature", metavar="unset|FLOAT")
    run.add_argument("--thinking-level", choices=candidates.GEMINI_THINKING_LEVELS)
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    settings = settings or get_settings()

    out = args.out
    if out is None and settings.benchmark_results_dir:
        out = Path(settings.benchmark_results_dir)
    if out is None:
        print("No output folder: pass OUT or set BENCHMARK_RESULTS_DIR", file=sys.stderr)
        return 2
    if (error := output_path_error(out)) is not None:
        print(error, file=sys.stderr)
        return 2
    reason = None
    if args.stub:
        candidate = candidates.stub(settings, args.role, args.stub_model, args.seed)
        variant_set = args.variant_set or labels.FULL
    else:
        if not live_allowed(env, settings):
            print("live disabled", file=sys.stderr)
            return 2
        if not args.provider:
            print("--live needs --provider", file=sys.stderr)
            return 2
        candidate, reason = candidates.resolve(
            settings, args.role, args.provider, args.model, env=env
        )
        candidate = dataclasses.replace(candidate, seed=args.seed)
        # Live runs default to core-v1, which stays inside free-tier limits.
        variant_set = args.variant_set or labels.CORE
    if args.temperature is not None or args.thinking_level is not None:
        if candidate.provider not in candidates.GEMINI_KNOB_PROVIDERS:
            print("--temperature and --thinking-level apply to Gemini only", file=sys.stderr)
            return 2
        try:
            temperature = (
                candidates.parse_temperature(args.temperature)
                if args.temperature is not None
                else candidate.settings.gemini_temperature
            )
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        level = args.thinking_level or candidate.settings.gemini_thinking_level
        candidate = candidates.with_gemini_knobs(candidate, temperature, level)
    result, rows = runner.run(candidate, variant_set, reason=reason)
    folder = manifest.write(out, result, rows)
    print(json.dumps({"result_id": result["result_id"], "folder": folder.name,
                      **{k: result["status"][k] for k in ("state", "reason")}}))  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
