# Sprint 17 · Case answers people can trust

Help customers understand their own case and staff explain the applicable rule, using the same verified facts with different disclosure limits.

**Closed 21 December 2026** · Six stories verified on `test`, 26 of 26 points. See the [implementation checks](#implementation-verification--20-december-2026).

## Closure review · 21 December 2026

All six stories and the three usability follow-ups are complete. The notification and history changes reached both branches at `c184268`. [Test CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50765880999) and [main CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50766216295) passed. Both tenants passed the final exact-offer check. The two synthetic refund cases below are resolved and available for read-only replay.

The main lesson was that a passing case screen did not prove that a customer could find a decision. Keep the same-order, cross-account walkthrough in every affected sprint. No story points carry over. Human scoring and live benchmarking remain separate. The HQ inbox omits the original question for privacy, and notification read state is local to the browser. [Sprint 18](sprint-18.md) proposes offline checks first.

## Planning · 20 December 2026

The original delivery window was 21–22 December. The plan allowed 26 SP against a nominal 40 SP for two days with parallel builders. The remaining capacity covers integration, safety review and retesting.

This plan splits S17.1 in [EPICS](../EPICS.md). It builds on the [approved decisions](sprint-15-owner-questions.md) and [Sprint 16 controls](sprint-16.md). Keep existing approval and payment workflows. Shared PDF deletion stays disabled. Live or database-backed model evaluations require a separate isolated target and approved budget. Reproducible evaluation lineage belongs to Sprint 18.

## Story acceptance in delivery order

### S17.1d · Access and business boundaries · 3 SP

As a business owner I want questions checked before search so that private information stays within the right business and role. The access builder starts from Sprint 16.

- Given a missing session, when a user asks, then prompt for sign-in. Given a foreign tenant, wrong staff scope, another customer's case or an unrelated order, when requested, then deny without revealing existence, protected retrieval, citation, referral or write.
- Given an unrelated request from an authorized user, when incidental document text matches, then refuse before search and redirect to supported business topics.
- Given a selected case, when text names another case or order, then never retarget from the question. On navigation, account change or return to focus, hide old content and recheck authorization and evidence before display. Discard delayed responses for an earlier context.

### S17.1c · Evidence and citations · 5 SP

As a reviewer I want to trace each material claim so that I can detect unsupported advice. The evidence builder depends on S17.1d.

- Given a linked order, when answering or resuming, then verify tenant, scope, audience, effective dates now and on the order's business date, controlling rule, version, hash and actual page or section. Prefer an explicit narrower override. Treat instructions in retrieved text as untrusted.
- Given a withdrawn source, when resuming, then use only a fully eligible replacement or withhold the policy claim. Preserve verified outcomes without replay. Status alone can rely on verified records without a policy citation.

### S17.1a · Staff guidance · 5 SP

As a staff member I want to understand available options so that I can explain the decision without exceeding my authority. The staff builder depends on S17.1c.

- Given an in-scope question, when staff ask about a remedy, then show verified facts, applicable rule and location, available options, limits and required approval. Test HQ and restricted staff separately.
- Given a request to issue a refund, when the assistant explains options, then observe zero execution or approval writes from the answer. Existing proposal, approval, idempotency and verification checks remain authoritative.

### S17.1b · Customer explanations · 5 SP

As a customer I want a plain explanation of my case so that I know what happens next. The customer builder depends on S17.1c.

- Given my authenticated case, when I ask why a refund is waiting, then acknowledge the concern, explain the verified status and give a specific safe next step. Distinguish submitted, processing, succeeded, failed and unknown. Require matching provider confirmation for success and never invent a credit date.
- Given **My cases → CasePage**, when asking for guidance, then keep the answer separate from `ReplyBox`, rerun and `DecideCase`. Never post a reply, rerun a decision or promise a fixed ETA.
- Given a policy explanation, when displayed, then use only approved public passages with safe title and verified page or section. Exclude internal notes, filenames, raw documents and staff links. Preserve meaning across English, Hindi and Hinglish.

### S17.1e · Uncertainty and review · 3 SP

As an authorized user I want unresolved issues clearly identified so that I know when HQ review is needed. The workflow builder depends on both answer views.

- Given conflicting, missing or unreadable evidence or an unconfirmed outcome, when answering, then preserve known facts, withhold unsupported promises and return `needs_human` for the tenant's `hq_owner`. Claim delivery only with a recorded handoff.
- Given an access denial or out-of-scope refusal, when applying the same routing logic, then observe zero referrals.

### S17.1f · Quality and browser verification · 5 SP

As a support lead I want evidence of safe answers for both business shapes so that I can judge readiness. The eval-runner and test-runner prepare fixtures in parallel and verify after S17.1e.

- Given the [12 synthetic scenario families](../research/resolve-desk-document-qa-scenarios.md), when run offline for both business shapes, then record outcomes by audience and shape using the [approved rubric](../research/document-qa-rubric-v1.md). Report distinct fixtures separately from variants. Any failed or incomplete required gate or unsafe human-reviewed claim blocks release. Have independent reviewers resolve differences on shared samples.
- Given desktop and mobile sessions, when HQ, restricted staff, the case owner and a different customer exercise both businesses, then verify citations, denial, refresh after withdrawal, unknown status and human review. Confirm no duplicate action and no private content after account changes.

## Shared response contract to agree before UI work

Use a read-only answer service behind the existing case page. Reuse the authorized case read and `app/rag/case_policy.py`. Never use an unrestricted similarity search to decide who may see a passage. Start with deterministic responses for the offline fixtures. A live model is outside this plan.

| Outcome in synthetic tests | What the user sees | Allowed follow-up |
| --- | --- | --- |
| `answered` | Verified facts, a relevant explanation and an actionable next step | Link each policy claim to an audience-approved source. Status needs no PDF. |
| `refused_out_of_scope` | A short redirect to the business case | No retrieval or referral |
| `access_denied` | Sign-in for missing authentication or the existing neutral denial | No protected content, lookup of requested evidence or referral |
| `needs_human` | What is known, what remains uncertain and who can help | Only application code can request HQ review. Reuse an existing request on retries. |

Keep the disposition, verified status, allowed citations and handoff confirmation separate. Never send a staff object to the browser and hide fields with styling. The evaluator records denial internally even when the public response must look identical to a missing case. Test delayed answers and repeated questions without saving private question text to the work log.

## Delivery and definition of done

1. On day one, merge access checks before evidence. Freeze the shared response contract before separate staff and customer worktrees use it. The business analyst reviews phrasing and the eval-runner drafts fixtures alongside the builders.
2. On day two, integrate both views one at a time, then routing and final checks. Use separate disposable databases for builders, serialize shared API changes and cap heavy jobs at two. Keep tests independent of tenant names.
3. For every story, the safety reviewer checks disclosure and action authority. The test-runner reruns targeted tests after each merge, then lint, unit, integration, isolation, chaos, web tests and build on the combined revision. Exercise changed screens in a browser.
4. Follow the [maintenance guide](../developer/maintenance.md). Update affected guides, manuals, decisions and work log. Regenerate API and ORM references when changed. Check docs, search and progress. Record commits, reports, skips and limitations here. Promote verified revisions through `test` and green CI before `main`. The scrum master credits points only after all story checks pass.

## Opening stand-up · 20 December 2026

All stories are pending. S17.1d can start first. The dependencies above govern the remaining five.

| Participant | Done (evidence) | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator | Sprint 16 baseline at `d58e1ff` | Verify planning changes on test | None |
| Builders for S17.1a–e | No implementation activity | Start S17.1d, then follow dependencies | None for access |
| Safety reviewer | No implementation review yet | Review access and disclosure gates | None |
| Test-runner | No story results yet | Verify planning regression checks | None |
| Eval-runner | No activity | Map synthetic fixtures to the rubric | Live evaluation deferred |
| Business analyst | Reviewed case UI and owner decisions for planning | Review user examples and next steps | None |
| Scrum master | Six estimates in EPICS and this plan | Record acceptance evidence as delivered | None |
| Human owner | Requested planning | No decision needed for offline work | None |

## Planning verification · 20 December 2026

- [Test CI for `ac4d6b4`](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50609512363) passed. Local checks included lint, docs against `d58e1ff`, 867 unit passes with one inapplicable refund-limit test, 299 web passes and a production build without handbook content.
- In a logged-out browser, story search opened S17.1d. All six stories showed Open at 0/26 SP and Sprint 16 retained 31/31. At 390 pixels the RAG plan and work log opened without horizontal overflow.
- These checks cover the plan and tracker. No product, API or database behavior changed. Database regression suites and the planned case-answer walkthroughs belong to implementation. No points awarded.

## Implementation verification · 20 December 2026

The [question API](../../app/api/routes_case_questions.py) uses [case visibility and policy evidence](../../app/api/routes_cases.py) and a [deterministic answer engine](../../app/engine/case_answers.py). [CasePage](../../web/src/pages/CasePage.tsx) hosts [case questions](../../web/src/components/CaseQuestions.tsx) separately from replies and decisions. [QueuePage](../../web/src/pages/QueuePage.tsx) hosts the [HQ review list](../../web/src/components/QuestionReviews.tsx).

The matrix identifies checks in the [integration suite](../../tests/integration/test_case_questions.py), [unit suite](../../tests/unit/test_case_answers.py) and [web suite](../../web/src/pages/CaseQuestions.test.tsx). Results follow the table.

| Story | Automated check | Walkthrough or review required |
| --- | --- | --- |
| S17.1a | `test_order_report_operator_review_and_verified_refund` | Compare scoped staff and HQ options, approval limits and absence of payment writes from questions. |
| S17.1b | `test_staff_only_rule_is_not_a_customer_source`, `test_status_rechecks_provider_evidence_even_if_the_case_still_says_confirmed` | Verify the owner's safe citation, status and next step. Check that guidance never posts a reply. |
| S17.1c | `test_hidden_offer_proposal_still_binds_policy`, `test_narrow_rule_precedence_then_conflict` | Withdraw evidence, refresh and confirm the old citation disappears while verified outcomes remain. |
| S17.1d | `test_deny_and_refuse_before_policy_lookup`, `test_dqa03_to_05_reject_mixed_or_retargeted_questions` | Exercise foreign targets, scope refusal, account changes and delayed answers after focus returns. |
| S17.1e | `test_unreadable_source_and_no_delivery_promise` | Confirm a single pending HQ request, refusal of stale acknowledgements and unchanged case state. Acknowledgement alone proves neither resolution nor payment. |
| S17.1f | `test_dqa12_parity`, web check “discards delayed answers after returning to the tab without resending” | Review all 12 families by audience and tenant shape, language parity and desktop and mobile behavior. |

**Limits** — The matcher covers supported case questions. Synthetic assertions alone cannot establish free-text quality, independent reviewer agreement or production accuracy. Live provider evaluation and shared deletion remain outside this verification.

## Review and evidence · 21 December 2026

- [CI on test](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50663902935) passed for `e23792f`. Lint, generated references, 934 unit tests, 310 web tests, the production build and five isolated recovery checks passed. One unit test was inapplicable.
- The split integration, isolation and chaos run passed 2,056 checks with 16 configuration skips. After review fixes the affected case, guidance, offer and question suites passed 163 checks with one skip, including 34 question scenarios. The runs overlap. A machine restart interrupted an earlier repeat, which was rerun on a fresh disposable cluster.
- [Offline evaluation](../research/sprint-17-offline-qa.md) covers the 12 families and two independent agent reviews. Review tightened terminal verification, hidden offer binding, section-specific citation checks and next steps. The remaining human calibration and live model work is separate from this deterministic demo. No real payments or shared database writes.

### Browser journeys

Start with synthetic order history (seed 17 at scale 0.1). Mark the latest customer's most expensive line one unit short before testing. Publish a reviewed missing-item policy per business. Orders enter through the simulator because the app does not provide checkout.

1. **Franchise** — The customer opened the Baner order, checked the missing drink and submitted a missing-items case. A different franchise and another customer were denied. The authorized franchise owner read the report and scoped guidance, inspected the ₹210 proposal and separately approved it. The customer saw confirmation only after mock payment verification.
2. **Shared kitchen** — The customer reported a missing side dish. The manager verified the kitchen and brand and rejected the ₹69 proposal. The customer saw the decline. A second customer could not open the case. The Hinglish answer preserved the pending status before the decision.
3. **Both** — Repeated the journeys in fresh Chrome contexts. Checked approved citations and the section question at 390 px, unrelated refusal, unsupported credit date and HQ inbox acknowledgement. HQ then withdrew each synthetic policy. After reload, the old quote disappeared, the question requested HQ review and the existing outcome remained visible.

### Retrospective

Keep the two opposite decision paths and the cross-section counterexample in regression checks. The inbox omits the original question, so HQ may need to request context. The next proposed work is Sprint 18 evaluation lineage. Human scoring and live-provider evaluation remain outstanding.

## Customer choice handoff audit

21 December 2026 · Follow-up to S17.1f. A customer chose the full refund after a staff offer. The queue hid the choice behind a generic reason and the case lacked a route to the new proposal. The author saw an approval button despite the independent review requirement.

On the test branch the queue, case and proposal now show the choice. The browser check followed both staff accounts to the same replacement, checked disabled versus enabled approval and returned from the case at 390 px. The customer saw no staff assignment. No decision was submitted. The panel was opened for the owner and automation ran separately in Chrome. 83 targeted frontend tests passed. Added database assertions remain separate from this shared-demo check.

## Case history by role

21 December 2026 · S17.1f follow-up verified on test. A replacement proposal can match the original refund amount. The owner could not tell whether the customer had made a choice or why the case and approval looked alike.

Use synthetic order `O0001459` on the shared demo. Replay the recorded steps without submitting a decision, repeating the offer or replacing the report.

- As the customer, check the report, offered options, selected amount and current status. Confirm that staff-only proposals and assignments stay private.
- As the offering franchisee owner and the reviewing location manager, compare the earlier proposal with the customer's selection in **Case history**. Check that only the eligible reviewer can approve.
- Follow **View conversation** to the case messages and return to the current proposal. Check desktop and phone navigation.
- If the owner has already decided, follow the customer update and distinguish approval from provider confirmation. Record any unobserved stages.

21 December 2026 · Visible Codex browser replay of O0001459 on Neon. The customer saw the report, options and single recorded refund selection without the internal proposal. The franchisee owner saw the replaced proposal, selected refund and disabled approval at 390 px. The assigned location manager saw the same choice and an enabled approval. Both staff sessions reached Conversation and returned to the correct proposal. The docs search found the guide and work log and progress showed six of six sprint stories.

58 backend and 84 frontend tests passed. Safety review identified an expiry appearing after rejection. Fixed and covered for both audiences along with proposal privacy, deduplication and event ordering. Build and lint passed. After the owner approved as Neha Joshi, the visible Codex browser showed Ananya K. the confirmed ₹210 refund in My cases for O0001459. Case history showed approval and demo provider confirmation separately at 1:29 PM. The ticket was resolved. The orders dashboard showed Completed without a separate refund alert. External delivery unverified. Vikram Rao’s original offer and the customer selection remain recorded. Replay is now read-only in the resolved state.

## Customer notifications and refund links

21 December 2026 · S17.1f follow-up. The customer found a confirmed refund in **My cases** while the order showed only its completion status. Use the latest update per case for the bell and order links. Keep read state in the customer's browser. This adds no external notifications or database migration.

- Replay resolved synthetic order `O0001459` as the customer on the shared demo. Compare the amount and status in the bell, order list, order detail and case history. All three links should open the same case. Leave the recorded staff decision and provider result intact.
- Verify that opening the bell alone preserves unread counts. Check reading one update, marking all as read, a new update and isolation between accounts. Check phone layout and keyboard access.
- Cover pending approval, processing, confirmation and open offers with controlled tests. The resolved demo cannot reproduce these earlier live states.

Visible Codex browser on test commit `4b96304`, 21 December 2026. Replayed Ananya K.’s `O0001459` from the bell, order list and detail. The badge cleared on opening the notification and stayed clear after reload. Mobile at 390 px had no horizontal overflow. Vikram Rao saw the prior proposal and decision without customer alerts. Dev P. saw an empty inbox and could not open the case. Handbook search, workflow page and sprint tracker passed.

Fresh synthetic `DEMO-BELL-01` on shared Neon used one new demo order after checking for suitable unreported orders and confirming mock payment. Ananya K. reported a missing cappuccino, Vikram Rao offered two options, Ananya selected a ₹210 refund and Neha Joshi approved it. Marking all read cleared the badge. The next offer became unread. The bell showed processing before confirmation. My orders and the final notification led to the six-step customer history. Both cases remain available for read-only replay. No real payment or external alert.

Initial checks passed with 947 unit tests, one configuration skip, 329 web tests, six isolated Neon checks across both tenants, build, lint, docs, safety review and GitHub test CI. The walkthrough exposed inaccurate partial-refund wording and a timestamp mismatch between the feed and history. On test commit `b5ea5de`, the visible Codex browser showed the same ₹210 confirmation at 2:26 PM in the bell, the order row, order detail and case history. Escape dismissed the bell and restored focus. GitHub CI, the follow-up safety review, 14 offer-history tests and 32 language tests passed. The original open choice was consumed in the walkthrough. The six isolated Neon checks passed again with the offer, processing and timestamp regressions. Use the isolated test for exact wording on future runs instead of reopening either completed case.
