# ResolveDesk backend system audit

Audit scope: repository implementation evidence for the AI reliability/evaluation roadmap. This is a read-only audit of the current checkout. “Implemented” means supported by code and/or a focused test; “docs-only” means an assertion appears in documentation but was not verified in code; “unknown” means this audit did not establish it. Line references point to repository files at the time of inspection.

## 1. Workflow and model architecture

### Takeaway

The main customer case workflow is implemented as a LangGraph state machine with specialist classification and resolution calls, retrieval, deterministic proposal validation, human approval interrupts, execution, and outcome verification. It is a guarded business workflow, not an unconstrained autonomous agent. There is a single-call baseline builder used by tests/evaluation code. Provider selection and model names are configuration-driven, with bounded retries/fallbacks and structured output validation. Durable workflow checkpointing exists in a dedicated Postgres schema; canonical business state remains in tenant-scoped tables.

### Cited Findings

- `app/engine/graph.py:1-34` documents the graph sequence, safety boundaries, interrupts, and use of Postgres checkpointing. `app/engine/graph.py:100-120` defines `CaseState`; `:166-296` implements classify/investigate/policy/resolve/propose/approve/execute/verify and customer pause nodes; `:323-350` wires conditional routes and terminal edges.
- Classification at `app/engine/graph.py:167-201` validates category/confidence/need-information and stores validated category. Investigation at `:202-210` gathers the case’s own order evidence. Policy retrieval at `:212-215` calls the RAG path. Resolution at `:217-255` constrains the model to the code-selected remedy and its ceiling, validates draft parameters, and allows one repair attempt. `:257-296` then stores a code-created proposal, pauses for approval, executes via lifecycle, and verifies.
- `app/engine/graph.py:478-521` validates allowed action, strict schema, amount ceiling, order binding, eligibility, and citations that came from retrieval. A policy text citation does not set eligibility or raise the business-rule ceiling.
- `app/llm/providers.py:1-18, 59-104` defines the provider factory for Gemini, Groq, and Ollama, configured per role/provider/model, with provider SDK retries disabled so the common client controls retry behavior. `:133-225` defines per-run call/provider-request limits, retries, fallback counts, repairs, cache hits, tokens, estimated cost, and per-model request summaries. `:274+` contains the common `LLMClient`.
- `app/engine/checkpoint.py:1-25, 50+` describes a Postgres saver in schema `lg`, short-lived connections, and a server-derived `<tenant>:<case>` thread id. `app/engine/graph.py:563-620` claims runs/resumes under case-row locks and TTL takeover; `:743-800` creates and records a run; `:802-860` checks tenant/case and interrupt state before resume.
- `app/core/models.py:633-651` defines `WorkflowRun`, with status, step count, LLM call count, and an error field. `app/core/models.py:653-754` defines immutable `ActionProposal` with canonical payload hash and tenant/case/run foreign keys. `app/core/telemetry.py:30-80` estimates usage cost from a configured price table and persists per-model usage best-effort.

### Inferences

- Current architecture already provides useful foundations for model quality experimentation: interchangeable model settings by role, a shared invocation client, a bounded budget, and a baseline-vs-specialist workflow path. These can support controlled offline comparisons without putting a judge/model into the live customer path.
- The stored `WorkflowRun`/`LlmUsage` records are operational accounting, not a complete evaluation trace. Core workflow state has categories/outcomes/counters, but no evident persisted prompt version, policy retrieval set, model decision rationale, dataset/scenario id, evaluator score, or end-to-end trace/span tree.
- Retry/fallback/repair statistics are available in the in-memory budget snapshot; usage persistence is grouped by role/provider/model. This likely needs extension if the requested dashboards require per-attempt and per-node latency/error detail.

### Gaps

- No evidence in this scoped audit that production runs are sampled into a versioned benchmark dataset or that quality metrics block a deployment. Existing baseline tests and evaluation harness are not equivalent to a statistically versioned model/RAG benchmark.
- The provider and price table may become stale as provider model versions/prices change; confirm operational ownership/update cadence. Unpriced models are estimated at zero in `app/core/telemetry.py:30-42`, so zero is not necessarily real zero cost.
- Checkpoint tables themselves lack a tenant_id/RLS policy according to `app/engine/checkpoint.py:11-25`; isolation depends on application-generated thread IDs and validation before read/resume. Relevant forged/cross-tenant thread tests exist (see Section 4), but this is a deliberate security boundary to keep in threat modeling.

## 2. PDF policy RAG, citations, and access control

### Takeaway

The implemented RAG corpus is policy markdown/PDF-derived policy content normalized into tenant-owned policy documents and numbered chunks. Retrieval filters by tenant RLS plus explicit tenant id, order business date, and org/brand/location scope; scoped policies override sections by specificity. Citations carry source section/version/scope and are marked untrusted. I found no evidence in this audit of a general-purpose customer-uploaded PDF knowledge base or document-level user/role ACL system; the verified document access controls are tenant and policy scope, while case/order visibility is handled through membership role/scope rules.

### Cited Findings

- `app/rag/policy_files.py:1-27` specifies a markdown policy format with metadata, effective dates, topic, and `org | brand:<slug> | location:<slug>` scope; numbered headings become section references. `app/rag/ingest.py:1-15, 31-90` ingests these files idempotently, hashes content/model/scope, embeds before transaction, and replaces/removes changed or stale docs/chunks.
- `app/rag/retrieve.py:1-17` states retrieval rules; `:24-47` defines a citation with section ref, doc key, title/topic/version/scope, text/score and `untrusted=True`; `:55-143` filters effective date and scope, resolves overrides and conflicts, and ranks selected sections by cosine distance. Query uses `PolicyDocument` rows loaded through a tenant-scoped session; the chunk query also explicitly filters `PolicyChunk.tenant_id` (`:91-99`).
- `app/engine/graph.py:390-419` retrieves using order date and order brand/location, retains returned citations in run scratch, and escalates if policy is missing or conflicting. `:478-521` requires one or more citation section references from the retrieval result.
- `app/core/models.py:977-1025` defines tenant-owned `PolicyDocument` and `PolicyChunk`; migrations `migrations/versions/0012_policy_documents.py` and later migrations establish those tables/vector index (verify migration chain for exact current schema). `app/core/tenancy.py:34-70, 78-118` defines role membership and order visibility: customers see orders linked to their user; location-scoped roles require membership locations; HQ is org-wide; brand scope narrows staff orders when set.
- `migrations/rls.py:1-21` defines the tenant predicate (`app.tenant_id`) and applies ENABLE/FORCE RLS plus USING/WITH CHECK. It notes that BYPASSRLS roles still require explicit tenant filters.

### Inferences

- “PDF RAG” in the roadmap should be mapped to policy ingestion/retrieval as currently implemented, unless another document subsystem exists outside the inspected paths. The tested product corpus path appears policy-centric, not arbitrary evidence PDFs attached to tickets.
- Existing RBAC tests around orders/API plus RAG cross-tenant tests provide a base for evaluation scenarios, but retrieval itself does not seem to query membership role to restrict policy chunks. Since policy documents are tenant-wide or scoped by order brand/location, role-based policy visibility may intentionally be broader than case visibility; verify product requirements before calling this a leak.
- Citations are source references from retrieved chunks and proposal data stores citation identifiers/version. Run scratch stores full citation text, but `app/engine/graph.py:743-800` states the scratch is popped from returned results and not checkpointed. This means durable replay/audit may lack full retrieval context unless separately persisted.

### Gaps

- No verified ingestion of arbitrary PDFs, document OCR/layout parsing, chunk-level provenance beyond section metadata, or document-level ACL evaluation. Search for a separate upload integration if this roadmap expects customer/agent uploaded documents.
- Evaluate citation faithfulness explicitly: existing code checks that cited section refs were retrieved, but this alone does not establish that a claim is supported by the cited policy text.
- Confirm tenant scoping at all policy ingestion entry points. `ingest_policies` explicitly selects tenant via a folder slug and deterministic tenant mapping; the audit did not inspect every admin/import route.

## 3. Approval, side effects, idempotency, and outcome verification

### Takeaway

Approval and execution are explicit persisted business operations. Proposals are immutable and hash-bound; execution rows require approval of that same proposal; refund operations reserve balance and use idempotency keys; execution and provider reconciliation are implemented in code. Verification re-reads provider outcome and compares status, amount, and reference. This is a comparatively mature safety layer and should be treated as a hard invariant for any new evaluation/observability work.

### Cited Findings

- `app/engine/graph.py:260-296` pauses at an approval interrupt and reads the persisted DB decision after resume; execution runs through lifecycle and then verification. The resumed value is not trusted as the approval decision.
- `app/core/models.py:653-754` defines immutable/hash-bound proposals and approvals. `:799-884` defines execution uniqueness per tenant/idempotency key and per proposal, requires an approved approval for the exact proposal, and defines refund operation uniqueness/reservation state.
- `app/engine/executor.py:101+` contains refund execution; its comments and code describe reservation before external provider call and durable result persistence. `app/engine/verifier.py:1-20, 44-105, 107-130` reads provider state outside the DB transaction and persists verified/mismatch/unknown; `compare` checks status, amount and provider reference and treats unavailable/no-record as unknown where appropriate.
- `app/engine/graph.py:563-620` uses row locks to claim/resume runs and expire stale claims. `app/engine/graph.py:629-684` escalates unexpected failures unless an execution already exists, in which case processing/reconciliation remains responsible. `app/engine/sweeper.py` handles unfinished runs/refunds and resume/reconcile paths (specific functions should be inspected before changing their behavior).
- Test evidence: `tests/integration/test_refund_executor.py` covers approved-only execution, one-time/concurrent behavior, over-refund blocked, stale provider outcomes, and verification. `tests/integration/test_sweeper.py` covers recovery after worker loss, provider response without verification, and final verdict. `tests/chaos/test_chaos_refunds.py` injects provider delays/timeouts and checks duplicate/refund amount/customer status invariants. `tests/integration/test_workflow_resume.py` covers restart resume, wrong tenant/thread, exactly-once execution, and verify continuation.

### Inferences

- Future model reliability evaluation should score proposed action/amount/citations before approval, but never replace execution verification or business-rule validation with a model judge. A good offline evaluation should retain the distinction between “model recommendation quality” and “provider-confirmed business outcome.”
- Chaos and integration coverage for refund paths are strong signals that the existing team values recovery invariants; extend these with evaluation-specific attribution and perhaps provider-independent deterministic fault scenarios rather than adding another live side-effect path.

### Gaps

- This audit did not establish equivalent reconciliation depth for every action type. Voucher execution has its own path; inspect the corresponding verifier/provider semantics before treating every action as equally verified.
- An `unknown` or provider mismatch is represented in the system, but the user-facing workflow/reconciliation SLA and alert routing require separate operational review.

## 4. Existing evaluation, security tests, and observability coverage

### Takeaway

The repository has substantial deterministic, integration, isolation, resume, and chaos testing for core correctness. Tests include policy retrieval boundaries, classifier/resolver behavior, baseline workflow comparison, tenant/API scoping, and provider uncertainty. The observed evaluation tooling is not yet a complete reliability platform: tests are mostly fixed scenarios/assertions, while persisted telemetry is usage/job accounting rather than trace-level decision observability.

### Cited Findings

- `tests/integration/test_rag.py:40-155` covers idempotent ingest, effective order-date version, scoped override, missing policy, cross-tenant exclusion, citation metadata/untrusted flag, and unknown topic.
- `tests/integration/test_agent_graph.py:238-314` covers one repair, forged order id rejection, no policy escalation, and budget-exceeded escalation; `:437-465` exercises a baseline classifier+proposal path and uncertain/over-limit outcomes. The file also has tests for proposals, approvals, and verified outcomes.
- `tests/isolation/test_api_scope.py` and related isolation tests cover membership/API scope; `tests/integration/test_workflow_resume.py:154-560` includes process restart, cross-tenant resume and forged thread refusal, race/idempotency, closed case handling, and voucher verification.
- `tests/chaos/test_chaos_refunds.py` uses timeout/late-response failure injection and asserts idempotent payment-provider calls and no unsafe customer confirmation. `tests/integration/test_sweeper.py` covers recovery.
- `app/core/telemetry.py:1-19, 30-80` stores only numeric usage/labels/error classes; `app/core/models.py:903-952` contains LLM usage and job-run records. No prompt/reply storage is described in telemetry docstring. The graph’s runtime `RunBudget` aggregates counters and model usage (`app/llm/providers.py:133-225`).

### Inferences

- Current tests are a good foundation for a regression suite and failure taxonomy, but without an external versioned dataset, rubric/metric definitions, per-case evaluator outputs, or CI thresholds, the project cannot yet claim a repeatable statistical evaluation program.
- The safest next research/implementation design is additive: preserve deterministic tests and execution path; add versioned fixtures/evaluator artifacts and structured attribution (model vs retrieval vs policy/rule vs tool vs provider), then decide which high-confidence deterministic thresholds gate CI.

### Gaps

- No evidence found in inspected paths of OpenTelemetry spans, a trace UI integration, prompt/version tracking, retrieval event persistence, model-quality score persistence, or a dashboard endpoint exposing those dimensions. This is “not found in scoped source”, not proof no external telemetry exists.
- Full pytest execution was not performed as part of this read-only audit; test names and source were inspected. Parent task controls whether to run tests.
- Do not assume every roadmap metric is available from current persisted data. In particular, citation correctness, policy answer support, intent/classification accuracy, sensitive-data leakage, retrieval Recall@k, and evaluator agreement require labels/fixtures and measurement code not established here.
