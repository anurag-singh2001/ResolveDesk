# Sprint 20 · Evaluation API and staff visibility

**Proposed · 27–28 December 2026 · E20 · 0/26 points verified · Proposed — business-analyst input pending for metric wording**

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

Open decision: where run manifests are stored for the API (database table needing a migration, or a read-only artifact directory). See owner decisions.

### S20.1b · Document and retrieval quality view · 5 SP

As a support lead I want document and retrieval quality shown per business so that I can spot weak guidance.

Owner — API and web builder with business analyst. Depends on S20.1a. Safety review required.

- Given a run, when the quality route is called, then return per-business and per-family counts for citation validity, scope refusal, unsafe-answer blocks and conflict handling, with sample size on every ratio.
- Given a ratio with fewer than the disclosed minimum samples, when displayed, then label it "Low sample" and show no percentage.
- Given a metric no run measured, when displayed, then show Unknown, not 0 percent.
- Given two businesses, when one is requested, then the response contains only that business's rows and no cross-business aggregate that reveals the other.

### S20.1c · Relationship outcomes and human ratings · 3 SP

As an owner I want relationship measures kept separate from safety gates so that synthetic results are not read as customer satisfaction.

Owner — web builder with business analyst. Proposed — business-analyst input pending (repeat-contact and reopening definitions, rubric version).

- Given synthetic results, when displayed, then label them "Synthetic, advisory" and never as customer satisfaction.
- Given no human ratings were recorded, when displayed, then show "No independent ratings" and Unknown scores.
- Given ratings from two reviewers, when displayed, then show both and any disagreement, without averaging it away.

### S20.1d · Cost and latency provenance · 5 SP

As platform staff I want every cost and time figure labelled by origin so that estimates are not mistaken for bills.

Owner — API and web builder. Depends on S9.2 `llm_usage`. Safety review required (money display).

- Given llm_usage rows, when shown, then label cost "Estimated from the price table" with the table version, and latency as measured with call count. Money is displayed from integer micro-paise, never floats.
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

## Capacity

26 SP planned, reserve about 14 of the nominal 40 for integration and retests. Lanes: A = S20.1a then S20.1b (10 SP), B = S20.1d then S20.1c (8 SP), coordinator = S20.1e. No story exceeds 8 SP.

## Owner decisions needed

1. Storage for evaluation run manifests (migration versus read-only files). A migration needs safety review and the owner owning the Neon owner role run.
2. Minimum sample size before a percentage is shown.
3. Whether platform staff see per-business rows or only aggregates for businesses they do not operate.

## Kickoff stand-up

To be held at sprint start (27 December 2026) per the working agreement.
