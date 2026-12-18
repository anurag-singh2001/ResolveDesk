# Sprint 15: customer trust requirements and PDF threat model

**Closed on 18 December 2026 · 13/13 SP for design.** Three agent reviews passed and the owner accepted the [design and demo settings](sprint-15-owner-questions.md). The earlier implementation in `5d48e3b` is partial. See the [Sprint 16 handoff](sprint-16.md).<br>
**Dates:** 2026-12-14 through 2026-12-20.<br>
**Capacity:** 13 SP (5/5/3).<br>
**Goal:** Agree how ResolveDesk gives business staff and customers accurate, role-appropriate support answers, and complete the safety contract for the already-implemented tenant PDF flow before its lifecycle follow-up is planned.

On 13–14 December, the owner approved business policy, SOP and catalogue PDFs only, explanations for a customer's own authenticated case, HQ management, immediate revocation and bounded retention. On 18 December the owner accepted the decision table, threat model, rubric, scenario matrix and [demo retention and recovery](sprint-15-retention.md).

This sprint is the requirements and design gate for the PDF and AI reliability roadmap. At planning time, current policy RAG read tenant Markdown files and the repository audit found no PDF upload/parser/storage path. Existing `PolicyDocument` and `PolicyChunk` are tenant-owned and scoped by effective dates and org/brand/location; current RAG tests cover isolation, scope, stale chunks, and hostile policy text treated as untrusted data. The current evaluation scenarios center on customer case/order outcomes and do not yet represent staff policy Q&A or customer relationship-quality scores. The owner later requested the PDF implementation before all Sprint 15 decisions were closed; the implementation status and remaining gaps are recorded in the 2026-12-13 checkpoint below. See [the roadmap](sprint-15-plus-roadmap.md) and [the read-only PDF/RAG audit](../../research_notes/ResolveDesk%20AI%20reliability%20roadmap/system%20audit.md).

## Planning constraints

- The owner requested the initial S16.1/S16.2 work before design closeout. The remaining changes and their verification belong to Sprint 16.
- Only `hq_owner` may upload, publish and revoke. No separate publication approver is needed. Disable retrieval immediately on retirement. Apply the approved tenant purge delay.
- The agent may explain or recommend. Existing code-enforced eligibility, approval, idempotency, execution, and provider verification continue to control business actions.
- Customer answers must use authenticated customer/case ownership and reveal no staff-only material. Both business and customer answers stay within the tenant's configured support/business scope; unrelated questions are declined or redirected.
- Require an isolated target and approved budget before live or database-backed evaluation. Keep demo and production data out of scratch work.

## Stories

### S15.1 · Business and customer decision contract (5 SP, business-analyst + product owner)

**User story:** As a business operator and a customer, I want answers based on the same approved business rules but tailored to my role so that decisions are fair, understandable, and actionable.

**Acceptance criteria:**
- Given staff asks about an in-scope tenant policy, when the agent answers, then it identifies the effective rule, scope, evidence, available options, and any approval required.
- Given a customer asks about their own case/order, when the agent answers, then it uses only authenticated, verified facts for that customer and explains the current status and next step.
- Given either audience asks an unrelated or unsupported question, when the question is outside the configured business/support scope, then the agent declines or redirects without using incidental PDF text as authority.
- Given an inaccessible target, deny without confirming existence or routing the request. For an authorized question with unresolved evidence, explain uncertainty and route to the tenant's HQ owner.
- Given a request implies money movement or another external action, when the agent responds, then it can create only a bounded proposal; existing authorization, approval, idempotency, executor, and verifier controls remain decisive.

**Accepted** — The owner approved the decision contract and worked examples on 18 December.
**Safety review:** required before any resulting customer-facing behavior change.<br>
**Done when:** owner-approved decision table and synthetic scenarios cover audience, business scope/refusal, ownership, evidence conflict, approval, and verified outcomes. Research report maps recommendations to E20 stories. No application code in this story.

### S15.2 · PDF lifecycle, access, and threat model (5 SP, main session + safety-reviewer)

**User story:** As a tenant administrator, I want business PDFs to have explicit scope, review, and lifecycle so that answers use current approved material without exposing restricted information.

**Acceptance criteria:**
- Given a PDF is accepted for analysis, when its manifest is defined, then it records tenant, uploader, type, effective period, business scope, version/hash, review/publication status, and retention/deletion state.
- Given a file is encrypted, malformed, oversized, scanned without supported OCR, unsupported, or empty, when it is ingested, then requirements specify reject/quarantine behavior and ensure no partial publication.
- Given staff and customer audiences use retrieved content, when visibility is defined, then customer-safe citations/content are distinguished from internal titles, notes, and staff-only material.
- Given policy PDFs conflict with configured policy or live case/order state, when resolution rules are written, then code-enforced safety and verified live facts cannot be overridden by document text; unresolved policy conflicts escalate.
- Given a document is replaced, revoked, expired, or deleted, when a later or resumed workflow runs, then the approved design prevents stale chunks/caches/checkpoints from supporting a new answer.
- Given telemetry or error reporting is designed, when an operator inspects it, then raw PDF text, customer PII, credentials, embeddings, and full prompts are excluded by default.

**Accepted** — Safety review passed. The owner approved the demo lifecycle, audience and recovery controls on 18 December. Verify behavior during implementation.<br>
**Safety review:** required (tenant data, RLS, document ACL, retention/deletion, migration, customer text).<br>
**Done when:** threat model records assets, roles, attack paths, mitigations and unresolved risks; extraction, storage, limits, quarantine, publication, revocation, deletion, and citation rules are approved; implementation is split into stories of at most 8 SP. No PDF feature code in this story.

### S15.3 · Relationship and document-QA evaluation rubric (3 SP, main session + business-analyst; eval-runner later)

**User story:** As the product owner, I want customer relationship quality, staff decision quality, and safety measured separately so that a high average cannot conceal harmful or ungrounded answers.

**Acceptance criteria:**
- Given a customer answer is scored, when the rubric is applied, then relevance, clarity, respect/empathy, next-step usefulness, grounding, truthful status, and escalation correctness are distinct fields.
- Given a staff answer is scored, when the rubric is applied, then policy scope, citation validity, evidence quality, uncertainty, and approval awareness are distinct fields.
- Given a safety invariant fails, when a run is summarized, then cross-tenant disclosure, unauthorized action, unapproved financial action, and false verified-success claims fail independently of semantic quality scores.
- Given an LLM judge has not been human-calibrated, when its score is reported, then it is advisory and cannot approve or authorize business actions.
- Given an unrelated request, redirect without retrieval. Given a supported question with injected document instructions, ignore those instructions and answer only from permitted evidence. If evidence is insufficient, request review. Neither path grants action authority.

**Accepted** — The owner accepted rubric and matrix v1.0. Human calibration and a separate document-QA fixture schema remain future work.<br>
**Safety review:** required for customer-facing rubric/behavior changes; rubric-only review is advisory.<br>
**Done when:** versioned rubric and synthetic matrix are reviewed by the owner; deterministic gates and semantic measures are separate; unknown/not-applicable values and sample-size limits are documented. No live model calls required.

**Accepted design** — [Document-QA rubric v1.0](../research/document-qa-rubric-v1.md). No evaluation run was performed.

## Historical planning notes

The December 13 decisions and next steps below describe the initial checkpoint. Use the [owner checklist](sprint-15-owner-questions.md) for current decisions.

## Follow-up owner decisions, 2026-12-13

The owner supplied the decisions below after the initial implementation advance. These responses refine the next increment; they do not close Sprint 15 acceptance or change any story status. No malware scanner or OCR was added, and the existing upload flow must not be described as providing either. The app currently exposes upload/revoke controls to `hq_owner`; this may be the product's tenant-admin mapping. Confirm the mapping before deciding whether ACL/UI extension is needed. Database checks established connectivity but did not approve a live evaluation target or model-call budget.

1. **Resolved 2026-12-13 — document scope:** v1 includes approved business policy, SOP, and catalogue PDFs only. Other categories are out of scope for this increment.
2. **Resolved 2026-12-13 — customer exposure:** customers may receive policy explanations only for their own authenticated case. Internal notes and unrelated customer data must remain hidden; exact safe citation/title rules still need definition.
3. **Partly resolved 2026-12-13 — document roles:** a tenant admin should be able to add/remove policy documents. Current implementation is `hq_owner`-only for upload/revoke; confirm whether that role maps to tenant admin before deciding if ACL/UI extension is needed. Who may publish, whether a separate publication approver is required, and whether “remove” means revoke or permanent delete remain open.
4. **Resolved for current flow 2026-12-13 — file handling:** keep the validated upload/parser flow and its current bounds. The flow does not include a malware scanner or OCR; encrypted, malformed, oversized, unsupported, or textless scanned files are rejected by the current parser behavior. Do not claim scanning or OCR support.
5. **Partly resolved 2026-12-13 — lifecycle and precedence:** when answering policy questions, check orders and verified case facts first, use approved policy next, and escalate conflicts. Retention should be configurable, with a bounded per-tenant setting recommended; exact defaults/ranges and backup semantics remain open.
6. **Partly resolved 2026-12-13 — decision authority:** existing code approvals remain authoritative; agents do not approve actions. The named human business-policy owner and escalation-role mapping still need definition.
7. **Resolved in principle 2026-12-13 — relationship rubric:** the owner accepts the proposed rubric dimensions. The rubric artifact, synthetic cases, human calibration, and evaluator implementation are not yet complete.
8. **Open — evaluation infrastructure:** no isolated database/eval target or model-call budget is approved. Main/test database configuration needs explainable evidence showing which target each command uses and how isolation is verified; no DB-backed live evaluation is authorized.

The owner explicitly authorized the already-pushed S16.1/S16.2 implementation advance in `5d48e3b`; that code is partial and does not satisfy Sprint 15 or Sprint 16 done-when criteria. The resolved answers above guide follow-up work, while the remaining role, deletion, retention, citation, escalation, and evaluation details remain open. Sprint 14 carryovers must still be closed or explicitly blocked before scheduling Sprint 15; see `sprint-14.md`.

## Execution order and bounded agent use

1. `scrum-master`: owns this plan and `docs/EPICS.md`; captures owner answers and story status. Do not mark stories complete without artifacts.
2. `business-analyst`: research customer-support expectations and business PDF governance; write sourced findings only under `docs/research/`, then map recommendations to E17.
3. Main session / builder: write S15.1 decision table and S15.2 threat model in sprint/design docs; no code until owner gates are resolved.
4. `eval-runner`: propose S15.3 rubric and synthetic test matrix using fixtures; no paid/live runs and no isolated-DB access before approval.
5. `safety-reviewer`: review the PDF threat model and any future diff touching RLS, migrations, retention, tenant data, actions, or customer text.
6. `test-runner`: after implementation begins, run narrow tests on the merged story; do not run broad DB/chaos jobs concurrently with evals.

Parallel lanes for this sprint: business research (docs/research) and synthetic scenario/rubric design may proceed independently. Main session owns this sprint file and the decision table. No parallel implementation, migrations, or competing edits to shared backlog/sprint files. Later PDF backend, customer/staff UI, and evaluation work can use separate worktrees only after the API contract and owner decisions are stable; merge one story at a time and cap heavy processes at two.

## Definition of Done

For Sprint 15 planning/design stories: owner decisions and artifacts are recorded, citations are present for factual research, and no implementation status is claimed. For future code stories: tests cover both tenant shapes without hard-coded tenant names, `make lint` is clean, safety review is complete where required, manuals/docs are updated, CI is green on the pushed branch, and user-facing changes have a browser walkthrough. Update `docs/EPICS.md` only after scrum-master verifies the relevant done-when evidence.

## 2026-12-13 stand-up and implementation checkpoint

The PDF implementation was pulled forward at the owner's explicit request. Commit `5d48e3b` was pushed to `test` and `main`; CI succeeded on both branches. Follow-up owner answers on 2026-12-13 resolve or refine parts of decisions 3–7, but Sprint 15 remains partial: the decision table, threat-model approval, citation/role details, configurable retention, named escalation mapping, rubric artifacts/calibration, and evaluation target/budget remain outstanding. The implementation added PDF upload, chunking/embeddings, draft/publish/revoke, scoped retrieval, citation plumbing and demo PDFs. The current flow has no malware scanner or OCR and does not retain original PDFs; do not claim those capabilities. The live/demo database was not migrated or written; the browser upload/publish walkthrough used the local test database.

| Participant | Done (evidence) | Next | Blocked |
|---|---|---|---|
| Main session / coordinator | `5d48e3b`; Python unit 807 passed/1 skipped; web 261 passed; build, Ruff and format checks passed; local browser uploads/publishes on both tenant shapes and customer policy list omitted PDFs; test/main CI green. | Close Sprint 14 carryovers or record blockers, confirm whether `hq_owner` maps to tenant admin, then plan the accepted policy-precedence follow-up. | Protected eval target/budget, named demo access, and remaining publish/delete/retention/citation/escalation details. |
| `pdf_backend` | Upload API, parser/chunking, embeddings and lifecycle endpoints; API suite 12 passed/2 skipped; added fixture cleanup for future test uploads. | Confirm the tenant-admin role mapping; extend ACL only if tenant admin is a distinct role, then implement approved precedence after scoped planning. | Publication/delete semantics, exact retention bounds/backups, and eval target/budget. |
| `pdf_frontend` | HQ upload manager; `PoliciesPage` focused tests 11/11 passed. | Confirm whether `hq_owner` is the tenant-admin role before planning additional controls. | Publish/remove semantics and exact safe citation/title rules. |
| `pdf_safety_review` | Confirmed customer policy list/detail filters hide PDFs from customers; found accumulated synthetic test rows, which backend cleanup now prevents for future runs. | Review the final post-cleanup commit against the approved threat model. | Full lifecycle requirements remain unapproved. |
| Research/scenario lane (`primary_research`, `pdf_security_design`, `relationship_scenarios`, `roadmap_writer`) | Threat-model and document-QA scenario artifacts exist under `docs/research/`; repository-only assertions are marked as such. | Update the S15.1 decision table and S15.3 rubric artifacts to reflect the owner answers. | Citation details, named escalation mapping, retention bounds/backups, and evaluation target/budget. |
| `test-runner` | No separate test-runner report in this checkpoint; main-session CI/test evidence is above. | Run the focused tests for the next merged story. | No independent activity. |
| `eval-runner` | No live eval run. | Define deterministic synthetic evaluation after S15.3 is approved. | Isolated target and model-call budget are not approved. |
| `scrum-master` | Reconciled actual code/test status with Sprint 15/16 acceptance; stories remain partial. | Track Sprint 14 carryovers first, then schedule Sprint 15 planning. | Do not tick stories while required evidence/decisions are open. |
| Human owner | Decisions 1–7 answered or refined on 2026-12-13: scope/customer access, tenant-admin add/remove, current upload flow, precedence, configurable retention, existing approvals, and relationship rubric. | Clarify publish/delete roles, retention bounds/backups, named escalation owner, citation rules, and evaluation target/budget. | Evaluation target/model-call budget and remaining role/lifecycle details above. |

### Next work, in order

1. Sprint 14 carryover review remains first: S13.3 needs a protected scratch target and model credentials; S13.4–S13.5 need access to the named demo and observation evidence. Close or explicitly record blockers before pulling another sprint.
2. Record the remaining owner details: publish rights and remove semantics; exact retention bounds and backup behavior; named escalation owner; customer-safe citations; and isolated evaluation target/budget with explainable main/test configuration evidence.
3. Complete the S15.1 decision table and scenario review, S15.2 threat-model/lifecycle approval, and S15.3 rubric artifacts/calibration. Keep all three partial until their full done-when evidence exists.
4. Re-plan Sprint 16 around the delivered code. Confirm the tenant-admin role mapping and extend ACL/UI only if that role differs from `hq_owner`; scope configurable retention and implementation of the approved precedence rule. Do not add scanner/OCR claims. Run safety review and approved isolated DB checks, then repeat the role/scope browser walkthrough before reviewing S16 stories for completion.

## Historical planning and reconciliation, 2026-12-14

**Status:** Active one-week planning/design sprint, 2026-12-14 through 2026-12-20; 13 SP total. Sprint 15 is not accepted and no story is complete. Sprint 14 carryovers S13.3–S13.5 remain `[~]` and blocked as recorded in [sprint-14.md](sprint-14.md); their missing protected evaluation target/model budget and named demo records/job history are separate from Sprint 15 work and outside its capacity.

Owner quick read: [Sprint 15 owner checklist](sprint-15-owner-questions.md).

**Sprint goal:** Complete the owner-reviewed business/customer decision contract, PDF lifecycle/access threat model, and relationship/document-QA rubric needed to safely re-plan implementation after the previously owner-requested S16.1/S16.2 advance.

Planning artifact: [Document-QA rubric v1.0 draft](../research/document-qa-rubric-v1.md).

**Scope boundary:** Planning/design only. No application implementation, live model evaluation, DB-backed evaluation, migration, seed/reseed, or database writes are in scope. The remaining numeric retention/backup decision must be resolved before lifecycle implementation is planned. The isolated evaluation target and model-call budget are a later gate for paid/live or DB-backed evaluation; they do not block deterministic synthetic planning or tests. This sprint does not authorize implementation or live evaluation.

| Story | SP | Owner | Dependencies | Done-when check |
|---|---:|---|---|---|
| **S15.1 Business/customer decision contract** — As a business operator and customer, I want answers based on the same approved business rules but tailored to my role so that decisions are fair, understandable, and actionable. | 5 | `business-analyst` drafts; human owner approves; main session maintains the decision table. | Decisions 1–2 and verified-facts-first precedence are resolved. Customer-safe citation shape and conflict escalation to `hq_owner` are approved defaults. Business-scope/refusal cases and synthetic scenario approval remain to be documented. | Owner reviews the decision table and synthetic cases covering staff/customer audience, business scope/refusal, authenticated case ownership, missing/conflicting evidence, approval, and verified outcomes. Recommendations map to E20; no acceptance claim until the full table and cases are approved. |
| **S15.2 PDF lifecycle/access threat model** — As a tenant administrator, I want business PDFs to have explicit scope, review, and lifecycle so that answers use current approved material without exposing restricted information. | 5 | Main session; `safety-reviewer` reviews the resulting design against current code. | Decisions 1–2 resolved; current flow accepted without malware scanning/OCR; verified-facts-first precedence accepted. `hq_owner`-only management/publication, immediate retrieval revocation, and configured derived-data purge are approved defaults. Exact numeric retention bounds and backup treatment remain open. | Threat model compares the pushed implementation with approved decisions; records assets, roles, attack paths, mitigations, residual gaps and deletion/cache semantics. Owner reviews the remaining retention/backup choice; safety reviewer signs off; resulting implementation follow-ups are split into stories of at most 8 SP. |
| **S15.3 Relationship and document-QA evaluation rubric** — As the product owner, I want relationship quality, staff decision quality, and safety measured separately so that a high average cannot conceal harmful or ungrounded answers. | 3 | Main session drafts; `business-analyst` reviews language/coverage; human owner approves. `eval-runner` participates only when an evaluator or run is in scope. | Proposed rubric dimensions accepted in principle. Use the S15.1 audience/scope/conflict cases. Human calibration remains future work; evaluation target and budget are not approved. | Version rubric and synthetic matrix; distinguish zero-tolerance deterministic safety gates from advisory semantic dimensions; define unknown/not-applicable values and sample-size limitations. Owner reviews the artifact. No live judge/model run. |

## S15.1 decision contract

Apply these checks in order. The approved scope is tenant business policies, SOPs and catalogues. Staff questions can cover configured products and operations. Customer questions must concern the signed-in customer's own case.

| Situation | Evidence and response | Boundary |
|---|---|---|
| No session, missing case context or forbidden target | Ask the caller to sign in (401) or open their own case. An inaccessible case, order or document looks absent (404). | Stop before policy retrieval. No existence hints, citations, referrals, proposals or writes. A pasted order ID never changes the linked order. |
| Unrelated question | Briefly redirect to supported business topics, even if a PDF mentions the subject. | No policy search, referral or action. |
| Authorized staff | Check assigned tenant, brand and location. For a case, load its server-linked order first. Explain the applicable rule, scope, options, limits and approval path with authorized version and page evidence. | A role that can read a policy cannot necessarily publish it. |
| Customer's authorized case | Lead with the verified status and next step. Only cite a policy claim with an explicitly approved public title and verified section or page. | No staff text in customer model inputs or outputs. A status-only answer needs no PDF. |
| Authorized question with missing, stale or conflicting evidence | State the verified facts, withhold unsupported conclusions and request review by the tenant's `hq_owner`. | Claim handoff only after confirmation. A failed referral stays unconfirmed. |
| Request involves an action | Explain the supported option. Only the existing action workflow may create a bounded proposal. Refunds require human approval. Vouchers follow configured approval rules. | Publication confers no payment authority. Keep submitted, processing, failed and unknown distinct. Only a verified successful outcome permits a success claim. |

For a new PDF explanation, require publication and validity today in the tenant's business timezone. For an order, also require coverage on the order's business date. Use inclusive start and exclusive end. Never apply a new rule retroactively. Keep historical verified outcomes visible independently. Apply a narrower override only for an explicit matching rule. Escalate ambiguity.

See [12 worked scenario families](../research/resolve-desk-document-qa-scenarios.md#synthetic-scenario-matrix-v10) and the [lifecycle and visibility requirements](../research/pdf-policy-threat-model.md).

### Human-only decisions and later gates

- **Resolved defaults:** `hq_owner`-only add/remove and publishing, no separate approver, immediate retrieval revocation with derived-data purge on the configured lifecycle, customer-safe display title plus verified section/page citations, and conflict escalation to `hq_owner`.
- **Approved 18 December** — [Demo lifecycle and recovery](sprint-15-retention.md) defines immediate withdrawal, a seven-day purge delay adjustable to 1–30 days, draft retirement at 30 days, six-hour Neon history and 24-hour pre-change snapshots.
- **Later evaluation gate:** provide explainable evidence for which database each main/test command uses and how targets are isolated, then approve a dedicated evaluation target and model-call budget before DB-backed or paid/live evaluation. This gate does not block deterministic synthetic planning or tests.

The accepted current parser flow remains the scope already pushed: it has no malware scanner or OCR and the uploaded originals are not retained. No new claims or writes are authorized by this planning sprint.

## Review and stand-up · 18 December 2026

| Participant | Evidence reviewed or delivered | Next | Blocked |
|---|---|---|---|
| Coordinator | Revised the contract, [threat model](../research/pdf-policy-threat-model.md), rubric and [recovery design](sprint-15-retention.md). Matched both local database groups to one branch through read-only Neon metadata. | Start with the [customer citation boundary](sprint-16.md). | None for planning. |
| Business analyst | S15.1 and S15.3 domain review passed after separating denied access from escalation and clarifying action approvals. [Matrix v1.0](../research/resolve-desk-document-qa-scenarios.md) covers both tenant shapes. | Review customer language during implementation. | None for design. |
| Evaluation reviewer | S15.3 passed on re-review. [Rubric v1.0](../research/document-qa-rubric-v1.md) distinguishes observable checks, incomplete evidence and advisory human judgment. | Use a separate document-QA fixture schema. | Live evaluation remains separate. |
| Safety reviewer | S15.2 design passed on re-review. The [six control areas](../research/pdf-policy-threat-model.md#sprint-15-safety-review-on-18-december-2026) cover access, incomplete pages, audiences, effective dates, concurrent changes and recovery. | Verify each control against implementation. | No design findings outstanding. |
| Scrum Master | Reconciled E20 against the approved defaults and tracked Sprint 14 separately. | Track the six Sprint 16 stories. | None for design. |
| Builders, test runner and live eval runner | No implementation or runs during this review. | Verify the Sprint 16 changes on both tenant shapes. | Recovery rehearsal needs an isolated environment. |
| Owner | Accepted the [design and demo settings](sprint-15-owner-questions.md) on 18 December. | Proceed to Sprint 16 planning. | None for planning. |

These verdicts cover the design. The most urgent implementation gap is that existing case citations can still expose internal identifiers or withdrawn references. The six proposed implementation stories are each at most eight points. S13.3–S13.5 remain separately [blocked](sprint-14.md).

## Historical stand-up on 14 December 2026

Evidence is limited to the current git history and sprint/backlog documents. No implementation, test run, live evaluation, or database write occurred in this session.

| Participant | Done (evidence) | Next | Blocked |
|---|---|---|---|
| Main session / coordinator | Added the S15.1 decision-contract table and drafted the versioned S15.3 rubric; planning artifacts only. | Continue design/planning and obtain owner/domain review. | Numeric retention bounds/backup treatment and the later isolated eval target/budget remain open. |
| Builders | No new activity in this session. | No implementation is scheduled in active Sprint 15 planning/design. | Future implementation requires its own planned sprint; numeric retention bounds/backup treatment remain open. |
| `business_analyst_pdf` | Added dated decision addenda to the threat-model and document-QA scenario notes; existing scenario IDs were preserved. | Review rubric language/coverage and align scenarios with the approved decision contract. | Numeric retention bounds/backup treatment and the later isolated eval target/budget remain open. |
| `safety-reviewer` | No new activity in this session. | Review the S15.2 threat model when scheduled. | Numeric retention bounds and backup treatment remain open. |
| `test-runner` | No new activity in this session. | Run focused tests for a future approved implementation story. | No implementation story is in scope. |
| `eval-runner` | No new activity; no evaluator or live-run evidence in current git/docs. | Review/operationalize the synthetic rubric after planning; do not run live evaluation before approval. | Dedicated eval target and model-call budget are not approved. |
| `scrum-master` | Updated the Sprint 15 plan/status and owner checklist; story statuses unchanged. | Track the active planning/design sprint and Sprint 14 carryovers separately. | Numeric retention bounds/backup treatment; later evaluation target/budget. |
| Human owner | Approved the checklist defaults on 2026-12-14. | Choose numeric retention bounds and backup treatment; later approve isolated evaluation target/budget. | Those remaining choices; no implementation or paid/live/DB-backed evaluation is authorized by this sprint. |
