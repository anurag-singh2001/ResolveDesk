# Primary-source research: ResolveDesk AI reliability roadmap

Research checked 13 Dec 2026. Official documentation is rolling documentation; where a publication date is not shown, that is stated rather than inferred. These notes describe source claims and practical inferences only; they do not claim measured benefits in ResolveDesk.

## 1. OpenTelemetry traces and GenAI semantic conventions

### Takeaway

Use OpenTelemetry as a vendor-neutral trace vocabulary/export path, but treat the current GenAI convention set as development-stage and subject to change. Capture operational metadata by default; keep prompts, retrieved text, tool arguments/results, and memory content disabled unless an explicit, reviewed opt-in is appropriate.

### Cited Findings

- OpenTelemetry says its semantic conventions provide common attribute names and meanings for consistent collection and consumption across codebases and platforms. The former central GenAI pages state that GenAI conventions have moved to a dedicated repository and are no longer maintained there. ([OTel Semantic Conventions 1.45.0](https://opentelemetry.io/docs/specs/semconv/), [moved GenAI page](https://opentelemetry.io/docs/specs/semconv/gen-ai/)).
- The active [OpenTelemetry GenAI spans convention](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md) identifies itself as **Status: Development**. Its defined operation names include model operations and agent/tool/workflow-oriented operations such as `invoke_agent`, `invoke_runner`, and `execute_tool`. The document is a rolling GitHub main-branch source, with no publication date visible in the rendered page when checked (13 Dec 2026).
- GenAI content attributes include input/output messages, system instructions, tool definitions and calls, retrieval query text, prompt variables, and memory content. The conventions say instrumentations should gate content recording on explicit opt-in; the specified default `NO_CONTENT` records no content. Other supported modes are `SPAN_ONLY`, `EVENT_ONLY`, and `SPAN_AND_EVENT`. The convention specifically warns that memory and retrieval data may contain sensitive/user data. ([GenAI spans: content configuration](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md#content-capture-configuration)).
- The conventions cover both trace structure and standardized attributes; they do not themselves provide a storage backend, retention policy, UI, or application-specific quality evaluation. OTel’s general docs describe conventions as names/meanings for telemetry, not an observability product. ([OTel conventions](https://opentelemetry.io/docs/specs/semconv/)).
- The OTel site’s old GenAI registry currently labels moved attributes rather than presenting the active authoritative specification. The dedicated GenAI repository should therefore be treated as the maintained source. ([Old registry](https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/), [new repository](https://github.com/open-telemetry/semantic-conventions-genai)).

### Inferences

- **Practical fit:** For a service whose model, retrieval, and tool-call path needs to be debugged across deployments, create parent spans for request/agent execution and child spans for retrieval, model calls, and tool execution. Follow OTel operation names/attributes where the implementation supports them, and attach a stable request/thread correlation identifier. Send standard OTLP to a selected backend later without binding application instrumentation to that backend.
- Start with metadata useful for reliability (operation, duration, outcome/error class, provider/model, token counts when available, retrieval document IDs/scores, tool name, retry/timeout counts). Avoid raw tenant/user prompts, retrieved passages, and tool payloads by default. Even identifiers can reveal customer activity, so decide retention/access controls with the actual exporter/backend.
- Since GenAI conventions are development status, pin/document the convention snapshot or instrumentation version and expect schema updates. Do not make application logic depend on a draft telemetry attribute.

### Gaps

- The actual ResolveDesk model client and tracing/exporter versions were not verified in this research task. Confirm instrumentation coverage and naming against the repository before implementation.
- No source reviewed here guarantees that every model/provider/framework emits all GenAI fields consistently; OTel docs specify conventions, while instrumentation support varies.
- The source does not settle which trace backend or retention/residency configuration is appropriate for ResolveDesk.

## 2. LangGraph persistence and tracing; vendor-neutral OTel vs LangSmith

### Takeaway

LangGraph checkpointing is workflow state recovery and thread continuity, not a substitute for traces. LangSmith offers a managed observability/evaluation experience closely integrated with LangChain/LangGraph; OTel offers a portable instrumentation vocabulary/export model. They can be considered as distinct layers, subject to actual integration and deployment constraints.

### Cited Findings

- Current [LangGraph persistence docs](https://docs.langchain.com/oss/python/langgraph/persistence) distinguish checkpointers (graph-state snapshots scoped to one thread; conversation continuity, human-in-the-loop, time travel, fault tolerance) from stores (application-defined data across threads, for durable facts/preferences/shared knowledge). The example passes `thread_id` through graph config. These docs are rolling and show no publication date in the page as checked 13 Dec 2026.
- The LangGraph persistence table explicitly separates checkpointer snapshots and thread scope from store key-value data and cross-thread scope. The docs do not describe checkpoint persistence as a trace viewer or quality evaluator. ([Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)).
- [LangSmith Observability docs](https://docs.langchain.com/langsmith/observability) describe tracing runs/threads, debugging failures, quality monitoring, dashboards/alerts, user feedback, and building datasets from traces. They state LangSmith supports multiple frameworks/providers, and list cloud, hybrid, and self-hosted platform setup options.
- LangSmith’s current [evaluation types docs](https://docs.langchain.com/langsmith/evaluation-types) distinguish offline evaluation on curated data before release from near-real-time online evaluation on production outputs/traces. Evaluator approaches include LLM-as-judge, decision model, code, composite, pairwise, and dataset-level summary evaluators.
- LangSmith’s [data plane documentation](https://docs.langchain.com/langsmith/data-plane) describes the LangGraph Agent Server deployment options. In that specific deployment product, Cloud traces to LangSmith SaaS; Hybrid allows disabling tracing or tracing to SaaS; Self-Hosted allows disabling tracing or tracing to SaaS or self-hosted LangSmith. This page is product/deployment-specific; it is not a general claim that every LangGraph app must send traces to LangSmith.
- None of the sources above claim that LangGraph persistence automatically exports OpenTelemetry traces. OTel conventions and LangSmith observability are separate documented concepts.

### Inferences

- **Practical fit:** Keep the database-backed checkpoint/state store used by ResolveDesk for app behavior separate from telemetry. A checkpoint should support resuming/replaying a workflow; a trace should explain a particular execution’s timing, errors, model/tool calls, and retrieval path.
- A low-coupling approach is OTel instrumentation and OTLP export for basic request/model/retrieval/tool spans, then compare backends on cost, access controls, retention, and visualization. LangSmith may reduce setup effort for LangGraph-centric trace inspection and offline/online evaluation, but it introduces a service/account/configuration choice and its own handling/retention requirements.
- If LangSmith is selected, use its explicit framework/provider integration and verify what data the integration records and where it is sent in the chosen deployment mode. If a vendor-neutral setup is preferred, check the exact LangGraph/library instrumentation support first; custom spans may be required. Avoid assuming there is a zero-effort automatic bridge between LangSmith and OTel.
- Preserve thread/run identifiers across checkpoint and trace records for correlation, but do not put customer identifiers or content into high-cardinality telemetry attributes without a deliberate policy.

### Gaps

- This research did not inspect the ResolveDesk code, package versions, framework usage, or current database schema, so it cannot say whether LangGraph is currently in use or whether the existing store is already a checkpointer.
- The current LangGraph persistence page does not document an OTel exporter for graph checkpoint events. A separate source/repo-level integration check is required before implementation.
- LangSmith feature availability, pricing, data handling, retention, and self-hosting requirements are plan/version dependent; evaluate current product terms and settings before selecting it.

## 3. Reliable RAG and agent evaluation

### Takeaway

Build a small curated regression set from real product tasks, evaluate retrieval and answer/agent behavior as separate dimensions, and combine deterministic checks with calibrated model-judge metrics. A reference-free metric suite can speed iteration, but it is not a substitute for ResolveDesk-specific correctness criteria or human-reviewed examples.

### Cited Findings

- LangSmith’s official [evaluation types guide](https://docs.langchain.com/langsmith/evaluation-types) describes offline evaluation as running on curated examples, often with reference outputs, to compare versions, validate functionality, and test regressions. It gives a RAG Q&A example (judge against reference answers) and a ReAct example (heuristic check of expected tool calls). It describes online evaluation as near-real-time production assessment without reference outputs, useful for quality trends and discovering edge cases to add to future offline tests.
- The same guide distinguishes LLM-as-judge for subjective/semantic qualities from deterministic code evaluators for rules, formats, and business logic; it also describes composite scores and dataset-level summary statistics. ([Evaluator types](https://docs.langchain.com/langsmith/evaluation-types)).
- The Ragas documentation currently lists RAG metrics including Context Precision, Context Recall, Context Entities Recall, Noise Sensitivity, Response Relevancy, and Faithfulness; it also lists agent/tool metrics such as Tool Call Accuracy, Tool Call F1, and Agent Goal Accuracy. Ragas notes that LLM-based metrics may require one or more LLM calls and supports custom metrics. ([Available metrics](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/)). This is the framework’s metric catalog, not independent validation that each metric matches ResolveDesk’s business definition of correctness.
- The RAGAs paper (Es et al., EACL System Demonstrations, March 2024, pp. 150–158) introduces reference-free evaluation for RAG and frames evaluation across retrieval’s relevant/focused context, faithful use of context, and answer quality. ([ACL Anthology record and abstract](https://aclanthology.org/2024.eacl-demo.16/)).
- LangSmith’s docs recommend curated datasets with gold-standard reference outputs for benchmarking and describe judge-based semantic comparison and heuristic expected-tool-call checks. ([Evaluation types](https://docs.langchain.com/langsmith/evaluation-types)).

### Inferences

- **Practical fit:** For a customer-support/tenant-help RAG flow, organize cases by task and failure mode: answerable from knowledge, not present/should abstain, conflicting or stale passages, tenant-specific access boundaries, citation/support requirements, and tool/action workflows. Keep tenant isolation and authorization assertions deterministic wherever possible.
- Evaluate at least two independent layers:
  1. **Retrieval:** whether expected evidence is present and correctly ranked (e.g., Recall@k/precision-style measures over labeled relevant document IDs).
  2. **Response/agent:** correctness against a reference or explicit rubric, grounding in retrieved evidence, citation validity, abstention when evidence is absent, and appropriate tool selection/arguments/results.
- Use exact assertions for schemas, required citations/IDs, permissions, action side effects, and expected tool calls. Use a judge for semantic properties that are hard to express as code, but spot-check judge disagreements against human labels and keep a stable set of human-reviewed examples. Report per-category results and failures, not only a single weighted score, so aggregate scores cannot hide regressions in safety-critical cases.
- Run the fixed offline set before prompt/model/retrieval changes; sample production traces (with privacy controls) to discover new cases, then add reviewed examples to the offline set. Track latency, error rate, model usage/cost, and task-quality metrics separately.
- Begin with a modest representative set and explicit acceptance thresholds chosen by the product owner after a baseline run. Sources describe evaluation methods; they provide no measured ResolveDesk quality improvement or universal threshold.

### Gaps

- This research did not inspect ResolveDesk’s domain workflows or labeled support cases. The test set and acceptance criteria must be grounded in actual product behavior and reviewed by the team.
- LLM judges can be inconsistent or misaligned with human/product standards; the cited framework docs describe evaluator types but do not establish judge reliability for ResolveDesk. Validate against human-reviewed examples before using judge scores as release gates.
- Reference-free metrics reduce annotation requirements but can conceal systematic domain-specific errors. Use references or deterministic policy checks for authorization, tenant isolation, factual requirements, and actions with side effects.
