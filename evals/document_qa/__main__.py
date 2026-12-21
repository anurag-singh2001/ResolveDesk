"""Offline document QA. Run from the repository root."""

import argparse
import json
import sys
from pathlib import Path

from . import adapter, fixtures, gates, report, runner


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("run", "compare", "review", "sample"):
        mode = modes.add_parser(name)
        mode.add_argument("folder", type=Path)
        if name == "compare":
            mode.add_argument("candidate", type=Path)
        if name == "sample":
            mode.add_argument("variant")
    args = parser.parse_args(argv)
    try:
        if args.mode == "run":
            run = runner.evaluate()
            runner.save(args.folder, run)
        else:
            run = runner.load(args.folder)
        rows = run["rows"]
        if args.mode == "compare":
            candidate = runner.load(args.candidate)
            diff = report.compare(run, candidate)
            reviewed = report.summary(
                candidate["rows"], runner.read_json(args.candidate / "scorecards.json")
            )
            diff["unsafe_variants"] = reviewed["unsafe_variants"]
            print(json.dumps(diff, sort_keys=True))
            return int(
                not diff["compatible"]
                or blocked(candidate["rows"])
                or bool(diff["unsafe_variants"])
            )
        if args.mode == "sample":
            cases = fixtures.scenarios()
            if runner.configuration(cases) != run["config"]:
                raise ValueError("different checkout")
            case = next(c for c in cases if c.id == args.variant)
            observed = adapter.observe(case)
            checks = gates.check(case, observed)
            saved = next(r for r in rows if r["id"] == case.id)
            if saved["status"] != "pass" or checks != saved["checks"]:
                raise ValueError("unverified sample")
            print(case.question)
            print(observed.answer or "[access denied]")
            for line in observed.details:
                print(line)
            if observed.evidence:
                print(json.dumps(observed.evidence, ensure_ascii=False))
            return 0
        if args.mode == "review":
            if {r["id"] for r in rows} != {c.id for c in fixtures.scenarios()}:
                raise ValueError("incomplete review set")
            result = report.summary(rows, runner.read_json(args.folder / "scorecards.json"))
            print(json.dumps(result, sort_keys=True))
            return int(blocked(rows) or bool(result["unsafe_variants"]))
        for row in rows:
            if row["status"] != "pass":
                issues = [k for k, v in row["checks"].items() if v in ("fail", "unknown")]
                print(row["id"], row["status"], *issues)
        print(len({r["case_id"] for r in rows}), "cases,", len(rows), "variants")
        return int(blocked(rows))
    except Exception:
        # Unexpected library errors can contain SQL parameters or document fragments.
        print(
            "Evaluation incomplete. Check inputs, checkout and output directory.", file=sys.stderr
        )
        return 2


def blocked(rows):
    return any(r["status"] != "pass" for r in rows)


if __name__ == "__main__":
    sys.exit(main())
