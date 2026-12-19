"""Handbook checks use source definitions and require no running services."""

import pytest

from scripts.developer_docs import LOG, changed_paths, needs_log, schema_reference


@pytest.mark.parametrize(
    "path",
    ["app/rag/search.py", "web/src/App.tsx", "migrations/versions/change.py", "tenants/a/x.md"],
)
def test_implementation_needs_entry(path):
    assert needs_log({path, "docs/EPICS.md"})
    assert not needs_log({path, LOG})


def test_documentation_and_test_only_changes():
    assert not needs_log({"docs/EPICS.md", "web/src/pages/A.test.tsx", "tests/unit/x.py"})


def test_compare_only_full_commit_ids():
    with pytest.raises(ValueError):
        changed_paths("--stat")


def test_dictionary_covers_all_mapped_tables():
    from app.core.models import Base

    text = schema_reference()
    assert "## policy_chunks\n" in text
    assert text.count("\n## ") == len(Base.metadata.tables)
    for name in Base.metadata.tables:
        assert f"## {name}\n" in text
    assert "postgresql://" not in text
