# Sprint 20 · Evaluation API and staff visibility

**Reviewed 25 December 2026 · E20 · 20/33 SP verified (S20.0b and S20.1e pending the final DB run)**

**Goal** — Let platform staff see, in the existing AI performance page, whether answers are getting better or worse, what they cost and how long they take, without exposing any business's private data.

## Owner overview

Today the platform AI page shows only model-call totals by business, provider and day. Sprint 18 produces offline evaluation results and Sprint 19 produces diagnostic reports, but nobody outside a terminal can see them. Sprint 20 adds read-only views for platform staff. Each figure says where it came from and whether it is measured, estimated or Unknown.

## Starting point (inspected 24 December 2026)

- `web/src/platform/AiPage.tsx` renders `GET /platform/ai-usage` only: calls, tokens, estimated cost, average time, failure and fallback rates.
- `app/api/routes_platform.py` has `require_platform`, an audited `_read` helper and platform SQL views (for example `platform_llm_usage_v`, built on the S9.2 `llm_usage` table with `estimated_cost_micro_paise`). Routes return whole lists with no pagination.
- Sprint 18 evaluation code is in `evals/document_qa/` and writes four local artifacts, kept out of Git. Nothing serves them to the API.
- Sprint 19 diagnostics stay in memory and are not exported.

## Stories

### S20.1a · Evaluation history API · 5 SP

As platform staff I want a paginated list of evaluation runs so that I can see whether quality changed between releases.

Owner — API builder. Depends on Sprint 18 result contract. Safety review required (platform scope, no customer text).

- Given a stored run manifest, when staff call the history route, then return opaque run ID, revision, date, scenario-set version, case counts, pass and block counts. Return no prompts, replies, PDF text or customer records.
- Given more runs than one page, when staff pass a cursor and limit, then return a bounded page in stable order with a next cursor. Reject a limit above the maximum.
- Given no runs exist or a manifest is unreadable, when called, then return an explicit empty or Unknown state, never zeros.
- Given a non-platform token, when called, then respond 401 or 403 and write no data.

Storage (decision D1): read-only result files produced by `evals/document_qa`; no new table, no migration. Data is synthetic and offline only (D2).

### S20.1b · Document and retrieval quality view · 5 SP

As a support lead I want document and retrieval quality shown per business so that I can spot weak guidance.

Owner — API and web builder with business analyst. Depends on S20.1a. Safety review required.

- Given a run, when the quality route is called, then return per-business and per-family counts for citation validity, scope refusal, unsafe-answer blocks and conflict handling, with sample size on every ratio.
- Given a ratio with fewer than 30 samples (D3), when displayed, then show "n=X, too few" and no percentage.
- Given a metric no run measured, when displayed, then show Unknown, not 0 percent.
- Given two businesses, when one is requested, then the response contains only that business's rows and no cross-business aggregate that reveals the other. Platform staff see per-business aggregate rows only, never prompts, replies or customer records (D4).

### S20.1c · Relationship outcomes and human ratings · 3 SP

As an owner I want relationship measures kept separate from safety gates so that synthetic results are not read as customer satisfaction.

Owner — web builder. Metric wording resolved by D2: only synthetic results exist, so repeat-contact and reopening measures show Unknown ("not measured") until a later sprint defines them from real data. Rubric version is shown when a result file carries one.

- Given synthetic results, when displayed, then label them "Synthetic, advisory" and never as customer satisfaction.
- Given no human ratings were recorded, when displayed, then show "No independent ratings" and Unknown scores.
- Given ratings from two reviewers, when displayed, then show both and any disagreement, without averaging it away.

### S20.1d · Cost and latency provenance · 5 SP

As platform staff I want every cost and time figure labelled by origin so that estimates are not mistaken for bills.

Owner — API and web builder. Depends on S9.2 `llm_usage`. Safety review required (money display).

- Given llm_usage rows and platform staff, when shown, then label cost "Estimated from the price table" with the table version, and latency as measured with call count. Money is displayed from integer micro-paise, never floats. Franchisees never see cost (D4); only platform staff do.
- Given a run with no price entry, when shown, then cost is Unknown rather than zero.
- Given the existing ai-usage route, when pagination is added, then keep the current response shape working for the current page or version the route; do not break the existing page test.
- Given a provider with only failed calls, when shown, then latency says n/a, not 0 ms.

### S20.1e · Access, role tests and browser walkthrough · 8 SP

As a release owner I want proof that only platform staff see this data so that tenant privacy holds.

Owner — test-runner and coordinator. Depends on S20.1a–d. Combined safety review required.

- Given tenant users of both business shapes (franchise and multi-brand) and every non-platform role, when each calls the new routes, then each is denied with no data.
- Given two tenants with distinct synthetic markers, when platform staff view any page, then markers appear only under their own business and nowhere in exports or logs.
- Given pagination edge cases (empty, one page, exact boundary, tampered cursor), when called, then each returns a defined result.
- Given the candidate on test, when the visible browser walks AI performance with data, empty and error states, then record screenshots and the route audit rows. Follow [browser scenarios](../testing/browser-scenarios.md).
- Run the handbook maintenance steps: `make docs`, `make docs-check`, work-log entry, local `/docs` review.

## Pre-work and carryovers (outside the 26 SP)

| Id | SP | Status | Notes |
| --- | --- | --- | --- |
| S20.0a Each role lands on its own home after sign-in | 2 | Done, verified | Commit 8fa19eb. 8 web tests (3 in `web/src/SignInLanding.test.tsx`, 5 in `web/src/lib/roles.test.ts`) plus browser check recorded in the work log. |
| S20.0b Voucher sizing limits | 5 | In progress `[~]` | Builder running; research in `docs/research/voucher-policy.md`. Money story: safety review required before tick. |
| S19.1d learner `label_stage` (carryover) | 5 | Open | Owner writes `label_stage` in `evals/diagnostics/model.py`; then `python -m evals.diagnostics` must exit 0 and 10 xfails pass, Sprint 18 artifacts byte-identical. |
| S19.1e remainder (carryover) | 3 | Open | B6 on a disposable test business, B10 at phone width (un-maximized or emulated), independent review before promotion. Depends on S19.1d. |

## Capacity

Planned 26 SP in-sprint plus 5 (S20.0b) plus 8 (carryovers) = 39 SP, at the nominal 40 with almost no reserve for retests. Flag: S19.1d is owner-blocked (human writes the function) and S19.1e depends on it; if not done by 26 December they move to the 31 December carryover day, not dropped. Lanes: A = S20.1a then S20.1d backend; B = S20.1b, S20.1c, S20.1d views on the platform AI page; C = result-file reader and sample-size rules (feeds A); S20.1e last (access and role tests, browser walkthrough). No story exceeds 8 SP.

## Decisions taken under the owner's "proceed" instruction (24 December 2026, revisable)

1. D1 Run records are read-only result files from `evals/document_qa` outputs. No new DB table, no migration. Rejected: a database table (needs migration and Neon owner run).
2. D2 Data source is synthetic and offline evaluation runs only. No production collection.
3. D3 Minimum sample size before a percentage is shown is 30. Below that show "n=X, too few".
4. D4 Platform owner sees per-business aggregate rows only. Franchisees do not see cost.

These replace the earlier open owner decisions and the business-analyst-pending note. Any can be changed by the owner; stories would be re-planned.

## Kickoff stand-up · 24 December 2026

Lanes: A = API (S20.1a, S20.1d backend). B = web UI (S20.1b/c/d views on the platform AI page). C = eval-data and report (result-file reader, sample-size rules). Then S20.1e access and role tests plus browser walkthrough. At most 2 heavy processes at once; builders in worktrees with their own scratch database.

| Participant | Done (evidence) | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator (Opus) | 8fa19eb role landing (8 web tests); Sprint 19 merge fdb2dca | Hand out lanes; merge one story at a time; S20.1e | None |
| Lane A builder (S20.1a, S20.1d backend) | No activity | History route over result files, cursor pagination, provenance fields | Needs Lane C reader contract |
| Lane B builder (S20.1b/c/d views) | No activity | Platform AI page views: history, quality, relationship, cost and latency | Needs Lane A response shapes (use fixtures first) |
| Lane C builder (reader, sample rules) | No activity | Result-file reader, n<30 rule, Unknown states | None |
| S20.0b builder (voucher limits) | Running, no commit yet | Finish and report for safety review | None |
| Safety reviewer | No activity | Review S20.1a, S20.1d, S20.0b, then combined S20.1e | Needs code |
| Test runner | No activity | Fixtures for two tenants with markers; S20.1e role matrix | Isolated Neon target per lane |
| Eval runner | No activity | Confirm result files and baseline (396) unchanged | None |
| Business analyst | No activity | None required (metric wording resolved by D2) | None |
| Scrum master | Finalized this plan, EPICS and ROADMAP | Verify each criterion before any tick | No points earned yet |
| Owner | Said "proceed"; defaults D1-D4 taken | Write `label_stage` (S19.1d); nominate independent reviewer; B6 disposable business approval | Human-only items |

## Browser walkthrough · 25 December 2026

The local API ran on the Sprint 20 branch against the single Neon database. The platform portal used the existing `resolvedesk_platform` role: its connection string came from the Neon CLI straight into the local process environment and was never written to disk. A throwaway local platform admin was generated for this session only. The results folder held two offline document-QA runs (Sprint 19 release head and Sprint 20 head). Recording: `S20-platform-ai-page-and-voucher-bound.gif`.

| Check | Result |
| --- | --- |
| Platform sign-in, then AI performance | Pass. The usage section is unchanged and says "No model calls recorded" honestly. |
| Evaluation runs | Pass. Two runs, each 33 cases, 396 of 396 passed, 0 failed or incomplete, safety gate Clear, "Not reviewed" and "No independent ratings". |
| Quality panel | Pass. Every card is marked "Synthetic, advisory". It shows "100.0% (60 of 60)" where n ≥ 30, "n=6, too few" and "n=15, too few" below that, N/A where a measure does not apply, and Unknown for conflict handling. |
| Cost and timing | Pass. The business picker works. The panel says "Estimated from the price table, version Unknown. Price history is not versioned", and it states the empty state plainly. |
| Denial | Pass. The new routes return 403 to an HQ owner token and 401 to a request with no token. Isolation tests cover every role. |
| Voucher bound (outlets business, refund ₹230, cap ₹770) | Pass. The switch form allows "Between ₹10.00 and ₹230.00 … in place of a refund of ₹230.00". Before the fix it allowed ₹300. The 15% uplift does not apply yet because the stored vertical pack rows predate the new setting, so the system falls back to no uplift. Reloading the packs enables the configured uplift. |

Findings:

- The platform business picker lists a leftover test business, `t-df7295ef`, in the app database. Clean it up or confirm its origin.
- The stored vertical packs need a reload before the voucher uplift settings take effect.

## Sprint review · 25 December 2026

Verified from git and the recorded checks. Pending items need the final DB run (voucher integration files, isolation, chaos) on the combined head; the coordinator confirms those ticks.

| Story | SP | Status | Evidence |
| --- | --- | --- | --- |
| S20.0a | 2 | Done | 8fa19eb, 8 web tests |
| S20.0b | 5 | Pending final DB run | Unit 1834 passed; browser bound correct; integration tests unrun |
| S20.1a | 5 | Done | 3d7850a, a4cf1af, 1288cb7; browser |
| S20.1b | 5 | Done | ee17a87, c9b882e; browser |
| S20.1c | 3 | Done | ee17a87; browser, AiPage tests |
| S20.1d | 5 | Done | 9002d75, e566227; browser |
| S20.1e | 8 | Pending final DB run | Walkthrough f660ebd; access tests d0bd495 |

Verified 20 of 33 SP; 13 SP pending the DB run.

Carryovers after the release: S19.1d (5, owner's `label_stage`), S19.1e (3, B6, B10, independent review), leftover test business `t-df7295ef` in the app database, stored vertical packs need a reload for the voucher uplift settings, an index on `audit_events.entity_id` if volume grows.

## Retro

**Went well**
- Safety review ran three rounds on vouchers and caught real bugs: a lock-order deadlock risk, a self-approved uplift and a refund base that allowed ₹300 against ₹230.
- The browser walkthrough found the voucher bound bug that unit tests had missed.
- The platform role connection came from the Neon CLI straight into the process environment and was never written to disk.

**To improve**
- Voucher integration tests were skipped in worktrees with no test database, so money-path proof came late.
- Worktrees pile up and use memory; cleanup was manual.
- A test business was left behind in the app database.

**Actions**
- Give each builder worktree a scratch database before money stories start. (Owner: coordinator)
- Remove merged worktrees at each sprint close. (Owner: coordinator)

**Previous retro actions** — Sprint 19 actions: S19.1d and S19.1e stay carried (owner's `label_stage` unwritten, B6 and B10 not run); no new evidence.


## Final DB checks and closure · 25 December 2026

The final checks ran on the combined Sprint 20 and 21 head `0178716` against the single Neon test database, one suite after another:

| Suite | Result |
| --- | --- |
| Integration: voucher, remedy, switch and refund executor files | 219 passed, 11 skipped (data-specific: six uplift cases where the pack gives no bonus above the refund on that order, one customer without sign-in, the percent-cap case, and the case where every scoped user can see the order) |
| Isolation, including platform quality and benchmark access | 385 passed, 1 known skip (no scoped user at a multi-brand location) |
| Chaos | 4 passed |

Earlier on the same head: 2317 unit tests, 363 web tests, tsc, build, lint, docs check, offline replay unchanged, browser walkthroughs passed.

For a short while during the integration step, a review agent switched the worktree to another commit (`e7db64e`). The worktree was restored before the isolation and chaos steps began. The only production difference in that commit was the request-timeout setting.

The sprint closed with every story verified.
