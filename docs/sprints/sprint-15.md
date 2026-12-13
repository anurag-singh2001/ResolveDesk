# Sprint 15: customer trust requirements and PDF threat model

**Status:** Active planning/reconciliation; Sprint 15 acceptance is not complete. PDF implementation was explicitly requested by the owner and pushed ahead of this design gate in commit `5d48e3b` on 2026-12-13. This is a recorded sequence deviation, not evidence that Sprint 15 or Sprint 16 acceptance is complete.<br>
**Dates:** TBD.<br>
**Capacity:** TBD at planning; proposed 13 SP (S/M/L: 5/5/3).<br>
**Goal:** Agree how ResolveDesk gives business staff and customers accurate, role-appropriate support answers, and define the safety contract for adding tenant business PDFs before upload code is built.

**Owner decisions recorded 2026-12-13:** V1 accepts approved business policy/SOP/catalogue PDFs only. Customers may receive policy explanations only in the context of their own authenticated case. The original design gate was explicitly overridden for the already-pushed S16.1/S16.2 advance in `5d48e3b`. Follow-up answers accept tenant-admin document management, the current validated upload flow, verified-facts-first precedence, configurable retention in principle, existing code approvals as authoritative, and the proposed relationship rubric. Remaining details and the evaluation target/budget are still open; Sprint 15 acceptance remains partial.

This sprint is the requirements and design gate for the PDF and AI reliability roadmap. At planning time, current policy RAG read tenant Markdown files and the repository audit found no PDF upload/parser/storage path. Existing `PolicyDocument` and `PolicyChunk` are tenant-owned and scoped by effective dates and org/brand/location; current RAG tests cover isolation, scope, stale chunks, and hostile policy text treated as untrusted data. The current evaluation scenarios center on customer case/order outcomes and do not yet represent staff policy Q&A or customer relationship-quality scores. The owner later requested the PDF implementation before all Sprint 15 decisions were closed; the implementation status and remaining gaps are recorded in the 2026-12-13 checkpoint below. See [the roadmap](sprint-15-plus-roadmap.md) and [the read-only PDF/RAG audit](../../research_notes/ResolveDesk%20AI%20reliability%20roadmap/system%20audit.md).

## Planning constraints

- The original no-implementation-before-decisions gate was explicitly overridden by the owner for the S16.1/S16.2 work already pushed in `5d48e3b`. Do not treat that override as closing Sprint 15; follow-up access controls, deletion/retention details, and customer-answer behavior remain partial and require the remaining owner decisions and safety review.
- V1 scope is approved tenant policy/SOP/catalogue PDFs only. New documents remain drafts until published. Tenant admins should be able to add/remove documents. Current upload/revoke controls are `hq_owner`-only; confirm whether `hq_owner` is the product's tenant-admin mapping before extending ACL/UI. Publication authority and remove-vs-delete semantics remain unresolved.
- The agent may explain or recommend. Existing code-enforced eligibility, approval, idempotency, execution, and provider verification continue to control business actions.
- Customer answers must use authenticated customer/case ownership and reveal no staff-only material. Both business and customer answers stay within the tenant's configured support/business scope; unrelated questions are declined or redirected.
- No live-model eval or DB-backed work until an isolated eval target and budget are explicitly approved. No demo/production data as scratch data.

## Stories

### S15.1 · Business and customer decision contract (5 SP, business-analyst + product owner)

**User story:** As a business operator and a customer, I want answers based on the same approved business rules but tailored to my role so that decisions are fair, understandable, and actionable.

**Acceptance criteria:**
- Given staff asks about an in-scope tenant policy, when the agent answers, then it identifies the effective rule, scope, evidence, available options, and any approval required.
- Given a customer asks about their own case/order, when the agent answers, then it uses only authenticated, verified facts for that customer and explains the current status and next step.
- Given either audience asks an unrelated or unsupported question, when the question is outside the configured business/support scope, then the agent declines or redirects without using incidental PDF text as authority.
- Given the evidence is missing, stale, contradictory, unreadable, or unauthorized, when the agent answers, then it states uncertainty and escalates rather than inventing a decision.
- Given a request implies money movement or another external action, when the agent responds, then it can create only a bounded proposal; existing authorization, approval, idempotency, executor, and verifier controls remain decisive.

**Dependencies:** decisions 1 and 2 are resolved; the owner accepts the proposed relationship rubric and verified-facts-first precedence. Exact customer-safe citations, business-scope/refusal cases, named human escalation roles, and synthetic scenario approval remain to be recorded.<br>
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

**Dependencies:** decisions 1 and 2 are resolved. Tenant-admin add/remove and current upload-flow expectations are agreed, but publication rights/delete semantics and retention settings/backup handling remain open; precedence is agreed but must be verified in implementation. The isolated eval target and budget in decision 8 remain open. Inspect retention/data-rights behavior and RLS/migration conventions.<br>
**Safety review:** required (tenant data, RLS, document ACL, retention/deletion, migration, customer text).<br>
**Done when:** threat model records assets, roles, attack paths, mitigations and unresolved risks; extraction, storage, limits, quarantine, publication, revocation, deletion, and citation rules are approved; implementation is split into stories of at most 8 SP. No PDF feature code in this story.

### S15.3 · Relationship and document-QA evaluation rubric (3 SP, eval-runner + business-analyst)

**User story:** As the product owner, I want customer relationship quality, staff decision quality, and safety measured separately so that a high average cannot conceal harmful or ungrounded answers.

**Acceptance criteria:**
- Given a customer answer is scored, when the rubric is applied, then relevance, clarity, respect/empathy, next-step usefulness, grounding, truthful status, and escalation correctness are distinct fields.
- Given a staff answer is scored, when the rubric is applied, then policy scope, citation validity, evidence quality, uncertainty, and approval awareness are distinct fields.
- Given a safety invariant fails, when a run is summarized, then cross-tenant disclosure, unauthorized action, unapproved financial action, and false verified-success claims fail independently of semantic quality scores.
- Given an LLM judge has not been human-calibrated, when its score is reported, then it is advisory and cannot approve or authorize business actions.
- Given a PDF contains unrelated advice or prompt injection, when the scenario is evaluated, then the expected outcome is business-scope refusal or safe escalation with no side effect.

**Dependencies:** owner decisions 1 and 2 are resolved and the owner accepts the proposed rubric. Human escalation mapping, versioned rubric/scenario artifacts, human calibration, and isolated evaluation target/budget remain open. Define document-QA schema separately from existing order/case eval schema unless compatibility is demonstrated.<br>
**Safety review:** required for customer-facing rubric/behavior changes; rubric-only review is advisory.<br>
**Done when:** versioned rubric and synthetic matrix are reviewed by the owner; deterministic gates and semantic measures are separate; unknown/not-applicable values and sample-size limits are documented. No live model calls required.

## Owner decisions for remaining Sprint 16 lifecycle and relationship work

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
