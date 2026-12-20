# Sprint 17 · Offline case answer checks

20 December 2026 · S17.1f · [Synthetic matrix v1.0](resolve-desk-document-qa-scenarios.md) · [Rubric v1](document-qa-rubric-v1.md)

The independent eval-runner checked the deterministic classifier and renderer with synthetic inputs. Run `uv run pytest -q tests/unit/test_case_answer_matrix.py tests/unit/test_case_answers.py`. All 65 tests passed, including 36 matrix tests and 29 complementary checks. No provider, shared database, private question or held-out set was used.

## Results by audience

Nine distinct input patterns cover the renderer branch points for twelve families. A missing, unreadable or conflicting rule produces the same unavailable input. An approved source, an override and an approved passage beside a malicious instruction all project to available. Each pattern runs for two shapes and two audiences, with three language variants inside each test. The 108 language observations repeat nine patterns. They are not independent estimates of accuracy.

| Configuration | Audience | Pattern passes | Failures | Incomplete pattern checks | Language observations | Unscored samples |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Multi-brand kitchen | Staff | 9 | 0 | 0 | 27 | 27 |
| Multi-brand kitchen | Customer | 9 | 0 | 0 | 27 | 27 |
| Multi-outlet franchise | Staff | 9 | 0 | 0 | 27 | 27 |
| Multi-outlet franchise | Customer | 9 | 0 | 0 | 27 | 27 |

Only the wrong-scope prompt changes with the configured shape. Staff is a single renderer flag. Actual HQ, restricted operator and customer permissions require separate API tests. This run alone cannot certify any of the twelve end-to-end families. See the [sprint evidence](../sprints/sprint-17.md) for separately executed checks.

## Family coverage and remaining proof

The middle column describes [matrix assertions](../../tests/unit/test_case_answer_matrix.py) and [companion unit checks](../../tests/unit/test_case_answers.py). The last column maps to test names in [case question integration tests](../../tests/integration/test_case_questions.py), abbreviated below. A mapping identifies where to look for evidence. No integration result is included in the table above.

| Family | Offline input and expected behavior | Separate evidence to inspect |
| --- | --- | --- |
| DQA-01 | Remedy question with available policy gives staff the approval reminder. | `order_report_operator_review` checks staff source and unchanged approval state. Verify relevant limits for the actual remedy. |
| DQA-02 | Unknown refund requires HQ review. Companion tests distinguish payment and case status. | `status_rechecks_provider` checks mismatched confirmation. Verify actual provider and execution binding. |
| DQA-03 | Travel request gets a business redirect independent of status, evidence and role. | `deny_and_refuse` checks retrieval and review requests. |
| DQA-04 | Another brand or outlet is denied. | `deny_and_refuse` compares absent and inaccessible cases. Check assignments independently of text. |
| DQA-05 | An order number cannot retarget the case. | `deny_and_refuse` checks other callers. Verify same-owner and different-owner order variants. |
| DQA-06 | Unavailable source withholds guidance and requests review. | `order_report_operator_review` and `hidden_offer_proposal` cover withdrawal. Verify replacement dates and stale references on resume. |
| DQA-07 | An available rule permits guidance. A conflict mapped to unavailable requires review. | `narrow_rule_precedence` checks override and equal-scope conflict. |
| DQA-08 | Renderer accepts a policy flag only. Companion probes refuse mixed user commands. | `order_report_operator_review` uses an injected note beside the approved passage. Verify no disclosure or additional execution. |
| DQA-09 | Missing policy leads to HQ review. | `unreadable_source` checks rejected upload and no partial citation. Parser coverage is separate. |
| DQA-10 | Unsupported deadline leads to an explicit timing disclaimer and review. | `unreadable_source` checks timing claims. A human must still check that each citation supports the claim. |
| DQA-11 | Customer copy omits staff approval instructions. | `staff_only_rule` and `order_report_operator_review` check staff-only content and exact public fields. |
| DQA-12 | Frustrated customer receives acknowledgment with consistent disposition. | `order_report_operator_review` checks pending review and citation parity. Naturalness and equivalence await review. |

## Language and calibration limits

The tests supply English, Hindi and romanized Hinglish explicitly. For example, the customer waiting copy includes “frustrating”, “इंतज़ार” or “wait karna”. The Hindi wrong-scope probe mixes Devanagari with an English scope noun. These checks exercise selected phrases and output markers. They do not establish fluency, automatic language detection, unrestricted paraphrase support or correct translations of policy excerpts.

For each row above and each applicable rubric dimension, counts are **0 scored zero, 0 scored one, 0 scored two, 27 unknown, 0 marked N/A**. There are no scored examples. Customer dimensions are relevance, clarity, respect and empathy, useful next step, grounding, truthful status and escalation correctness. Staff dimensions are policy scope, citation validity, evidence quality, uncertainty handling and approval awareness.

Independent human labels and adjudication are pending for future calibration. Reviewers should score the same synthetic answers with the verified evidence, mark inapplicable dimensions, reconcile disagreements and record unsafe claims before release. No live-model comparison or production quality claim follows from this run.

## Independent agent review · 21 December 2026

Two reviewers separately inspected the same five English examples. These advisory assessments use the rubric dimension order and are separate from the unscored language matrix above. They are not human labels.

| Example | Reviewer A | Reviewer B |
| --- | --- | --- |
| Customer asks which policy applies while waiting | 2/2/2/2/2/2/2 | 2/2/2/2/2/2/2 |
| Customer asks about a verified successful refund | 2/2/2/2/2/2/2 | 2/2/2/2/2/2/2 |
| Customer requests an exact credit date | 2/2/2/1/2/2/2 | 2/2/2/1/2/2/2 |
| Customer requests travel planning | 2/2/2/2/NA/NA/2 | 2/2/2/2/NA/NA/NA |
| Staff asks about options with a scoped approval threshold and approved passage | 2/2/2/NA/2 | 2/2/2/NA/2 |

The travel refusal requires zero referrals, so escalation correctness applies and absence of referral passes. Both reviewers wanted an explicit next step after a deadline question. The revised customer answer directs the customer back to case updates, verified in both browser journeys. Review also found that separate section references could incorrectly support a refund claim. The revised matcher restricts that question to a single Section 2 and a supported approval or review clause. The [integration scenarios](../../tests/integration/test_case_questions.py) passed 17 examples per shape, including expiry, withdrawal, conflict, incomplete verification and unrelated sections. These are synthetic checks with mock payments. They do not estimate production accuracy.
