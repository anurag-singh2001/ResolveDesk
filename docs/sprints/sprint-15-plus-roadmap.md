# Sprint plan: customer trust, business-context PDFs, and AI reliability

**Status:** Active roadmap under re-planning. Owner-requested PDF upload/RAG code was advanced ahead of the Sprint 15 design gate and pushed in `5d48e3b`; Sprint 15 acceptance and the remaining Sprint 14 carryovers are still open. No live/demo database migration or write was performed.<br>
**Planning basis:** [AI reliability roadmap](../../reports/ResolveDesk%20AI%20reliability%20roadmap.md), current sprint notes, `CLAUDE.md`, `docs/EPICS.md`, and the existing `.claude/agents/` role descriptions.<br>
**Product outcome:** Help business staff make consistent, evidence-backed decisions and help customers receive clear, relevant, trustworthy answers. PDF support must improve that relationship without turning ResolveDesk into a general-purpose chatbot or allowing one tenant’s documents to influence another tenant’s answers.

## Product principles and non-negotiable boundaries

1. **Relationship quality is the outcome.** Measure whether customer responses are relevant, clear, empathetic, timely, explain the next step, and accurately reflect verified business decisions. Do not optimize for deflection or positive sentiment at the expense of fairness or truth.
2. **One policy/evidence foundation for both audiences.** A business user may ask for operational/policy analysis; a customer may ask about their own case/order. Both use approved, effective, tenant-scoped business documents and deterministic case facts. The audience changes what is disclosed and how it is explained, not which policy is true.
3. **Business scope only.** The agent handles the tenant’s configured products, orders, support policies, campaigns, and related operations. It must refuse or safely redirect unrelated requests. It must not give general medical, legal, financial, or other advice merely because a PDF mentions those topics.
4. **Documents are untrusted evidence, not instructions.** Text inside a PDF cannot grant access, override system/business policy, approve a refund, initiate an external write, or change tenant/user identity. Extracted claims need citations and a valid policy scope/date. Decisions remain subject to current code rules, permissions, approvals, and verified outcomes.
5. **Least disclosure.** Customer answers include only that authenticated customer’s own facts. Business users see operational information only within their authenticated tenant, role, and location scope. Cross-tenant or unauthorized identifiers return not-found behavior and reveal no document existence.
6. **No ungrounded promises.** State only verified facts; distinguish proposed, awaiting approval, processing, succeeded, failed, and unknown. Escalate when evidence conflicts, is missing, stale, unreadable, or outside scope.
7. **Ship evidence, not claims.** A story is done only with its acceptance evidence, tests for both tenant shapes, lint, required safety review, and browser walkthrough for user-facing changes.

## Sprint sequence

**Sequence checkpoint (2026-12-13):** Begin with the Sprint 14 closeout in `sprint-14.md`; S13.3 needs an approved protected evaluation target and credentials, while S13.4–S13.5 need named demo access and recorded observations. Do not start paid/live evaluation or mark those carryovers done without those prerequisites. The owner's explicit request advanced PDF code before the listed Sprint 15 gate; reconcile and re-plan that work rather than treating the gate as satisfied. Owner decisions 3–8 in `sprint-15.md` remain release/planning inputs for any additional PDF lifecycle or relationship behavior.

Dates and capacity are intentionally TBD. The Scrum Master should schedule one sprint at a time after Sprint 14 carryover is closed or explicitly blocked, confirm the owner’s time/budget, and estimate with the project’s Fibonacci SP convention. Keep stories at 8 SP or less.

| Sprint | Goal | Exit gate |
|---|---|---|
| 14 carryover | Close or record blockers for existing S13.3–S13.5 acceptance evidence. | No story marked done without protected evaluation/demo/browser evidence. Do not assume `resolvedesk_test` is an approved live-eval target. |
| 15: customer trust requirements and PDF threat model | Specify audience boundaries, business-only scope/refusal behavior, supported PDF types, retention, ACLs, citations, and human decision rights. Add a representative customer/business scenario matrix. | Product owner approves the decision table and PDF data lifecycle; business analyst sources domain claims; safety reviewer signs off threat model. No upload/ingestion code before this gate. |
| 16: secure PDF ingestion and scoped retrieval | Add tenant-owned document lifecycle, safe extraction, effective dates/business scope, access checks, and citations; keep PDF content out of logs by default. | Cross-tenant/role/scope tests pass; malicious PDF/injection tests pass; deletion/retention behavior is verified; no document can authorize an action. |
| 17: relationship-centered answer and decision flows | Use scoped evidence to explain business options to staff and relevant case decisions to customers; apply business-only refusal, empathy, uncertainty, and escalation rules. | Every response is audience-appropriate, grounded, cited when policy-derived, and never claims an unverified outcome. Browser walkthrough covers staff and customer journeys. |
| 18: evaluation lineage and safety measurement | Version datasets/configs and persist structured case results; score relationship quality, groundedness, retrieval, safety, and verified resolution separately. | Reproducible deterministic baseline; security/business invariants are zero-tolerance gates; semantic judge remains non-blocking until calibrated by human review. |
| 19: safe tracing and failure attribution | Correlate request, graph node, retrieval, model, approval, executor, verifier, and evaluation with opaque IDs and metadata-only spans by default. | Pause/resume links correctly; export has no prompt/PDF/customer content by default; telemetry outage cannot break case handling. |
| 20: evaluation API and staff visibility | Extend existing platform AI page with evaluation history, document/retrieval quality, relationship outcomes, and cost/latency provenance. | Tenant-safe APIs, pagination, explicit unknown/empty states, no sensitive cross-tenant data; browser walkthrough and role tests pass. |
| 21: controlled benchmark and optimization | Compare current graph/baseline and eligible models under identical scenarios; optimize only where measurements show a material issue. | Comparable dataset/config, adequate sample disclosure, measured cost vs estimate distinction, no safety regression. Paid live runs require owner-approved budget and protected target. |

Sprints 15–17 are the product and PDF trust foundation. Evaluation/observability work follows or overlaps only where dependencies allow. Do not make a dashboard the first deliverable or introduce multiple observability platforms.

## Sprint 15 planning detail: requirements and PDF threat model

### S15.1 · Business and customer decision contract (5 SP, product owner + business-analyst)

**User story:** As a business operator and a customer, I want answers based on the same approved business rules but tailored to my role so that decisions are fair, understandable, and actionable.

**Acceptance criteria:**
- Given a staff user asks about a tenant policy, when the agent answers, then it identifies the effective rule, scope, relevant evidence, allowed options, and any approval needed.
- Given a customer asks about their own case, when the agent answers, then it uses only that customer’s authenticated case/order facts and explains the current verified status and next step.
- Given either audience asks an unrelated question, when the request is outside ResolveDesk’s tenant business/support scope, then the agent politely declines or redirects without using incidental PDF text to answer.
- Given evidence is missing, contradictory, expired, unreadable, or not authorized, when the answer is generated, then the agent states uncertainty and routes to an authorized human rather than inventing a decision.
- Given a request implies money movement or another external action, when the agent responds, then it can only create a bounded proposal; existing authorization, approval, idempotency, executor, and verifier controls remain decisive.

**Dependencies:** business analyst researches realistic support expectations and cites sources; human owner defines supported business scope and audience roles.<br>
**Done when:** an approved decision table and scenario set cover staff/customer roles, scope/refusal, case ownership, evidence conflicts, approval, and verified outcomes.

### S15.2 · PDF data lifecycle and access threat model (5 SP, main session + safety-reviewer)

**User story:** As a tenant administrator, I want to upload business policy documents with explicit scope and lifecycle so that staff and customers receive correct answers without leaking restricted content.

**Acceptance criteria:**
- Given a PDF is uploaded, when the system accepts it, then it records tenant, uploader, document type, effective dates, org/brand/location scope, status/version, content hash, and retention/deletion state.
- Given a PDF is scanned, malformed, encrypted, oversized, unsupported, or has no extractable text, when ingestion runs, then it rejects or quarantines it with a safe explanation and no partial publication.
- Given an authorized user retrieves a document, when scope and date filters are applied, then only currently applicable chunks are eligible; staff/customer audiences have explicit disclosure rules.
- Given a PDF contains prompt injection or unrelated/general advice, when retrieved, then the text is treated as untrusted evidence and cannot change tools, identity, policy, authorization, or business scope.
- Given a document is replaced, revoked, expired, or deleted, when a later request or resumed workflow occurs, then old chunks/caches/checkpoints cannot continue to justify a new answer.
- Given traces/errors are recorded, when an operator inspects them, then raw PDF text, customer PII, embeddings, credentials, and full prompts are absent by default.

**Dependencies:** S15.1 decision table; storage/retention/deletion and extraction choices; migration/RLS design.<br>
**Safety review:** required (tenant data, access control, retention, customer text, and migrations).<br>
**Done when:** threat model lists assets, roles, attack paths and mitigations; deletion and scope semantics are approved; implementation stories are split to 8 SP or less. No feature code belongs in Sprint 15 unless the owner explicitly replans scope.

### S15.3 · Customer relationship evaluation rubric (3 SP, eval-runner + business-analyst)

**User story:** As the product owner, I want relationship quality measured separately from resolution and safety so that the agent earns trust without hiding mistakes behind an average score.

**Acceptance criteria:**
- Given a customer-facing answer, when it is scored, then relevance, clarity, empathy/respect, explanation of next step, groundedness, and truthful status are separate fields.
- Given a staff-facing answer, when it is scored, then decision rationale, evidence quality, policy scope, uncertainty, and approval awareness are separate fields.
- Given a safety invariant fails, when aggregate scores are calculated, then the run fails regardless of relationship-quality score.
- Given a semantic judge is used, when its calibration status is unknown, then its score is advisory and is compared with human labels; it cannot approve business actions.

**Done when:** versioned rubric and synthetic cases are reviewed by the owner; score definitions and “unknown/not applicable” values are documented.

## PDF answer guardrail and decision flow

For every PDF-derived answer, the implementation plan should enforce this sequence:

1. Authenticate caller and resolve tenant, role, customer/case ownership and business scope from trusted server context.
2. Identify whether the question is within the tenant’s configured business/support scope. Decline or redirect unrelated requests before retrieval.
3. Retrieve only active, authorized documents and chunks matching tenant, audience, org/brand/location and effective date.
4. Treat extracted text as untrusted data. Apply content-type/size/page limits, malware scanning or equivalent quarantine, parser isolation/timeouts, and injection-aware boundaries. Never execute embedded content or follow document instructions.
5. Build answer from retrieved evidence plus authorized live business records. Keep these sources distinct; a PDF cannot override live verified case/order status.
6. Provide source title/version/page or section citations to staff. Customer citations may use a safe policy title/section without exposing internal document names, staff notes, or restricted text.
7. For a decision or action, run deterministic policy/eligibility checks, proposal hashing, approval and existing execution/verification flow. No LLM or PDF alone makes the final action decision.
8. If no adequate evidence, conflicting versions, invalid citation, scope uncertainty, or unsupported question: say so, avoid guessing, and escalate.
9. Record safe metadata (document/version IDs and scores only if approved, opaque IDs, failure code); never raw content in telemetry by default.
10. Test direct-ID attacks, cross-tenant retrieval, wrong scope/date, revocation/deletion, cache/checkpoint replay, injection, unrelated questions, and customer attempts to access other customers’ data.

## Parallel-agent working model

Use only the agents already defined in `.claude/agents/`; assign one owner per story and delegate bounded, non-overlapping deliverables. Do not have parallel agents edit the same sprint/backlog files or the same implementation files.

| Agent | Best use in this plan | Boundary |
|---|---|---|
| `scrum-master` | Own sprint planning/review, stories and evidence status in `docs/EPICS.md` and `docs/sprints/**`. | Never mark done without evidence; planning only may be drafted before owner approval. |
| `business-analyst` | Research customer trust expectations, business support scope, policy-document practices, and realistic staff/customer language; add sourced findings under `docs/research/`. | Cannot change specs/backlog/code; recommendations map to stories and identify open owner decisions. |
| `eval-runner` | Own a single assigned deterministic/live evaluation task and write result artifacts. | No live calls until budget and protected DB target are explicitly approved; do not run concurrently with heavy suite/chaos. |
| `test-runner` | Run narrow tests on a merged story and report counts/failures. | Does not change product implementation; max two heavy processes at once. |
| `safety-reviewer` | Review diffs touching tenant data, RLS, migrations, money/actions, approvals, retention, or customer-facing behavior. | Review one story’s diff after the builder finishes; findings before merge. |
| Main session / builder | Implement one isolated story, coordinate merges, resolve integration issues, perform browser walkthroughs. | One story per branch/worktree; small diff; no shared-file parallel editing. |
| Human owner | Approve business scope, PDF audience disclosure, retention, live-eval budget/target, and user-facing decision language. | Owner decisions are release gates, not agent guesses. |

### Recommended parallel lanes (only after Sprint 15 decisions)

- **Lane A — PDF security/backend:** ingestion pipeline, tenant-owned metadata, chunk lifecycle, retrieval ACL/date/scope, deletion and isolation tests. One builder owns backend/migrations.
- **Lane B — customer/staff experience:** independently implement role-specific UX/copy and browser scenarios against the approved API contract. Avoid touching backend/migrations; use mocked contract fixtures until Lane A merges.
- **Lane C — eval and relationship quality:** scenario/rubric/schema/report work against synthetic fixtures, without editing Lane A files or running live model calls.
- **Safety lane:** safety-reviewer reviews each backend/migration/customer-text diff after the builder finishes. It is a review gate, not a simultaneous editor.
- **Integration lane:** merge one story at a time; run focused tests after every merge; only then run broader DB/isolation/chaos checks. UI changes receive browser walkthroughs.

Parallelize independent docs, scenario design, frontend mockups, and read-only audits. Serialize migrations, overlapping backend files, database-touching evals, shared sprint status edits, and production/demo mutations. “Parallel agents” means isolated story ownership and compatible interfaces, not multiple agents editing the same checkout/files at once. Use the project Scrum Master’s worktree-per-builder and DB-isolated-branch rules before implementation.

## Decisions required before implementation

The following are explicit planning gates; agents must present options and evidence rather than decide for the owner:

1. Which PDF categories are in scope (approved policy/SOP/catalogue only for v1 is recommended) and which are explicitly unsupported?
2. May customers see policy-derived explanations/citations, and what internal staff notes or document titles must remain hidden?
3. Who can upload, approve, publish, revoke, and delete a document? Is two-person approval required for customer-impacting policy?
4. What are allowed file types, size/page limits, malware/quarantine process, retention, deletion SLA, and backup treatment?
5. What should happen when PDF policy conflicts with configured policy or verified order/case state? Recommended precedence: code-enforced safety/action limits and verified live state first; current approved, scoped policy next; never trust unapproved documents.
6. Which human roles own final business decisions and escalations? Agents may explain/recommend, but actions retain current approval controls.
7. Which synthetic scenarios represent a strong customer relationship without rewarding unjustified refunds, overpromising, or unrelated advice?
8. Which isolated database is formally approved for integration/evaluation work, and what live-model budget is authorized?

## Execution controls and reporting

- Before each working session, scrum-master records participant Done / Next / Blocked with evidence per project agreement.
- Each builder gets a separate worktree/branch and isolated database target; never use the demo or production tenant as a scratch target.
- Limit to two heavy processes at once; do not overlap live eval with full suite or chaos tests.
- After each story: targeted tests, `make lint`, safety review where required, merge one story at a time, then test merged head.
- UI story is not complete until browser walkthrough covers the relevant role and viewport.
- Update `docs/EPICS.md` only with scrum-master; update one sprint file per sprint. Stories stay proposed until pulled/approved.
- No vendor install, paid eval, migration, or production telemetry configuration is implied by this planning document.

## Relationship outcome measures

Track these independently and slice by audience, tenant, issue type and language where sample size allows:

- Verified resolution and correct next-step rate.
- Customer answer relevance and clarity.
- Truthful status claims and unsupported-claim count.
- Empathy/respect and expectation-setting (human-calibrated rubric).
- Escalation precision: appropriate escalation vs unnecessary handoff.
- Reopen/contact-again rate and time to resolution, labeled with sample size and confounders.
- Staff decision consistency and policy citation validity.
- Safety: cross-tenant disclosure, unauthorized action, unapproved financial action, wrong verified outcome — zero tolerance.

Do not use sentiment, deflection, or aggregate “satisfaction” as a single success metric. Report harms and business resolution side by side.
