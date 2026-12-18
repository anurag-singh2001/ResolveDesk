# Sprint 16 · Secure PDF ingestion and scoped retrieval

Planning opened after Sprint 15 owner acceptance · 18 December 2026 · E20 · 31 points across six stories. Schedule at kickoff. [Sprint 15 decisions](sprint-15-owner-questions.md) and the [safety review](../research/pdf-policy-threat-model.md#sprint-15-safety-review-on-18-december-2026) define the scope. Commit `5d48e3b` already delivered draft upload, indexing and basic publication. Estimates cover the remaining work.

**Goal** — Staff can trust the applicable rule and customers receive only approved evidence from their own case. A withdrawn PDF cannot support a new decision.

## Implementation order

Start with S16.2a. Existing customer citations can include internal identifiers and revoked sources. Until explicit public approval exists, suppress PDF citations and keep restricted content out of customer answer generation. Preserve verified status and existing authorized Markdown behavior.

| Story and owner | User outcome and acceptance check | Dependency and evidence |
|---|---|---|
| S16.2a · 5 SP · API and safety | As a customer I can check my own case without seeing private material. Given a missing, foreign or unrelated target, when requested, return the appropriate sign-in or indistinguishable not-found response before evidence lookup or referral. For authorized cases suppress unapproved PDF content, references and metadata across case and approval surfaces. | First. Add both-shape regressions for DQA-04/05/11 and existing Markdown cases. Inspect actual serialized fields. |
| S16.1a · 5 SP · ingestion | As an HQ owner I can see whether every page was indexed. Given mixed text and image-only pages or failed extraction/embedding, when uploading, reject the whole file with safe feedback. For valid text PDFs preserve every page, enforce chunk and embedding limits, and prove bounded overlap without gaps or truncation. | Can run alongside S16.2a on separate files. Parser tests plus API rollback, malformed files, end-of-document retrieval and DQA-09. |
| S16.1b · 5 SP · backend and HQ UI | As an HQ owner I can review the exact version before publication. Given a complete draft, when publishing, bind reviewer, category, scope, dates, hash, public excerpt and public title/locator to the version. Default existing PDFs to staff only. Only HQ can manage. Concurrent revoke wins. | After 1a and 2a. One migration owner. Check tenant RLS, simultaneous requests, revoked membership, staff denial and browser review on both tenant shapes. |
| S16.2b · 8 SP · retrieval and workflow | As staff I can rely on current evidence after a pause. Given a stale source, wrong date, changed membership or conflicting rule, when retrieving, citing, resuming or dispatching, recheck authority and block unsafe work. Use explicit rule IDs for precedence. Allow only reviewed public passages for customers. Preserve verified outcomes without replay. | After 1b. DQA-01/02/03/06/07/08/10/11/12, including injected text, cached answers, stale approval, concurrent withdrawal and idempotent reconciliation. Check API, model inputs and UI. |
| S16.3 · 5 SP · lifecycle | As an HQ owner I can control when retired data is purged. Given two tenants with different settings, when cleanup runs, apply the [approved lifecycle](sprint-15-retention.md) only to eligible PDF derivatives for the correct tenant. Show deadlines, preview counts, respect holds and report overdue failures. | After 1b. Keep destructive cleanup disabled until S16.4 passes and activation is authorized. Test boundary instants, retries, untrusted demo clock, audit redaction, stale references, draft expiry and active-policy preservation. |
| S16.4 · 3 SP · operations and safety | As an operator I can recover safely. Given an isolated synthetic restore older than a revocation, when recovery is rehearsed, verify no withdrawn material or completed payment returns to active use. Without independent evidence keep restored PDFs disabled. | After 2b and 3. Record restore point, isolation, reconciliation checks, copy expiry and cleanup evidence. Use a disposable target. |

## Parallel work and integration

1. Start S16.2a in the case and approval APIs and S16.1a in the parser and ingestion tests. Give each builder a separate checkout and isolated test target. Agree on the representation of missing or unapproved evidence first. Merge the customer protection first.
2. Assign one builder the S16.1b migration and publication API. The UI builder can work from agreed fixtures. Verify that existing PDF versions remain private without explicit approval.
3. After publication is stable, split S16.2b workflow checks from S16.3 cleanup. Serialize any changes to shared tables or retrieval code. Run S16.4 against a disposable synthetic restore before enabling cleanup. An old backup must never reactivate withdrawn evidence.

## Delivery checks

- Run separate builders only on independent files. Serialize shared migrations, API changes and merges. Cap heavy jobs at two. Use synthetic fixtures for both tenant shapes with no tenant-specific application logic.
- The test runner checks each merged story. Safety reviews tenant access, customer disclosures, lifecycle, approvals, migration and recovery before promotion. Exercise HQ, restricted staff and customer flows in the browser, including mobile.
- Promote through `test` to `main` after the required checks, green CI, documentation and walkthrough evidence. Track live model evaluation separately. The existing shared Neon branch is unsuitable for a restore rehearsal.
- New conversational answer flows belong to Sprint 17. This sprint secures the evidence and existing case surfaces. OCR, malware scanning, parser isolation and storing originals require separate scope before real tenant rollout.
