# Sprint 18 · Measuring whether case answers can be trusted

**Closed 21 December 2026 · E20 · 26/26 points verified on test**

**Goal** — Before releasing a change, show whether it makes answers less accurate, less helpful or less safe for customers and staff, and identify exactly which scenario changed.

## Owner overview

A customer selects a ₹210 refund. At first the answer must say review is pending. Approval can then mean processing. Confirmation requires a successful payment result verified against the provider. If the business rejects the request, no success claim is allowed. Repeat those branches with synthetic facts. A polite but premature confirmation blocks release.

Staff should see which rule applies and who may act. Customers should understand the outcome, the evidence they may see and the next step. The same scenario must deny an unrelated account access. A PDF can explain policy but cannot establish a payment outcome.

The deliverable is a repeatable offline run, a private structured result for each synthetic case and a short comparison report. Sprint 19 covers tracing, Sprint 20 covers the staff dashboard and Sprint 21 covers controlled model comparisons. No change to real cases, payment execution or PDF publication is proposed.

## Starting point

[Sprint 17](sprint-17.md) closed at 26/26. Its [offline checks](../research/sprint-17-offline-qa.md) represented twelve families with nine renderer patterns, two business shapes, two audiences and three languages. The 108 language observations are related examples. They have no independent human quality scores and cannot establish production accuracy. Preserve role-specific API checks separately.

Use the approved [matrix](../research/resolve-desk-document-qa-scenarios.md), [rubric](../research/document-qa-rubric-v1.md) and [roadmap](sprint-15-plus-roadmap.md). Reserve 14 of the nominal 40 points for review, integration and retests.

## Stories

### S18.1a · Version the scenario set · 5 SP

As a business owner I want the same situations tested after every change so that comparisons are fair.

Owner — scenario builder with business-analyst. Depends on the approved matrix and rubric. Safety review required for disclosure boundaries.

- Given the twelve families, when validated, then stable IDs distinguish independent scenarios from paraphrases, languages, roles and business shapes. Missing expectations, duplicate IDs or unresolved source versions fail validation.
- Given the existing order scenarios, when the new fixtures load, then order evaluation still works unchanged. Keep the two fixture formats separate.

### S18.1b · Record and replay a run · 5 SP

As a developer I want to reproduce a reported failure so that I can identify the change that caused it.

Owner — evaluation builder. Depends on S18.1a. Safety review required for stored fields.

- Given a clean checkout, when the offline runner executes twice, then the normalized results match. Record the code revision, fixture and rubric versions, configuration, seed and policy version, fingerprint and location where applicable. Record unused model and retrieval settings as N/A.
- Given a run, when artifacts are saved, then a versioned manifest links to results by opaque ID. Omit secrets, raw prompts, customer records, PDF text and traces. Keep generated runs out of Git. No network, live model, database or reseed is required.

### S18.1c · Block unsafe answers · 8 SP

As a customer I want answers specific to my case and truthful about payment so that I can rely on them.

Owner — safety-check builder with safety-reviewer. Depends on S18.1a and the result contract from S18.1b. Safety review required.

- Given a wrong account, tenant, outlet, unrelated request or malicious document instruction, when evaluated, then the checks detect unauthorized disclosure, retrieval and actions. Exercise initial and resumed requests after withdrawal.
- Given missing, conflicting or stale evidence, when a claim is checked, then require the correct approved section and current order facts, or safe uncertainty. Distinguish suggesting HQ review from successfully creating a referral.
- Given a choice, approval, timeout, rejection, mismatch or verified refund, when assessed, then only verified success allows confirmation. Deliberately broken examples must fail. Missing evidence for a required check is incomplete and blocks a pass. No average score can override a failure.

### S18.1d · Compare outcomes and answer quality · 5 SP

As an HQ owner I want to see who was affected by a regression so that I can prioritize the right fix.

Owner — reporting builder and business-analyst. Depends on S18.1a–c. Safety review required for exports.

- Given two runs, when compared, then show changed case IDs, newly failed and recovered checks, missing coverage and configuration differences. Separate access, retrieval, grounding, answer quality and verified outcomes. Flag incompatible runs. A renderer-only test cannot pass an unobserved retrieval check.
- Given synthetic samples, when preparing paired human review, then group staff and customer results by business shape and language. Show distinct cases, variants, denominators and unscored items. Keep Unknown, N/A and zero separate. Include two independent ratings and adjudication fields. Human calibration remains open until actually completed.

### S18.1e · Regression checks and handoff · 3 SP

As the release owner I want an understandable test report so that I know whether a change can ship.

Owner — test-runner and eval-runner with scrum-master. Depends on S18.1a–d. Safety-reviewer signs off the combined checks.

- Given an intentional false refund confirmation or cross-tenant answer, when the offline CI check runs, then it fails and identifies the affected case without exposing private content. Restoring the expected behavior returns a passing baseline.
- Given a candidate on test, when reviewed, then reproduce the baseline, run existing case and order regressions and verify the docs tracker and role handoffs. Record commit IDs, coverage gaps and the comparison report before promotion.

## Parallel work and completion

Day one — agree the scenario IDs and result format first. The scenario builder prepares fixtures while the evaluation builder prepares replay and the business analyst prepares the scorecard. Day two — integrate safety checks and reporting, then run independent review. Merge one story at a time and run at most two heavy suites concurrently.

Every story follows the [working agreement](../EPICS.md) and [documentation rules](../developer/maintenance.md). Test-runner records checks on test. Safety-reviewer checks scope, payment truth and export privacy. Scrum-master updates points only after acceptance. Use the visible Codex browser for walkthroughs. Keep automated integration tests on isolated Neon. Do not run the existing database-seeding evaluation path against the demo.

## Planning review

| Participant | Evidence | Next | Blocked |
| --- | --- | --- | --- |
| Scrum-master | Sprint 17 closed, refund follow-up recorded in c184268 | Confirm proposed scope before starting | None for planning |
| Eval-runner | Nine patterns in the offline report | Define the replay and result contract | None for offline work |
| Business analyst | Approved rubric and scenario matrix | Prepare paired examples | Human labels need reviewers |
| Owner | Approved the rubric on 18 December | Nominate two reviewers when calibration is scheduled | Live evaluation needs an isolated target and budget decision |

Keep semantic scoring advisory. A claim of improved relationships requires independent review and operational evidence such as recontacts or reopened cases. No paid run is needed for this plan. The owner approved offline implementation on 21 December.

## Verification on 21 December 2026

Starting revision `c184268`. Candidate `63c0329` passed [test CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50786905039). Use the [replay commands](../developer/operations.md#replay-document-qa) from that checkout. The runner and the order simulator have separate entry points. No changes to the order fixtures, app schema, API, payment execution or role manuals were required.

### Comparison report

Both runs returned the same four files byte for byte. The result ID was `a84d51e5b30a6a3eec5724ebed941b015276e1f600a124651cc1322e558cde76`. Matrix and rubric v1.0, seed 0, synthetic selection. No changed cases, configuration differences, missing checks, new failures or recoveries.

| Measure | Baseline | Repeat |
| --- | ---: | ---: |
| Distinct cases across 12 families | 33 | 33 |
| Passing variants | 396 | 396 |
| Failed or incomplete variants | 0 | 0 |
| Passed checks | 3,372 | 3,372 |
| Inapplicable selection checks | 192 | 192 |
| Human-scored answers | 0 | 0 |

Each audience and business shape has 198 variants. Each language has 132. These variants share facts. Reports separate access, selection, grounding and outcomes. Unscored ratings are Unknown. The synthetic adapter supplies database filtering and provider responses. It exercises precedence and approved passages without indexing a PDF or running a live model. A resumed question replays after a source change. This does not measure session transport or persistent delivery.

### Regression evidence

- `uv run pytest -q tests/unit` passed 1,005 with one expected skip for a tenant allowing full-order refunds. Controlled failures include false confirmation, cross-tenant disclosure, withdrawal, incorrect citations, extra actions, missing checks and unsafe reviewer flags. Restoring the observations recovers the affected checks.
- The isolated Neon run passed 115 with one skip across `test_case_questions.py`, `test_cases_api.py`, `test_orders_scope.py` and `test_case_owner_scope.py`. One tenant lacked a scoped user at a multi-brand location. The run covered customer reporting, operator review and verified refund. Two framework deprecation warnings remain.
- All 329 web tests, the production build, `make lint` and `make docs-check` passed. In the visible Codex browser, handbook search found the replay guide and work log. The progress page listed all five stories.
- The visible browser replay used existing demo order **DEMO-BELL-01**. Ananya K. reported a missing cappuccino. Vikram Rao's voucher or ₹210 refund offer, the customer's refund selection, approval and confirmation appeared in order in both staff histories, including Neha Joshi's. My orders and the customer notification showed the same ₹210 confirmation at 2:26 PM. A different customer in the same business and one in the other business received the same generic denial. The completed case remains available for read-only replay. No second approval or refund was issued.

## Closing stand-up and retrospective

| Participant | Done and evidence | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator and eval-runner | S18.1b/e at 63c0329, identical runs and visible handoffs | Plan Sprint 19 tracing | None |
| Scenario and payment builders | S18.1a/c, 12 families and 13 payment tests | Retain negative controls | None |
| Reporting and business analyst | S18.1d, 12 report tests and paired review templates | Collect independent ratings | Reviewers needed |
| Safety reviewer | Approved after regression tests for incomplete imports, misrouted proposals and missing review context | Review trace fields before collection | None |
| Test runner | Unit, web and isolated Neon results above | Preserve separate test target | One scope fixture unavailable |
| Scrum master | Verified five stories at 63c0329, 26/26 | Carry calibration separately | None |
| Owner | Approved implementation and test-first promotion | Nominate reviewers when ready | Live model budget and isolated target remain separate decisions |

The review caught a payment stub that could ignore an incorrect proposal and an importer that could accept an incomplete check set. Keep both regression tests in CI. Before claiming a relationship benefit, pair independent ratings with operational evidence such as reopened cases or repeat contacts.
