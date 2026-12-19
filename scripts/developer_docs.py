"""Build the local handbook reference from declared metadata. No database or model calls."""

import argparse
import os
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "developer"
LOG = "docs/developer/work-log.md"


def schema_reference() -> str:
    from sqlalchemy.dialects import postgresql

    from app.core.models import Base

    tables = Base.metadata.tables
    dialect = postgresql.dialect()
    rows = [
        "# Data dictionary",
        "",
        f"All {len(tables)} mapped tables from `app/core/models.py`. "
        "This describes the ORM. Read the migrations for triggers, views, grants, "
        "row policies and tables created outside the ORM. No live records are read.",
        "",
    ]
    for name, table in sorted(tables.items()):
        rows += [
            f"## {name}",
            "",
            "| Column | PostgreSQL type | Required | References |",
            "|---|---|---|---|",
        ]
        for col in table.columns:
            targets = ", ".join(sorted(f"`{fk.target_fullname}`" for fk in col.foreign_keys))
            kind = col.type.compile(dialect=dialect)
            required = "Primary key" if col.primary_key else "No" if col.nullable else "Yes"
            rows.append(f"| `{col.name}` | `{kind}` | {required} | {targets or '—'} |")
        rows.append("")
        for constraint in sorted(
            table.foreign_key_constraints, key=lambda c: (c.name or "", tuple(c.column_keys))
        ):
            if len(constraint.columns) > 1:
                local = ", ".join(constraint.column_keys)
                remote = ", ".join(e.column.name for e in constraint.elements)
                rows.append(f"- `({local})` → `{constraint.referred_table.name} ({remote})`")
        rows.append("")
    return "\n".join(rows).rstrip() + "\n"


def api_reference() -> str:
    from app.main import app

    groups = defaultdict(list)
    for path, methods in sorted(app.openapi()["paths"].items()):
        for method, operation in sorted(methods.items()):
            if method not in {"get", "post", "put", "delete", "patch", "head", "options"}:
                continue
            tag = (operation.get("tags") or ["Service"])[0]
            summary = operation["summary"].replace("|", "\\|")
            groups[tag].append(f"| `{method.upper()}` | `{path}` | {summary} |")
    count = sum(len(group) for group in groups.values())
    rows = [
        "# HTTP endpoints",
        "",
        f"All {count} OpenAPI operations in the test configuration. "
        "Availability depends on environment, feature flags and permissions. "
        "Admin demo endpoints are development and test only. Platform routes require "
        "separate setup. Use the API server's `/docs` for parameters and response models.",
        "",
    ]
    for tag, endpoints in sorted(groups.items()):
        rows += [f"## {tag}", "", "| Method | Path | Operation |", "|---|---|---|", *endpoints, ""]
    return "\n".join(rows).rstrip() + "\n"


def changed_paths(base: str) -> set[str]:
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("Use a full commit SHA as the comparison base")
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return set(result.stdout.decode("utf-8", errors="replace").split("\0"))


def needs_log(paths: set[str]) -> bool:
    implementations = (
        "app/",
        "web/src/",
        "web/vite.config.ts",
        "web/developerActivity.ts",
        "migrations/",
        "evals/",
        "simulator/",
        "mocks/",
        "verticals/",
        "tenants/",
        "ui/",
        "scripts/",
    )
    return LOG not in paths and any(
        path.startswith(implementations)
        and not path.startswith("web/src/test/")
        and ".test." not in path
        for path in paths
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify without writing")
    parser.add_argument("--base", help="Check a committed change set for a work log update")
    args = parser.parse_args()
    os.environ.update(
        APP_ENV="test",
        ENV_FILE=os.devnull,
        MOCK_STATE_FILE="",
        SCHEDULER_ENABLED="false",
        ERROR_LOG_ENABLED="false",
    )
    files = {"schema.md": schema_reference(), "api.md": api_reference()}
    failed = False
    for filename, expected in files.items():
        path = DOCS / filename
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                print(f"Stale {filename}. Run uv run python -m scripts.developer_docs")
                failed = True
        else:
            DOCS.mkdir(parents=True, exist_ok=True)
            path.write_text(expected, encoding="utf-8", newline="\n")
    if args.base and args.base != "0" * 40 and needs_log(changed_paths(args.base)):
        print(f"Implementation changed. Add the change, evidence and next step to {LOG}.")
        failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
