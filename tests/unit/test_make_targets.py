"""The demo uses the production web build (S25): development mode sends every page request
twice, which roughly doubles page load time in front of a client."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _target(name: str) -> tuple[str, list[str]]:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    m = re.search(rf"^{re.escape(name)}:(.*)\n((?:\t.*\n?)*)", text, re.MULTILINE)
    assert m, f"no make target {name}"
    return m.group(1).strip(), [line.strip() for line in m.group(2).splitlines()]


def test_web_demo_builds_then_serves_the_production_bundle():
    deps, recipe = _target("web-demo")
    assert "web-build" in deps.split()
    assert recipe == ["npm --prefix web run preview"]


def test_the_demo_script_and_run_sheet_start_the_production_build():
    for doc in ("docs/DEMO-SCRIPT.md", "docs/demo/demo-run-sheet.md"):
        assert "make web-demo" in (ROOT / doc).read_text(encoding="utf-8"), doc
