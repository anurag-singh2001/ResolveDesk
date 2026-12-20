# Sprint 16 · Secure PDF ingestion and scoped retrieval

**Closed 20 December 2026** · E20 · 19–20 December · All six stories verified on `test` (31 of 31 SP). [Sprint 15 decisions](sprint-15-owner-questions.md) and the [safety review](../research/pdf-policy-threat-model.md#sprint-15-safety-review-on-18-december-2026) define the scope. Commit `5d48e3b` already delivered draft upload, indexing and basic publication.

**Goal** — Staff can trust the applicable rule and customers receive only approved evidence from their own case. A withdrawn PDF cannot support a new decision.

## Implementation order

Until explicit public approval exists, suppress PDF citations and keep restricted content out of customer answer generation. Preserve verified status and existing authorized Markdown behavior.

| Story and owner | User outcome and acceptance check | Dependency and evidence |
|---|---|---|
| S16.2a · 5 SP · API and safety | As a customer I can check my own case without seeing private material. Given a missing, foreign or unrelated target, when requested, return the appropriate sign-in or indistinguishable not-found response before evidence lookup or referral. For authorized cases suppress unapproved PDF content, references and metadata across case and approval surfaces. | First. Add both-shape regressions for DQA-04/05/11 and existing Markdown cases. Inspect actual serialized fields. |
| S16.1a · 5 SP · ingestion | As an HQ owner I can see whether every page was indexed. Given mixed text and image-only pages or failed extraction/embedding, when uploading, reject the whole file with safe feedback. For valid text PDFs preserve every page, enforce chunk and embedding limits, and prove bounded overlap without gaps or truncation. | Can run alongside S16.2a on separate files. Parser tests plus API rollback, malformed files, end-of-document retrieval and DQA-09. |
| S16.1b · 5 SP · backend and HQ UI | As an HQ owner I can review the exact version before publication. Given a complete draft, when publishing, bind reviewer, category, scope, dates, hash, public excerpt and public title/locator to the version. Default existing PDFs to staff only. Only HQ can manage. Concurrent revoke wins. | After 1a and 2a. One migration owner. Check tenant RLS, simultaneous requests, revoked membership, staff denial and browser review on both tenant shapes. |
| S16.2b · 8 SP · retrieval and workflow | As staff I can rely on current evidence after a pause. Given a stale source, wrong date, changed membership or conflicting rule, when retrieving, citing, resuming or dispatching, recheck authority and block unsafe work. Use explicit rule IDs for precedence. Allow only reviewed public passages for customers. Preserve verified outcomes without replay. | After 1b. DQA-01/02/03/06/07/08/10/11/12, including injected text, cached answers, stale approval, concurrent withdrawal and idempotent reconciliation. Check API, model inputs and UI. |
| S16.3 · 5 SP · lifecycle | As an HQ owner I can control when retired data is purged. Given two tenants with different settings, when cleanup runs, apply the [approved lifecycle](sprint-15-retention.md) only to eligible PDF derivatives for the correct tenant. Show deadlines, preview counts, respect holds and report overdue failures. | After 1b. Keep destructive cleanup disabled until S16.4 passes and activation is authorized. Test boundary instants, retries, untrusted demo clock, audit redaction, stale references, draft expiry and active-policy preservation. |
| S16.4 · 3 SP · operations and safety | As an operator I can recover safely. Given an isolated synthetic restore older than a revocation, when recovery is rehearsed, verify no withdrawn material or completed payment returns to active use. Without independent evidence keep restored PDFs disabled. | After 2b and 3. Record restore point, isolation, reconciliation checks, copy expiry and cleanup evidence. Use a disposable target. |

## Verification on 19 December 2026

- **Build and safety** — S16.2a (`766d57d`) and S16.1a reached `test` together. Safety review passed. CI passed for the [initial push](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50366628689) at `dd73501` and the [refresh fix](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50463932374) at `0b8e88e`. All 12 policy-page tests and the production web build passed.
- **Local embedding model** — Both demo PDFs and a dense synthetic PDF produced 19 valid 384-dimensional vectors across five pages. The cleaned text had no gaps. A query for the last clause ranked its chunk first.
- **Browser** — BrewCo and Spice Route HQ owners uploaded, published and revoked walkthrough copies. Scoped staff could read the published documents without management controls. Customers saw no uploaded PDFs. The first run exposed stale text after publication. After the fix, the Spice Route link and text appeared without a reload and both test copies disappeared from browsing on revocation. The 390 px Spice Route walkthrough also checked the customer's empty case list.
- **Integration** — The first focused run against `resolvedesk_test` passed 58 checks with two skips. The final policy suite passed 33/33, including the replacement brand and location checks, whole-file rejection on incomplete extraction or indexing, and a six-query limit per list. Across both runs, 73 distinct checks passed. The case and approval tests preserved authorized Markdown links and excluded private PDF references on both tenant shapes.
- **Final browser check** — After `162afa5` batched authorized reads, the HQ lists and document cards appeared in about 3.2 and 3.7 seconds across the two demos. Original policies remained available and both revoked copies stayed out of browsing. The case owner saw the verified pending status. A different customer and a different tenant received identical denial messages.
- **Acceptance on test** — [CI for `162afa5`](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50464460731) passed with 813 Python tests, one inapplicable refund-cap skip, 262 web tests and a successful production build. `make lint` passed with 323 files formatted. The HQ, franchisee and location manager manuals reflect the new behavior.

### S16.1b · HQ publication review

- **Acceptance on test** — [CI for `2655dc5`](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50509841159) passed with 837 Python tests, one skip, 278 web tests and a successful production build. Safety re-review, `make lint` and `make docs-check` passed.
- **Database checks** — The first run passed 247 checks. A connection closed during `seeded_history` setup, leaving 16 decision-source tests with setup errors. All 16 passed on retry, bringing the total to 263 distinct passing checks. Only `resolvedesk_test` moved to migration 0039. The demo stayed at 0037.
- **Browser** — With real local embeddings, the HQ reviewers compared the file hash and reconstructed page text with each original. BrewCo approved one exact passage for future use. Spice Route published for staff only at a 390 px viewport. In both businesses, scoped staff had read-only access, customers saw no PDF and HQ revoked the walkthrough copies.
- **Next** — S16.2b will recheck permission, scope and withdrawal when retrieving evidence and resuming work. PDF passages remain excluded from customer answers.

## S16.2b verification · 20 December 2026

- Applied 0038 and 0039 to the demo. Runtime isolation and business data counts were unchanged. No reseed or refresh.
- Added opt-in case policies, reviewed customer excerpts, scope checks and decision revalidation. Stale decisions require review. In-flight operations keep their original provider key.
- The safety reviewer found no issues. The focused workflow suite passed 73 checks. Browser checks covered both tenant packs, manager permissions, same-business and cross-business denial, HQ withdrawal and the handbook. The first phone check exposed grid overflow. The fixed layout fit at 360 and 390 pixels.
- Implementation `ac1c967`, HQ routing and staff page reference `6bfd0d0`, voucher eligibility correction `53b988b`. [Test branch CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50545789662) passed. Local lint, generated references, docs checks, web build, 291 web tests and 851 unit tests passed. One unit check did not apply to the tenant.
- Neon test database passed 36 original checks and six additional checks. The disposable PostgreSQL 16 + pgvector run covered all 2,040 integration, isolation and chaos checks. It passed 2,022 with 16 skips and two voucher refusal failures. The shared validator was restored. Both failures passed in the targeted rerun of 259 checks (257 passed, two configuration skips). The separate HQ routing and graph rerun passed 187 with two configuration skips. Rerun counts overlap the original suite.
- On the fixed build, browser reports for quality and food quality showed only the approved customer passage. Staff saw the correct version and page. Each simulated voucher stayed within its business limits. Withdrawal removed the passage while preserving verified issuance. The handbook search, RAG guide, log and progress display were checked locally.
- No live model or payment provider was used. Demo content remains unchanged. Retention preview and lifecycle settings were deferred to S16.3. Cleanup remains disabled.

## S16.3 and S16.4 verification · 20 December 2026

- The Neon test database moved from 0039 to 0040. Row counts and forced RLS were unchanged. The demo history window remained six hours. No shared restore, new snapshot or purge was requested.
- HQ preview, explicit replacement, holds, retirement and the preview-only operator command use tenant-scoped transactions. Destructive tests run exclusively on a disposable loopback cluster. The separate scheduler records elapsed retirements without deleting content.
- The first isolated rehearsal passed five checks. Two tenant shapes each exercised independent recovery evidence and incomplete evidence. Old references were blocked, the original payment key was reconciled without a second send, and each database copy was verified absent on exit.
- Browser checks covered different delays for two businesses, persistence, invalid input, hold and release, explicit replacement, unchanged frozen deadlines, restricted roles and a 360-pixel layout. The safety reviewer cleared the fixes for stale holds, clock alignment, search revocation, extreme dates and the purge guard.
- [CI run 50600598611](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50600598611) passed on `test` at `8902757`. Lint and documentation checks passed. Local results were 867 unit checks passed (1 skipped), 2,040 integration, isolation and chaos checks passed (16 skipped), 298 web tests passed and a successful web build.
- S16.3 preview on Neon test found zero due and eight legacy records requiring manual review. No retirement date was inferred.
- S16.4 repeated all five checks successfully on disposable PostgreSQL. The four synthetic restore points spanned 08:16:36–08:16:44 UTC on 20 December. Temporary copies expired on exit. All copies were confirmed absent by 08:16:47 UTC. No live provider or Neon restore was used.

## Closing stand-up and review · 20 December 2026

| Participant | Done (evidence) | Next | Blocked |
| --- | --- | --- | --- |
| Coordinator | Verified browser flows and CI at `8902757` | Verify the final handbook and promote after CI | None |
| S16.3 lifecycle and UI builders | HQ controls and tenant preview at `8902757` | Resolve narrower policy handling before shared deletion | None for demo |
| S16.4 recovery builder | Verified copy removal in the drill above | Keep the drill repeatable | None |
| Safety reviewer | Cleared the fixes listed above | Review any deletion proposal | None |
| Test runner | Regression and recovery results above | Retain both tenant shapes | None |
| Eval runner | No activity in this batch | Await isolated target and budget | Live evaluation deferred |
| Business analyst | No activity in this batch | Revisit answer scope at planning | None |
| Scrum master | Recorded six verified stories in EPICS | Estimate S17.1 at planning | None |
| Human owner | No activity in this batch | No decision required to close Sprint 16 | Shared deletion needs separate approval |

The first four stories passed the checks recorded above. S16.3 and S16.4 complete the remaining eight points. Sprint 17 remains proposed. Before any shared deletion, verify backup expiry and prevent new cases from falling back to a broader policy after removal of a narrower rule. See [operations](../developer/operations.md).

## Retrospective · 20 December 2026

The Sprint 15 recovery requirement now has a repeatable local drill. Legacy withdrawals without reliable dates still need manual review. Add a fresh-case regression for a purged narrow rule before considering activation. No separate prior retrospective action was recorded.

The closing table records each contributor’s work and the safety findings are listed above. There are no data for individual model attribution, first-pass rates, rework counts, missed findings or evaluation deltas.

## Parallel work and integration

1. Start S16.2a in the case and approval APIs and S16.1a in the parser and ingestion tests. Give each builder a separate checkout and isolated test target. Agree on the representation of missing or unapproved evidence first. Merge the customer protection first.
2. Assign one builder the S16.1b migration and publication API. The UI builder can work from agreed fixtures. Verify that existing PDF versions remain private without explicit approval.
3. After publication is stable, split S16.2b workflow checks from S16.3 cleanup. Serialize any changes to shared tables or retrieval code. Run S16.4 against a disposable synthetic restore before enabling cleanup. An old backup must never reactivate withdrawn evidence.

## Delivery checks

- For each implementation, follow the [handbook maintenance guide](../developer/maintenance.md). Update the affected `/docs` pages and [work log](../developer/work-log.md). In the RAG guide, distinguish what staff can publish from what case retrieval and customer answers can use. Keep progress in [EPICS](../EPICS.md), regenerate references with `make docs` and verify with `make docs-check`.
- Run separate builders only on independent files. Serialize shared migrations, API changes and merges. Cap heavy jobs at two. Use synthetic fixtures for both tenant shapes with no tenant-specific application logic.
- The test runner checks each merged story. Safety reviews tenant access, customer disclosures, lifecycle, approvals, migration and recovery before promotion. Exercise HQ, restricted staff and customer flows in the browser, including mobile.
- Promote through `test` to `main` after the required checks, green CI, documentation and walkthrough evidence. Track live model evaluation separately. The existing shared Neon branch is unsuitable for a restore rehearsal.
- New conversational answer flows belong to Sprint 17. This sprint secures the evidence and existing case surfaces. OCR, malware scanning, parser isolation and storing originals require separate scope before real tenant rollout.
