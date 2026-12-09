# Sprint 13: hardening

**Dates:** 2026-11-03. **Planned:** 28 SP. **Goal:** prove the unmerged work, close privacy and money gaps found in review and pen testing.
Owner decisions (2026-11-03): phone and email stay visible to staff for now; if the customer on O0005931 does not answer, do nothing; reseed approved; main session checks S12.7, S12.8 and S12.11.

## Stories

| Story | SP | Done when |
|---|---|---|
| S13.1 Full regression, flaky chart tests, merge to main | 5 | full batches green, chart tests preload the lazy chunk, merged |
| S13.2 Contact view audit and privacy reject | 8 | one audit row per person, case and hour with no personal content; HQ rejects with a fixed reason, nothing erased, customer told in their language and can ask again; both tenants |
| S13.3 bc-wrong-002 and voucher limit note | 5 | scenario passes; rules summary says when a brand or outlet has a lower limit, 3 languages |
| S13.4 Reseed, Spice Route ROI, staff pages at 375px | 5 | after the O0005931 offer expires: demo reseeded, ROI checked, staff pages checked |
| S13.5 Queue sort, risk and action; order card language; sweeper | 5 | restored on Cases to handle; order card follows the customer's language; sweeper run once on the demo |

## Pen test

Static review by safety-reviewer, then live attacks on localhost against the eval database (never the demo).

| Finding | Severity | Result |
|---|---|---|
| Parallel wrong passwords outran the login lockout | Medium | Fixed: attempt slot taken before bcrypt under an advisory lock. Live: 30 parallel tries, 5 reached the password check, 25 got 429 |
| Five bad logins locked the platform operator out everywhere | Medium | Fixed: limit per source address, plus 50 across all sources |
| A second report on an order could earn a second voucher | High | Fixed: one voucher per order, in the action's own checks |
| refund_max_percent applied per refund, so two refunds could double it | High | Fixed: the limit counts earlier refunds on the order |
| Repeat reports queued another paid AI run and grew the case without limit | Medium | Fixed: only a new case starts a run; 50 customer messages per case |
| `$` in id patterns accepted a trailing newline | Low | Fixed |
| Public dev JWT secret with predictable ids | High if exposed | Not changed: APP_ENV defaults to prod, which refuses the dev secret. Never expose dev or test to a network |
| Dev clock is process-wide | Low | Not changed: dev and test only |
| Account lockout can be used to deny one user | Low | Accepted: a per-IP limit needs a real proxy setup |
| /auth/businesses lists tenants without login | Low | Accepted: the login page needs it |
| Safety review: a reject and an old approval could both win | High | Fixed: a rejected request is final for approve and withdraw |
| Safety review: two approved vouchers at once could both issue | High | Fixed: the executor locks the order row first |

## Found in end-to-end testing

- Scenario flows on the scratch DB: voucher to Confirmed, AI asks then customer replies, privacy reject, campaign proposed by a manager, approved by HQ and a franchisee, sending.
- The demo script had the HQ owner propose then approve, which can never send with one HQ owner. Script corrected, and HQ now gets a warning before proposing.
- A 403 hid the server's reason on Growth, and "2 of 2" showed while HQ approval was missing. Both fixed.
- Spice Route's default campaign was over the Rs 10,000 budget limit, so none could be proposed. `growth_campaign_budget_paise` for cloud kitchens is now Rs 60,000. Owner to confirm the figure.
- Signing in while the demo clock was moved gave a token dated in the future, refused on use. Tokens now use real time.
- All staff pages fit 375px with no page overflow.
- Not clicked through: the payment timeout path (no suitable order on the scratch data; covered by the chaos batch), the Spice Route measure step, a campaign with real calendar warnings (none overlapped; covered by web and backend tests).

Held under live attack: forged, tampered, unsigned and garbage tokens; tenant token on platform routes; customers on staff routes; customer and cross-tenant IDOR on orders; staff opening customer cases; bad switch amounts; parallel approval and replay (one refund confirmed); SQL text in a filter; oversized message.

## Open for review

New Hindi and Hinglish text was not in the approved review: `rules.narrower`, `erase.reject.*`, `erase.stage.rejected*`, the Order card labels.

## Acceptance review, 9 December 2026

**13 of 28 story points verified.** S13.1 and S13.2 are complete. The three remaining stories carry 5 points each. The acceptance criteria in the original story table still apply.

| Story | Evidence | Remaining work and owner |
|---|---|---|
| S13.1 · 5/5 | The chart tests preload the lazy module. Release 6b2564b passed all 19 backend batches after the refund batch rerun (2,746 passed, 17 skipped). [Release PR](https://github.com/anurag-singh2001/ResolveDesk/pull/1) · [main CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/48218013868) | Complete. |
| S13.2 · 8/8 | 1922f34 serializes audit writes for each tenant, staff member and case, and measures the rolling hour with the database clock. Fourteen focused checks passed across both tenants. Concurrent polls with an advanced demo clock produced one empty-payload audit row. HQ rejection requires an allowed reason, preserves customer data, closes the request, shows the reason in en/hi/hi-Latn and allows a new request. A stale approval cannot reverse rejection. | Complete. Native-language editorial review is tracked separately below. |
| S13.3 · 0/5 | 8635408 compares brand and outlet voucher limits with the effective organisation limit. The rules-summary module passed 14 cases covering both tenants, all three languages and lower, equal and higher overrides. The last documented live result for bc-wrong-002 escalated the case. | Eval runner: run the protected scratch check and live scenario below. Record the expected free-item voucher, observed outcome, first divergent step if any, commit and report. |
| S13.4 · 0/5 | The November walkthrough recorded all staff pages fitting 375px and a scratch campaign reaching sending. The Growth, ROI, manual spend and calendar components passed their focused checks. A displayed Spice Route measurement on the named demo is outstanding. | Demo operator: identify the demo and check the O0005931 offer status and reseed history. After the offer expires, perform the approved reseed if still needed. Walk Spice Route through Measure and record the campaign and displayed ROI or insufficient-data result. |
| S13.5 · 0/5 | Queue and case page component tests cover amount sorting, action filtering, risk and the customer's order-card language. Together with the Growth checks above, six web suites passed 53 tests. | Demo operator: check the named demo's job history for the one-shot sweep. If outstanding, run the documented sweep once and record target, time and counts. |

**Live evaluation.** The cloud session had disposable test databases but no configured live model credentials or protected eval target. With those configured, run `uv run python -m evals.run --require-scratch --tenant brewco --only bc-wrong-002 --pipeline agents`. If this identifies a prompt or policy change, check the first divergence, add a regression and compare both tenants before promotion.

**Demo and owner follow-up.** The named demo was unavailable for this closeout. The demo operator also owns the payment-timeout walkthrough, one manual spend, and an approval with an actual calendar overlap. Record the observed result beside the existing demo script. The owner still needs to review the new Hindi/Hinglish copy and the ₹60,000 cloud-kitchen campaign budget.

**Review and retrospective.** The safety reviewer found no outstanding issue in the audit and rules-summary diffs. The test runner reported 14 focused privacy checks and 14 rules-summary checks passing. On 1922f34, all 19 backend batches passed on isolated PostgreSQL databases (2,746 passed, 17 skipped, zero failures). Ruff lint and formatting passed. The web suite passed 257 tests and the production build succeeded. For the next sprint, capture the target, commit and report when an eval or demo walkthrough is performed so it can be distinguished from automated test coverage.

| Participant | Done | Next | Blocked by |
|---|---|---|---|
| Coordinator / scrum master | Reconciled all five stories with the release and current checks. | Keep the three carry-over story IDs and estimates in the next planning review. | Named demo and live evaluation evidence. |
| S13.2 builder / safety reviewer | Audited deduplication under concurrent reads; verified 1922f34 with localized rejection checks. | Recheck if the audit or privacy paths change. | None. |
| S13.3 builder / eval runner | Verified lower, equal and higher scoped limits in 8635408. Checked live eval prerequisites. | Run bc-wrong-002 and record expected vs observed. | Protected eval target and model credentials. |
| Test runner / demo operator | Checked release tests and current web suites. Located the remaining demo-only steps. | Observe Spice Route Measure and the demo sweep. | Access to the named demo. |
| Business analyst | No new research requested. | Record the budget rationale if the owner revises it. | None. |
| Owner | Prior reseed condition is recorded in this sprint. | Review new wording and confirm the campaign budget. | Current offer status needed for the reseed. |
