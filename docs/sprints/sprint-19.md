# Sprint 19 · Find where a case stalled

**Closed 24 December 2026 (planned 25–26) · E20 · 18/26 points verified**

## Owner overview

A customer chose a ₹210 refund yesterday. Is the team waiting for approval, did the provider time out, or did the payment result disagree with the order? Sprint 19 should let a developer answer this for a controlled test without collecting the customer's conversation. Staff still use case history for decisions. The customer sees confirmation only after verification.

Deliver a local diagnostic report and automated checks. A trace is a linked sequence of observed steps. Each step records its outcome and how long it took. Show human waiting separately from processing. Report gaps explicitly. Tracing must never approve a refund, trigger another attempt or change an answer.

The [roadmap](sprint-15-plus-roadmap.md) places the staff dashboard and API in Sprint 20, controlled model comparisons in Sprint 21. This proposal adds no production collection, migration, vendor, paid calls or access rights.

## What carries forward

[Sprint 18](sprint-18.md#verification-on-21-december-2026) closed all five stories at 26/26. Implementation `63c0329` and closeout `55c1882` reached test and main. Its 33 cases produced 396 passing variants twice. Preserve that baseline. No unfinished implementation points roll over.

| Follow-up | Owner and next action | Effect on Sprint 19 |
| --- | --- | --- |
| No human ratings yet | Owner nominates two reviewers. Independently score the same synthetic sample using the [rubric](../research/document-qa-rubric-v1.md), then adjudicate disagreements. | Separate from tracing. Leave unscored items Unknown. |
| One scope test skipped | Test runner checks for an eligible multi-brand user on isolated Neon. Add only a missing test fixture there if needed and rerun the relevant scope check. | Demonstrate both business shapes before claiming isolation coverage. |
| One expected refund-limit skip and two framework warnings | Test runner retains the tenant limit, records conditional coverage and tracks the deprecations separately. | No policy change to force a pass. |
| Production quality and relationship impact | Business analyst defines repeat-contact and reopening evidence for later review. Live model evaluation still needs a protected target and budget. | No accuracy or satisfaction claim from synthetic checks. |

## Stories

### S19.1a · Define safe trace fields · 5 SP

As a business owner I want diagnostics that cannot expose a private case so that the team can investigate safely.

Owner — backend builder. Depends on the Sprint 18 result contract. Safety review required.

- Given tracing is disabled, when any workflow runs, then no new trace is collected. Given a synthetic test opts in, only a bounded in-memory collector receives validated fields.
- Given a normal event or exception, when encoded, then allow only schema version, generated opaque trace, step and parent links, bounded attempt, stage, result, reason code and elapsed duration. Reject unapproved fields and invalid values before buffering. Count drops without retaining the rejected payload.
- Given a denied or absent case, when observed, then both yield the same unlinked denial shape with no protected lookup details. Never accept client-supplied linkage as authority.

### S19.1b · Follow requests, evidence and model calls · 5 SP

As a support lead I want to distinguish missing evidence from a failed model call so that I can investigate the correct step.

Owner — request and retrieval builder. Depends on S19.1a. Safety review required.

- Given an authenticated direct question, when the handler answers, then record access and any actual policy selection. A status-only question has no retrieval. A deterministic answer has no model call. Denied and unrelated questions stop before policy lookup.
- Given a workflow invokes a model, when a stub simulates cache hit, retry, fallback or failure, then distinguish each path without duplicate usage accounting. Preserve response, citations, audit and HQ referral behavior.
- Given concurrent requests, when background work starts, then each retains only its own trusted context. Recheck scope and policy on resume after withdrawal.

### S19.1c · Connect approval, resume and payment verification · 8 SP

As a customer I want my choice to survive a pause or retry so that my refund status stays accurate and I am paid once.

Owner — workflow builder. Depends on S19.1a. Safety review required for approval and money paths.

- Given a report, offer and pause, when the customer replies and a different authorized reviewer approves after a worker restart, then connect the validated workflow across attempts. Give each attempt a fresh step ID. Separate approval wait from active processing. A switched remedy cannot inherit the superseded approval.
- Given concurrent or duplicate resumes, when the workflow claim is busy or the direct approval fallback runs, then distinguish the skipped attempt from execution. Assert one provider effect, unchanged idempotency and a separate verification outcome.
- Given rejection, missing readback, timeout, wrong reference or a one-paise mismatch, when the report is generated, then none confirms payment. A matching verified success can confirm it. Inspect the original application state independently of the trace.

### S19.1d · Explain failures in a synthetic report · 5 SP

As a developer I want to find the first observed failing step for a test case so that I can reproduce the problem.

Owner — evaluation builder with business analyst. Start with S19.1a fixtures and integrate S19.1b–c. Safety review required for output.

- Given paired synthetic examples, when displayed locally, then identify the first observed failure, the last observed success and the final verified outcome separately. A recovered timeout stays visible. Pending human review is a wait. A missing observation is Unknown. An intentionally unused step is N/A.
- Given an interrupted sequence, when a link or timing is missing, then label the gap and avoid inferring a cause or zero duration. Never combine unrelated runs.
- Given the same checkout and fixture set, when replayed twice, then the four Sprint 18 artifacts remain byte-identical. Keep optional diagnostics outside those files. Use an in-memory map for synthetic variant lookup. Never copy a real case into an evaluation.

### S19.1e · Prove outage safety and release readiness · 3 SP

As a release owner I want case handling to work when tracing fails so that diagnostics cannot interrupt customer support.

Owner — test-runner and coordinator. Depends on S19.1b–d. Combined safety review required.

- Given disabled, full, slow, throwing and unavailable collectors, when the same workflow runs, then response, business audit, approval, referral, provider effect and verification match the disabled baseline. Use a blocked consumer to prove the caller can finish without waiting for it.
- Given distinctive synthetic markers in prompts, PDF text, headers, identifiers, replies and exceptions, when inspecting events, local report and fallback logs, then none appear. Include malformed events, two tenants, wrong owner and wrong outlet.
- Given the candidate on test, when automated and visible browser checks pass, then attach the evidence below and secure independent review before promotion.

## Browser scenarios

Visible-browser scripts live in [docs/testing/browser-scenarios.md](../testing/browser-scenarios.md), created separately. Use them for the S19.1e walkthrough. Never approve DEMO-BELL-01 again.

## Implementation and parallel work

Reserve 14 of the nominal 40 points for integration, review and retests. Day one starts with the contract. After it merges, run three lanes in parallel with separate worktrees. The request builder owns route and provider hooks. The workflow builder owns graph, approval and payment hooks. The evaluation builder owns the synthetic collector and report. Agree the shared interface before editing. Day two integrates one story at a time, reruns targeted checks and handles failures. Carry over unverified work if the review window is insufficient.

See the [architecture proposal](../developer/architecture.md#proposed-case-tracing). Follow [contributor checks](../EPICS.md) and [handbook maintenance](../developer/maintenance.md) for every story. Use separate isolated Neon targets for concurrent database work or serialize on the existing isolated test target. Run at most two heavy suites concurrently. Never reset the demo.

## Release evidence to collect

1. Run unit, web, build, lint and docs checks. Repeat offline document QA and compare outputs. Run focused workflow resume, telemetry, model usage, case, order and platform isolation suites on their appropriate targets.
2. Exercise a new synthetic report through choice, approval and verified mock refund on isolated Neon. Include denial, timeout and mismatch branches. Record the verified outcome separately from diagnostic observations.
3. On test, use the visible Codex browser for the same order across customer, franchisee, independent approver and customer follow-up. Check the bell, My orders, history and access denial. Existing DEMO-BELL-01 is completed and available only for read-only replay. Never approve it again. Record the actual reference, roles and replay status. Verify handbook search, work log and progress.
4. Record revision, counts, skips, redaction checks and outage comparison here. Require test CI, safety review and scrum verification before ticking stories. Promote only the verified revision.

## Planning stand-up · 21 December 2026

| Participant | Done and evidence | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator | Confirmed both remote branches at 55c1882 | Maintain proposal and release checklist | None |
| Scrum master | Checked Sprint 18 closure and sized five stories | Verify each acceptance result | No points earned yet |
| Business analyst | Mapped the completed demo refund to waiting, mismatch and timeout outcomes | Prepare paired review | Reviewers needed for scoring |
| Engineering reviewer | Identified workflow, direct question and fallback paths | Agree safe fields and continuity tests | None for synthetic work |
| Safety reviewer | Identified checkpoint identifiers and replay risk | Inspect contract before collection | Real retention and export undecided |
| Test runner | Seven documentation tests and nine web handbook tests passed. No runtime checks yet | Prepare fault and scope fixtures | Missing multi-brand fixture in one tenant |
| Eval runner | Existing offline baseline available | Preserve reproducibility | No live runs authorized |
| Owner | Requested planning | Nominate reviewers when ready | No decision needed for offline planning |

## Kickoff stand-up · 24 December 2026

Sprint re-dated to 25–26 December under the finishing-week plan (Sprint 20 on 27–28, Sprint 21 on 29–30, carryovers and v3 release merge test to main on 31 December). Budget is doubled: up to three builder lanes in separate worktrees.

Lanes: A = S19.1b request and model. B = S19.1c approval, resume and payment. C = S19.1d synthetic report. The coordinator writes the S19.1a tests first and merges the contract before lanes start. S19.1e runs last.

| Participant | Done (evidence) | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator | WIP commit 02a1ea8: `app/core/diagnostics.py` contract plus span hooks in graph.py, providers.py, routes_case_questions.py, agent_runner.py. This covers much of S19.1a and parts of the S19.1b/1c hooks. No diagnostics tests exist yet. Unit suite 1006 passed, 1 skipped | Write S19.1a tests (disabled, bounded collector, field allow-list, drops, denial shape); merge contract; hand out lanes | None |
| Lane A builder (S19.1b) | No activity | Complete request, retrieval and model-call spans on top of existing hooks | Waits for S19.1a tests |
| Lane B builder (S19.1c) | No activity | Approval, resume, executor and verifier spans; duplicate resume and mismatch cases | Waits for S19.1a tests |
| Lane C builder (S19.1d) | No activity | Synthetic collector and local report; keep four Sprint 18 artifacts byte-identical | Waits for S19.1a fixtures |
| Safety reviewer | No activity since planning | Review contract and redaction after S19.1a; combined review at end | Needs tests to review |
| Test runner | No new activity; unit result above | Fault and scope fixtures; multi-brand fixture gap still open | Isolated Neon target per concurrent lane |
| Eval runner | No activity | Re-verify Sprint 18 baseline (396 variants) after S19.1d | None |
| Business analyst | No activity | Paired review for S19.1d; reviewer nomination still open | Reviewers |
| Scrum master | Re-dated sprint, drafted Sprints 20 and 21 | Verify each criterion before any tick | No points earned yet |
| Owner | Approved finishing-week plan | Nominate reviewers; decide paid-run budget before Sprint 21 | Human-only items above |

## Verification on 24 December 2026

All five stories are merged on `feature/S19-tracing`; the current head is `c472ef0`. No story is ticked yet. Each story still needs browser scenarios, the owner's learner function, and scrum verification.

| Check | Revision | Result |
| --- | --- | --- |
| Unit suite | c472ef0 | 1747 passed, 1 expected skip (tenant refund limit), 10 expected failures for the learner exercise `label_stage` |
| Ruff and docs check | c472ef0 | Clean, and `developer_docs --check` passes |
| Offline document-QA replay, run twice | c2c733c | 396 of 396 variants passed across 33 cases. The four artifacts are byte-identical, with no drift from Sprint 18. |
| Workflow trace, resume and refund executor integration on the single Neon test DB | acb269b | 107 passed, 2 expected skips (percent cap; all scoped users see the location) |
| Isolation suite on the single Neon test DB | acb269b | 306 passed. 1 skip: no scoped user at a multi-brand location, the known Sprint 18 fixture gap |
| Integration and chaos rerun on final head | c472ef0 | Integration: 107 passed, 2 expected skips. Chaos: 4 passed. (The first attempt was stopped for low memory, and this rerun completed.) |
| Safety reviews | per lane and whole sprint | No blocking findings for S19.1b, the S19.1c money path, the combined app diff, or the first commit's hook files. Non-blocking label fixes were applied in `b4a9ef7` and `c472ef0`. |
| Outage and redaction proof | b4a9ef7 | 72 outage tests and 74 redaction tests pass for disabled, full, throwing, blocked, unavailable and broken collectors. Markers never appear in events, the report or logs. |
| Browser scenarios | c472ef0 (local API and web) | B1, B2, B5 and B7 pass on the multi-brand kitchen, and the auto-voucher path passes on both shapes (see the browser run below). B3 and B4 pass on the synthetic missing-item orders from `scripts/seed_missing_item_orders.py`. B6 needs a disposable test business and B10 needs a resizable window. B8 and B9 are N/A until Sprints 20–21. |

Owner rule recorded on 24 December: every database-backed check uses the one existing Neon test database, and runs are serialized.

### Browser run on 24 December 2026

The run used a local API and web app on `localhost:5173` against the single Neon database, signing in with the seeded demo accounts. The page on `127.0.0.1:5173` could not reach the API because CORS allows only `localhost:5173`, so use the localhost address. Recording: `S19-B1-B2-B5-B7-refund-flow.gif` (in the browser's downloads folder).

| Scenario | Shape | Result | Notes |
| --- | --- | --- | --- |
| B1 | Brands | Pass | The customer reported a missing ₹69 item on her own order. The case showed Awaiting approval with a proposed ₹34.50 refund, capped at 50% by the refund rule. No money was claimed: "Nothing is final until it's confirmed." |
| B5 | Brands | Pass | The policy question returned the cited policy with "a policy alone cannot confirm a refund". The unrelated investment question was redirected to case topics. |
| B2 | Brands | Pass | The location manager saw the evidence and checks (₹34.50 max by percent, fair use ok) and approved. The customer then saw all steps complete, "processed by our payment provider", and a bell notification for the same ₹34.50. |
| B7 | Outlets customer on a brands case | Pass | Generic "couldn't find that" with no existence leak. |
| Auto-voucher path | Brands and outlets | Pass | A late delivery (24 min) gave a ₹100 voucher. Wrong items gave a ₹150 voucher (brands) and a ₹100 voucher (outlets). Each was issued by the configured voucher rule within its cap, with no person needed. Each case showed Confirmed only after the voucher was issued. Recording: `S19-B3-auto-vouchers-both-shapes.gif`. |
| B3 | Brands, synthetic order DMISS-001 | Pass | A missing-item report gave a ₹34.50 refund awaiting approval, held by the fair-use check (3 grants in 30 days). The manager switched it to a ₹69 voucher. The old proposal was marked replaced, and the new one waited for a decision that the switcher could not give ("another authorized team member must decide"). The manager rejected it with a note. Recording: `S19-B3-switch-reject-B4-timeout-reconcile.gif`. |
| B4 | Brands, synthetic order DMISS-002 | Pass | The HQ owner set the mock payment to accept and then time out, then approved the ₹34.50 refund. The customer-facing status showed Processing ("we will confirm once the payment provider does"), never success. After resetting the mock and running the recovery sweep (it skips work under 1 minute old), the case showed Confirmed. Audit: refund reserved, unknown, succeeded, verified. Exactly one refund. |
| B6 | — | Not run | Uploading a policy PDF that contains an instruction would add it to the shared Neon database and could affect the demo's answers. It needs a disposable synthetic tenant or owner approval first. |
| B10 | — | Blocked | Chrome kept the window at desktop width (maximized), so the page could not be checked at 400px. Rerun with the window un-maximized or in device emulation. At desktop width the outlet manager's queue rendered without horizontal scroll. |
| B8, B9 | — | N/A | These start with the Sprint 20 and 21 UI. |

## Sprint review · 24 December 2026

SP verified: 18 of 26 (S19.1a 5, S19.1b 5, S19.1c 8). Evidence is the verification and browser tables above, git log 55c1882..703fb24 and the test files under tests/unit (diagnostics contract, outage, redaction, report; trace models, requests, payment; background detached) and tests/integration/test_workflow_trace.py.

| Story | SP | Decision | Reason |
| --- | --- | --- | --- |
| S19.1a | 5 | Ticked `[x]` | Contract and redaction tests pass (74 redaction), safety review clean. Merged bca3037. |
| S19.1b | 5 | Ticked `[x]` | Request and model-path tests pass, integration 107 passed, safety review clean. Merged a504a53. Browser B5 and B7 pass. |
| S19.1c | 8 | Ticked `[x]` | Resume, duplicate, mismatch and timeout paths covered, 107 integration, 306 isolation, money-path safety review clean. Browser B1-B4 pass, one refund, Confirmed only after verification. Merged acb269b. |
| S19.1d | 5 | Carried `[~]` | The report is merged and replays byte-identical (396 of 396), but `label_stage` in evals/diagnostics/model.py is an intentional stub. `python -m evals.diagnostics` exits 2 and 10 tests are xfail, so first failure, last success and final outcome are not yet shown. Single remaining item: the owner writes `label_stage`. |
| S19.1e | 3 | Carried `[~]` | Outage (72) and redaction proof done. Visible browser checks are B1-B5 and B7 only. B6 and B10 are open, S19.1d is a dependency, and independent review before promotion has not happened. Not over-claimed. |

Not done: tick of S19.1d and S19.1e, promotion of the revision.

## Retro

Went well: four parallel worktree lanes with per-lane and combined safety reviews; serializing all database work on the single Neon test database avoided collisions; the owner's browser run found real behaviour and produced reusable synthetic orders.

Hurt: CORS allows only localhost:5173, so 127.0.0.1 failed; low-memory kills interrupted the first final-head rerun; no fixture for pending refunds until `scripts/seed_missing_item_orders.py`; the owner found a bug in the artifact script; multi-brand scoped-user fixture gap persists.

Actions for Sprint 20: (1) document the localhost-only origin in browser-scenarios.md or widen CORS in dev with a test; (2) run one heavy suite at a time on this machine; (3) add the multi-brand scoped user fixture; (4) add a regression test for the artifact script bug.

Previous retro actions: nominate human reviewers, not done (still open); multi-brand fixture, not done (carried again).

## Carryovers and follow-ups for Sprint 20 planning

| Item | SP | Note |
| --- | --- | --- |
| S19.1d `label_stage` learner function | 5 (carried) | Owner writes it; then run `python -m evals.diagnostics`, confirm xfails pass and artifacts stay identical. |
| S19.1e remainder | 3 (carried) | B6 on a disposable test business, B10 at phone width (un-maximized or emulated), independent review, then promotion. |
| Customer post-login redirect to a staff URL shows "Page not found" | not sized | Found in browser run. Should land on the customer home. |
| CORS localhost vs 127.0.0.1 | not sized | See action 1. |
| Multi-brand scoped-user fixture, human reviewers | not sized | Carried from Sprint 18. |

## Release on 24 December 2026

`feature/S19-tracing` was merged to `test` at `fdb2dca`, then to `main` at `226536f` with the owner's go-ahead, once every gate on the `test` head had passed:

| Gate | Result |
| --- | --- |
| GitHub CI | Success |
| Unit tests | 1757 passed, 1 skip, 10 xfail (learner exercise) |
| Web | `tsc` clean, build ok, 337 tests passed |
| Lint and docs check | Clean |
| Offline answer replay, twice | 396/396, byte-identical, no drift from Sprint 18 |
| Isolation (Neon) | 306 passed, 1 known skip (multi-brand fixture) |
| Integration and chaos (Neon) | 107 passed and 4 passed, on the same application code at `c472ef0` |

S19.1d and S19.1e carry into Sprint 20 as recorded in the sprint review.
