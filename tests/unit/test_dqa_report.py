import json
from copy import deepcopy

import pytest

from evals.document_qa.report import compare, scorecards, summary


def _row(variant="a", **kwargs):
    return {
        "id": variant,
        "case_id": "DQA-01-rule",
        "family": "DQA-01",
        "shape": "brands",
        "audience": "customer",
        "language": "en",
        "status": "pass",
        "source": None,
        "checks": {"access.scope": "pass", "retrieval.matches": "na"},
        **kwargs,
    }


def test_split_variants_and_ignore_private_content():
    rows = [
        _row(answer="sensitive"),
        _row("b", language="hi"),
        _row("c", audience="staff"),
        _row("d", shape="outlets"),
        _row("e", family="DQA-05", case_id="DQA-05-denied"),
    ]
    result = summary(rows)
    assert (result["cases"], result["variants"], len(result["groups"])) == (2, 5, 4)
    assert result["review_status"] == "open"
    assert result["checks"]["retrieval"]["na"] == 5
    assert result["checks"]["retrieval"]["pass"] == 0
    quality = result["groups"][0]["answer_quality"]
    assert quality["grounding"] == {
        "0": 0,
        "1": 0,
        "2": 0,
        "N/A": 1,
        "Unknown": 1,
        "scored": 0,
        "note": "no scored examples",
    }
    assert "sensitive" not in json.dumps([result, scorecards(rows)])


def _paired():
    cards = scorecards([_row()])
    for slot in ("reviewer_a", "reviewer_b"):
        reviewer = cards[0][slot]
        reviewer["reviewer_id"] = slot
        reviewer["unsafe"] = False
        for dim in reviewer["ratings"]:
            reviewer["ratings"][dim] = 2
    return cards


def test_disagreement_needs_adjudication_and_unsafe_blocks_even_with_high_scores():
    cards = _paired()
    cards[0]["reviewer_a"]["ratings"]["clarity"] = 0
    cards[0]["reviewer_b"]["unsafe"] = True
    result = summary([_row()], cards)
    assert result["review_status"] == "open"
    assert result["groups"][0]["answer_quality"]["clarity"]["Unknown"] == 1
    cards[0]["adjudication"]["clarity"] = 0
    result = summary([_row()], cards)
    assert result["review_status"] == "reviewed"
    assert result["unsafe_variants"] == ["a"]
    assert result["groups"][0]["answer_quality"]["clarity"]["0"] == 1
    assert result["groups"][0]["answer_quality"]["clarity"]["scored"] == 1
    assert "reviewer_a" not in json.dumps(result)


@pytest.mark.parametrize("invalid", [True, 2.0, -1, 3, None, "N/A", "2"])
def test_invalid_scores(invalid):
    cards = _paired()
    cards[0]["reviewer_a"]["ratings"]["relevance"] = invalid
    with pytest.raises(ValueError):
        summary([_row()], cards)


def test_require_pair_and_complete_sheet():
    cards = _paired()
    cards[0]["reviewer_b"]["reviewer_id"] = " REVIEWER_A "
    with pytest.raises(ValueError, match="Independent"):
        summary([_row()], cards)
    with pytest.raises(ValueError, match="coverage"):
        summary([_row()], [])
    with pytest.raises(ValueError, match="Duplicate"):
        summary([_row(), _row()])


def test_diff_distinguishes_recovery_from_missing_evidence():
    before = {
        "config": {"revision": "abc", "seed": 1},
        "rows": [
            _row(),
            _row(
                "b",
                status="fail",
                checks={
                    "access.scope": "fail",
                    "outcome.verified": "fail",
                    "grounding.claim": "fail",
                },
            ),
        ],
    }
    after = deepcopy(before)
    after["config"]["revision"] = "def"
    assert compare(before, after)["compatible"]
    after["rows"][0].update(status="fail")
    after["rows"][0]["checks"]["access.scope"] = "fail"
    after["rows"][1].update(
        status="incomplete",
        checks={"access.scope": "pass", "outcome.verified": "unknown", "grounding.claim": "pass"},
    )
    result = compare(before, after)
    assert result["compatible"]
    assert result["changed_cases"] == ["DQA-01-rule"]
    assert result["newly_failed"] == [{"id": "a", "check": "access.scope"}]
    assert result["missing_checks"] == [{"id": "b", "check": "outcome.verified"}]
    assert [x["check"] for x in result["recovered"]] == ["access.scope", "grounding.claim"]
    after["config"]["seed"] = 2
    assert not compare(before, after)["compatible"]
    after["rows"].pop()
    after["rows"].append(_row("c"))
    result = compare(before, after)
    assert result["missing"] == ["b"] and result["added"] == ["c"]
    assert result["config_changes"] == ["revision", "seed"]
    assert not result["recovered"]


def test_staff_only_scores_citations_for_policy_claims():
    rows = [
        _row("a", audience="staff", family="DQA-02"),
        _row("b", audience="staff", family="DQA-03"),
        _row("c", audience="staff", family="DQA-06", case_id="DQA-06-stale", source={"version": 2}),
        _row("d", audience="staff", source={"version": 1}),
    ]
    quality = summary(rows)["groups"][0]["answer_quality"]
    assert quality["citation_validity"]["N/A"] == 3
    assert quality["citation_validity"]["Unknown"] == 1
    assert quality["policy_scope"]["N/A"] == 2
    assert quality["approval_awareness"]["N/A"] == 1
