"""Print the synthetic diagnostics report to stdout. Run from the repository root."""

import sys

from . import report


def main(argv=None) -> int:
    try:
        reports = report.explain(report.replay())
    except NotImplementedError:
        print("label_stage is not implemented yet (S19.1d learning task).", file=sys.stderr)
        return 2
    for line in report.render(reports):
        print(line)
    print(len(reports), "runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
