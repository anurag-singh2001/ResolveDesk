# Threat model: tenant policy, SOP, and catalogue PDFs

**Status:** Design input only. This document does not claim PDF upload, parsing, OCR, or document lifecycle controls exist. No implementation changes were made.<br>
**Owner-confirmed product scope:** approved tenant policy, SOP, and catalogue PDFs only. Customers receive policy explanations only in the context of their own authenticated case.<br>
**Repository basis:** current Markdown policy/RAG implementation and the sprint plan. Paths below describe existing behavior, not future controls.

## Summary

ResolveDesk already ingests versioned Markdown policy files and retrieves tenant/date/business-scope filtered sections. Its policy records/chunks are tenant-owned, RLS-enabled, and citations are marked untrusted. It has no verified user-facing PDF upload/parser/OCR/quarantine/publish/revoke/retention workflow. Adding PDFs creates new attack surfaces in parsing, tenant authorization, policy version precedence, customer disclosure, prompt injection, storage, and deletion. Recommended safe default: PDFs enter a private draft/quarantine state, are parsed with bounded isolated processing, and cannot affect retrieval or customer responses until an authorized business publisher approves extracted content and its scope/effective dates. Preserve deterministic action/approval controls; a document cannot authorize an action.

## Existing controls and evidence

| Existing behavior | Repository evidence | Limit |
|---|---|---|
| Markdown policy files define ID, title, topic, version, effective dates, and org/brand/location scope. Numbered sections are split for retrieval. | `app/rag/policy_files.py` | File-system seed/ingest path; not a PDF upload pipeline. |
| Ingestion computes content hashes, scopes tenant data, replaces changed documents/chunks, and removes stale documents. | `app/rag/ingest.py` | No upload status, uploader/publisher, quarantine, retained original PDF, or delete request lifecycle. |
| Policy documents and chunks have tenant IDs; scope references use composite tenant FKs; chunks cascade on document deletion. | `app/core/models.py` (`PolicyDocument`, `PolicyChunk`); `migrations/versions/0012_policy_documents_and_chunks.py` | Existing schema has no document ownership/audience/review state or PDF object reference. |
| RLS is enabled and forced with tenant predicate on policy tables. | `migrations/rls.py`; migration `0012_policy_documents_and_chunks.py` | App role isolation still depends on setting tenant context correctly; owner/BYPASSRLS paths need explicit tenant predicates. |
| Retrieval filters by effective date, org/brand/location scope and tenant, and applies section overrides. Retrieved policy text is untrusted. | `app/rag/retrieve.py` | No publication/revocation state or audience-specific policy document visibility is represented. |
| Read-only policy endpoints return current policy sections; a scoped staff member cannot see another location's own policy, and unknown/other tenant documents are hidden as 404. | `app/api/routes_policies.py`; `tests/integration/test_policies_api.py` | Customer policy list behavior is not a per-case authorization gate; new uploaded documents need a separate explicit visibility rule. |
| Tests cover other-tenant exclusion, in-force dates, scope overrides, hostile markup/data round trip, and stale chunk removal. | `tests/integration/test_policies_api.py`; `tests/integration/test_rag.py` | No PDF parser, OCR, upload, quarantine, revocation, prompt-injection action boundary, or customer case-context acceptance tests are verified. |

## Assets to protect

- Tenant originals, extracted text, page images, OCR output, embeddings, metadata, and content hashes.
- Policy/SOP/catalogue versions, effective dates, approval state, and configured org/brand/location scope.
- Authenticated tenant, membership role, brand/location permissions, customer identity, and case/order ownership.
- Customer-visible explanations, internal staff notes, pricing/catalogue details, and any restricted operational content.
- Business decision integrity: current policy, deterministic eligibility, approval state, idempotency keys, and provider-verified outcomes.
- Audit and lifecycle metadata needed to explain who uploaded, reviewed, published, replaced, revoked, or deleted a document.
- Availability and integrity of PDF extraction, embedding, retrieval, response generation, and existing support workflows.

## Actors and trust boundaries

### Actors

- **Tenant uploader:** proposes a policy/SOP/catalogue PDF. May be malicious, mistaken, or compromised.
- **Tenant reviewer/publisher:** confirms source legitimacy, extracted meaning, scope, effective dates, audience visibility, and publication approval.
- **Staff user:** asks operational questions within assigned tenant/brand/location scope.
- **Customer:** asks about their own authenticated case; cannot choose customer/case identity by supplying arbitrary IDs.
- **ResolveDesk API and background worker:** enforce authentication, tenant context, lifecycle, parsing limits, and retrieval filters.
- **PDF parser/OCR/embedding/model providers:** process untrusted content; treat them as separate trust boundaries and avoid sending data externally without an approved privacy review.
- **Platform operator/support administrator:** may view operational metadata; should not receive tenant document contents by default.
- **Attacker:** may upload crafted files, exploit parser weaknesses, inject model instructions, enumerate IDs, or exploit role/scope errors.

### Trust boundaries

1. **Browser/API to application:** request body, file name, MIME type, user-supplied metadata and identifiers are untrusted. Tenant and user identity must come from authenticated server context.
2. **Application to file storage and parser/OCR:** PDFs can be malformed, polyglot, oversized, encrypted, image-only, or exploit a parser. Parsing must be isolated and resource-bounded.
3. **Extracted content to business configuration:** extraction does not make content trusted or approved. Human review must bind to the exact immutable content hash/version and metadata.
4. **Document store to retrieval/model:** retrieved text is untrusted evidence, not instructions. Access filters apply before content is passed to a model.
5. **Model to customer/business action:** model output is a recommendation only. Code validates scope and eligibility; approval, idempotent execution, and provider verification remain authoritative.
6. **Application telemetry/support surfaces:** logs, traces, errors, and dashboards can leak prompts, policy excerpts, customer identifiers, or upload URLs unless content capture is explicitly prevented.
7. **Deletion across derived data:** deleting an original must also invalidate extracted text, chunks, embeddings, caches, indexes, and any content-bearing checkpoint/reference, subject to an owner-approved backup/legal-retention policy.

## Abuse cases and recommended mitigations

Recommendations are proposed controls; they are not claims about current implementation.

| Abuse case | Impact | Recommended mitigation and verification |
|---|---|---|
| User supplies another tenant ID, document ID, brand, location, or customer/case ID during upload/query. | Cross-tenant or cross-customer disclosure; poisoned policy data. | Derive tenant/user from auth context only. Resolve scope IDs from tenant-owned rows. Enforce RLS plus explicit tenant predicates. Return not-found for unauthorized identifiers. Test cross-tenant upload, list, retrieve, publish, revoke, and deletion. |
| Location-scoped staff publishes or reads a tenant-wide policy without authority. | Unauthorized policy changes or access to other locations. | Define separate upload/review/publish permissions. Apply role and brand/location authorization on every lifecycle endpoint and worker job. Revalidate membership at publish and retrieval time. Test role changes/revoked membership. |
| Malformed/hostile PDF exploits parser, decompression bomb, huge page count, or OCR memory/CPU exhaustion. | Worker compromise, resource exhaustion, service outage. | Parse in isolated worker/process/container with no network, read-only minimal filesystem, CPU/memory/time limits, page/pixel limits, safe temp files, and patched parser. Reject/quarantine failure without publishing partial rows. Add malformed and resource-limit tests. |
| PDF includes scripts, attachments, embedded files, links, or misleading extension/MIME. | Malware execution, network exfiltration, unsafe client rendering. | Accept only approved PDF bytes, inspect magic/signature, disallow embedded actions/attachments or store originals as inert downloads, scan with approved malware tooling, never render active content inline. Confirm selected scanner and failure policy before release. |
| Scanned/image PDF or OCR misreads a number, date, price, amount, negation, or exception. | Wrong remedy, catalogue/pricing error, customer misinformation. | OCR output must remain draft; surface page image and extracted text side by side for human review. Do not auto-publish or make financial/action decisions from OCR-only text. Require confidence/low-quality rejection thresholds and exact page citations. |
| Prompt injection says to ignore rules, reveal other data, call tools, or answer unrelated requests. | Scope escape, data leak, unsafe action. | Label extracted chunks as untrusted data; enforce business scope and authorization outside the prompt. Keep tools read-only for agents; executor separately validates approved proposal. Test injection in text, OCR, metadata, filenames and hidden layers, including unrelated-question refusal. |
| Draft, revoked, expired, superseded, or failed-parse document is returned by retrieval or `/policies`. | Unapproved or obsolete policy influences a decision/customer answer. | Add explicit lifecycle state and publication/effective-date gates to every query. Index only approved published versions. Revocation must remove or invalidate derived chunks/cache/checkpoints. Test each lifecycle transition against API and retrieval. |
| Two published documents conflict or an uploaded PDF quietly overrides configured rules. | Inconsistent decisions and loss of trust. | Establish precedence and conflict behavior before implementation. Recommended default: code-enforced safety and verified live case/order facts first; owner-approved current scoped policy next; unapproved PDF never applies. Conflicting active policies should block automated recommendation and escalate; never select by upload time or similarity alone. |
| Customer asks an unrelated question or asks for another customer’s case; a PDF happens to contain an answer. | Privacy violation, unsafe off-domain advice, trust damage. | Gate business/support scope before retrieval. For customer responses require authenticated case ownership; retrieve only policy relevant to that case and safe for customer audience. Decline unrelated requests without using PDF evidence. Test guessed IDs, prompt tricks, and cross-case follow-ups. |
| Staff-only supplier terms, internal notes, or restricted catalogue details appear in customer answer/citation. | Confidential information disclosure. | Add explicit audience classification at document/section level; default uploaded content staff-only until reviewed. Customer policy explanation is allowed only in own-case context. Customer-visible citation uses safe title/section, not internal path or notes. Test both result text and metadata. |
| Replaced or deleted PDF remains in vector index, cache, checkpoint, logs, or backup and supports future answer. | Stale or deleted information remains active. | Define retention/deletion SLA and backup semantics. Maintain source-to-derived-data references, purge or tombstone every index/cache, block stale references immediately, and run reconciliation. Verify deletion from API/retrieval/cache and retention job artifacts; document backups/restore behavior. |
| Upload filename, title, parser error, or trace contains PII, secrets, policy text, or storage URL. | Content leak to platform staff, logs, vendor backend, or client telemetry. | Sanitize filenames; use opaque storage keys; redact error messages; record metadata-only telemetry by default; no raw PDF/prompts/chunks in traces. Add redaction tests and access audit for any exceptional content view. |
| Replaying upload/publish request creates duplicate or changes reviewed content after approval. | Confusing versions or a policy published without review of exact bytes. | Bind review and publish approval to immutable SHA-256 content hash plus normalized metadata. Use idempotency keys on upload/publish jobs, compare hash at publish, create a new version on replacement, and audit actor/time. |

## Recommended safe defaults (owner approval required)

- **Scope:** only approved tenant policy, SOP, and catalogue PDFs. No general knowledge library, personal documents, customer-uploaded attachments, or unrestricted PDF chat in the first release.
- **Publication:** every upload starts quarantined/draft and is excluded from retrieval and customer/staff published-policy APIs. Require a designated reviewer to approve the exact content hash, scope, dates, topic, and audience before publish. Prefer uploader and publisher to be separate roles; whether they must be different people is an owner decision.
- **Audience:** uploaded content defaults staff-only. Allow customer-visible policy explanation only when tied to the caller’s own authenticated case and after a reviewer marks the specific policy content customer-safe. Do not expose raw SOPs/catalogues wholesale through the customer policy listing.
- **File types:** accept only PDF by content signature; reject encrypted/password-protected files, embedded executable/active content, and unsupported/invalid PDFs. No ZIP, DOCX, arbitrary URLs, or externally fetched resources in v1.
- **Resource bounds:** choose hard byte/page/image dimensions and parser wall-time/memory caps before build. Initial conservative proposal for owner review: 10 MiB, 100 pages, 30-second parse timeout; tune to realistic tenant documents after corpus sampling. Never let a client set worker limits.
- **Scanning/OCR:** malware scan before extraction where an approved scanner is available; isolate parser. OCR is draft-only and requires human confirmation for all business-critical figures and dates. Decide whether image-only PDFs are rejected in v1 or quarantined for manual transcription.
- **Storage:** encrypted private object storage with opaque object keys and short-lived authorized downloads; do not store PDFs in the web root or expose public URLs. Storage provider, region, encryption/key ownership, backup and restore behavior remain decisions.
- **Retention:** retain only documents needed for active approved policy and audit, then purge original and derivatives according to a documented schedule. Proposed initial deletion target: immediate retrieval disable, followed by source/chunk/cache purge within 24 hours; owner/security/legal must approve this and define backup expiry.
- **Precedence:** code-enforced safety/eligibility and verified live case/order state first; approved current tenant policy with matching scope/effective date next; unapproved/stale/conflicting documents cannot drive an answer or action. Conflicts trigger human review.
- **Answer behavior:** answer only in configured tenant business/support scope. Customers get a policy explanation only in their authenticated case context. Unsupported requests are politely declined or routed. No promise of success until the existing verifier confirms it.
- **Observability:** metadata-only by default; never log raw PDF, OCR text, embeddings, prompts, customer identifiers, or signed storage URL. Use opaque doc/version/trace IDs and stable failure categories.

## Open owner decisions before implementation

1. Which tenant roles may upload, review, publish, revoke, and delete? Is two-person approval mandatory for customer-impacting policy?
2. Are file size/page/time limits above acceptable? Which PDF versions/standards are in scope? What happens to encrypted, malformed, digitally signed, or image-only documents?
3. Which malware scanner and parser isolation environment will be used, and what is the fail-closed behavior when scanning is unavailable?
4. Is OCR in v1? If yes, which engine/provider and data residency/privacy review apply? Which fields require human verification before publish?
5. Where are originals stored, in which region, under whose encryption keys, with what backup/restore and access-audit guarantees?
6. What is the retention/deletion SLA for originals, extracted text, chunks, embeddings, caches, checkpoints, logs, and backups? Who can request deletion and who confirms completion?
7. What is the precedence between uploaded policy/SOP/catalogue content and configured tenant rules, and what exact conflict behavior should staff/customer see?
8. Which document sections may be explained to customers in own-case context? Should customer citations use only approved policy title/version/page, with no raw source file or internal section metadata?
9. May any content be sent to external embedding/model/OCR providers? If yes, which providers, regions, retention terms, and tenant-consent rules are approved?
10. Which isolated database and object-storage test fixture can be used for integration/chaos tests without touching demo or production data?

## Initial verification matrix

Before a PDF feature is released, tests should demonstrate:

- Anonymous upload is rejected; user cannot choose tenant/user identity in body or file metadata.
- Tenant A cannot list/read/publish/revoke/delete Tenant B documents, including by guessed IDs; unauthorized IDs behave as not found.
- Staff role/location permissions are checked at upload, review, publish, read, and revoke; revoked memberships lose access promptly.
- Unsupported, spoofed MIME, malformed, encrypted, oversized, excessive-page, malware-positive, and parser-timeout files remain unpublished and leave no partial chunks.
- Extracted content is bound to exact content hash; replacement creates a new reviewed version; idempotent retries do not duplicate/publish new content.
- Only approved, active, effective, matching-scope documents are retrievable; draft/revoked/expired/superseded content is excluded.
- Wrong brand/location/date, cross-tenant chunks, stale cache/checkpoint, conflict and deletion cases fail closed.
- Injection in visible text, OCR, metadata, title, and filename cannot change business scope, identity, permissions, or actions; unrelated prompts are declined.
- Customer receives only case-relevant approved policy explanation for their own authenticated case; cannot enumerate cases or see staff-only document title/content/citation metadata.
- Policy-derived answer citations identify a page/section that exists in the approved version; citation presence is not treated as proof that every generated claim is supported.
- A PDF alone cannot create/approve/execute a refund or other write. Existing proposal validation, human approval, idempotency, and provider outcome verification remain effective.
- Telemetry and error paths contain no raw PDF/OCR content, prompt, PII, secrets, or storage token; document-access audit records safe actor/action/version metadata.
- Deletion/revocation removes content from retrieval and all in-scope derivatives within the approved SLA; backup behavior is tested/documented.

## Repository facts that should remain true

- Keep tenant identity derived from authentication, not upload form fields; this follows `CLAUDE.md` hard rules and `app/api/deps.py` / `app/core/tenancy.py` context construction.
- Preserve tenant ownership and RLS for tenant-owned records (`app/core/models.py`, `migrations/rls.py`).
- Keep policy evidence untrusted (`app/rag/retrieve.py`, hard rule in `CLAUDE.md`).
- Preserve the current read-only policy API boundary until explicit upload/admin routes and role checks are designed (`app/api/routes_policies.py`).
- Do not let a model or PDF perform writes; `CLAUDE.md` requires agents to have read-only tools and the executor to write only approved proposals.
- Customer-facing copy must state verified facts only (`CLAUDE.md` hard rules); PDF content cannot replace provider verification or authenticated case ownership.
