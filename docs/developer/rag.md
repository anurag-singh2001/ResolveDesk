# Policy retrieval and PDF indexing

ResolveDesk uses retrieval-augmented generation (RAG) to give the case agent a small set of relevant policy sections. The default deterministic engine runs without vector search. In agent mode, application code still checks eligibility, amounts, actions and citations.

**Publishing a PDF makes its extracted text available to authorized staff. Only published Markdown reaches the model. An HQ-reviewed PDF can supply separate, case-specific guidance.** An internal search option enables PDF indexing checks. There is no general PDF chat endpoint.

## Where evidence comes from

| Source | Entry point | Unit of evidence | Current use |
| --- | --- | --- | --- |
| Tenant Markdown | `scripts/seed.py` and `scripts/refresh.py` | Numbered section | Policy browsing and agent recommendations |
| Uploaded PDF | `web/src/pages/PolicyPdfManager.tsx` and `app/api/routes_policies.py` | Overlapping window within one page | Staff browsing, index checks and explicitly selected case guidance |

For Markdown, `app/rag/policy_files.py` reads `tenants/<slug>/policies/**/*.md`. YAML front matter supplies the document ID, title, topic, version, effective dates and scope. Use `org`, `brand:<slug>` or `location:<slug>`. Numbered headings at levels two through four give nonempty sections stable references such as `returns#2.1`. Duplicate document IDs or section numbers fail validation. Keep clauses focused because the PDF windowing logic applies only to uploads.

`app/rag/ingest.py` checks the file digest, embedding model and resolved scope IDs to skip unchanged documents. It embeds changed sections before opening the write transaction. A tenant advisory lock protects the recheck and replacement. Refresh removes obsolete Markdown and its dependent chunks while preserving uploaded PDFs.

## Upload and publication

Use approved business policies, standard operating procedures and catalogues. A person must verify the content and relevance. The parser checks technical readability.

Only `hq_owner` can manage uploads. The API derives the tenant from the authenticated session and resolves brand and location slugs inside that tenant's database transaction.

| Request | Behavior |
| --- | --- |
| `GET /policies/scopes` | Load permitted brand and location slugs for the form. |
| `POST /policies/uploads` | Send multipart `file`, `title`, `topic`, positive `version`, `effective_from`, optional `effective_to` and `scope`. Include `scope_slug` only for brand or location. Success returns 201 with a draft and indexing counts. |
| `GET /policies/manage` | Inspect draft, published and revoked document metadata. |
| `GET /policies/{doc_key}/review` | HQ-only, non-cacheable preview of cleaned pages, scope, dates, version, file hash and a personal review token. |
| `POST /policies/{doc_key}/publish` | Confirm the exact reviewed draft. Effective dates determine when it appears in the current policy list. |
| `GET /policies/retention` | Preview this business's PDF deadlines and counts, including overdue and held items. |
| `PUT /policies/retention` | HQ sets `days` to a whole number from 1 through 30. Already retired rows retain their deadlines. |
| `PUT /policies/{doc_key}/hold` | HQ sends the original `expected_updated_at` and `hold` of `legal`, `investigation` or null. A 409 requires a fresh review. |
| `POST /policies/{doc_key}/revoke` | Withdraw an uploaded PDF. Stored text and vectors remain until cleanup. |

PDF access uses real tenant business time, including direct section links. Hidden, expired and missing PDFs return 404 on direct access. Historical Markdown references remain available. Customers cannot browse uploaded PDFs. Diagnostic vector search completes query embedding before locking and selecting current PDFs, so withdrawals during embedding cannot leave stale references.

To retire an older publication atomically, pass its opaque key as `?replaces=` when publishing. HQ must choose the replacement explicitly. Both versions must be current and match in topic, category and scope, and the new version must be higher. A rejected replacement leaves the original publication and the draft unchanged.

## How HQ approval binds to a version

1. At upload, `app/rag/pdf_review.py` fingerprints the tenant, document identity, original SHA-256, uploader, version, title, topic, scope, dates, page count and ordered index, including content, offsets, headings and float32 vectors. Legacy drafts lack this proof and require re-upload.
2. The review route checks the manifest and reconstructs each page from its overlapping windows. HQ compares these pages against the original, including any diagrams or tables. The server signs a review token bound to the manifest, reviewer and current membership revision.
3. `web/src/pages/PolicyPdfReview.tsx` submits `review_token`, `confirmed_original: true` and a category of `policy`, `sop` or `catalogue`. Omit `public_passage` for staff only. Optional approval requires a plain display title, a one-based page number and a verbatim passage of up to 1,200 characters occurring exactly once on that page. The server derives the start and exclusive end offsets in cleaned page text and stores only that passage for future customer use.
4. Publication locks the document, rechecks current HQ membership and locks the index before verifying the token. A stale review returns 409. An invalid passage returns 422 without publishing. The stored binding covers the manifest, reviewer, UTC timestamp, category, audience and passage. Revocation takes the same document lock and is terminal.

## Case guidance and rule selection

HQ can choose a configured issue when uploading a policy. The stable topic is `case_<issue>`, for example `case_missing_items`. Only reviewed documents in the policy category participate. SOPs, catalogues and arbitrary topics provide no case rule. This lets each business opt in separately.

1. After case authorization, `app/rag/case_policy.py` matches the case customer to the verified order and uses its location and brand. The policy must cover both the order business date and today's business date in the configured timezone. The end date is exclusive.
2. Location takes precedence over brand, then organization. A tie blocks guidance. A withdrawn or expired narrower rule that covered the order prevents silent substitution of a broader policy. With no active match, a previously bound proposal still fails its fingerprint check.
3. Recheck HQ reviewer membership, publication binding, complete page reconstruction, vectors and exact approved offsets. Changed authority or invalid evidence requires review. Similarity scores cannot resolve a conflict.
4. `GET /cases/{case_id}` refreshes access and returns `policy_evidence` with cache storage disabled. Staff can identify the document, version and approved page when present. An authenticated owner can see only the approved public title, page and exact excerpt. A staff-only publication supplies no customer passage. The UI refreshes on focus and periodically. A stale decision loses its quote.

The model, answer cache and graph checkpoints receive no PDF body or excerpt. The internal `include_pdfs=True` search is for index checks. Never use it to authorize guidance. See `test_case_policy.py`, `test_case_guidance.py` and `test_case_policy_dispatch.py` under `tests/integration/`.

## Case questions and citations

The question panel uses `POST /cases/{case_id}/questions` separately from the reply composer and decision actions. `app/engine/case_answers.py` recognizes complete supported phrases. This path does not call a language model or send PDFs to an embedding service. The existing reviewed PDF pipeline supplies a version-bound passage.

1. **Authorize the case (S17.1d).** Start in My cases or the staff queue. Resolve the case and its linked order on the server. Text cannot switch orders. Deny inaccessible targets without disclosing their existence. Decline unrelated questions before retrieval.
2. **Verify each claim (S17.1c).** Reuse the case rule selection above. A payment result comes from matched execution and verification records. A policy explains a rule and cannot prove payment. Recheck access and evidence before display. Discard delayed results when the case or session changes.
3. **Separate the audiences (S17.1a and S17.1b).** Staff need the applicable rule, scope, options and approval limits. Customers need a clear answer and next step. Cite only an approved public passage with a safe title and verified page or section. Never send internal notes or document keys to the customer browser.
4. **Handle uncertainty (S17.1e).** If a refund is processing, say so without predicting a credit date. If rules conflict, preserve verified facts and request HQ review through authorized application code. Say the request was sent only after confirmation. A refusal or denied request never starts a referral.
5. **Check both businesses (S17.1f).** Use the 12 synthetic scenario families and compare English, Hindi and Hinglish answers. Check status, citations, access and side effects independently of tone. Missing required evidence blocks a pass.

A specific refund question requires an approved excerpt mentioning refunds. For a Section 2 guarantee question the parser checks that exact section for a supported review or approval clause. Unsupported phrasing can require human review. The excerpt remains in its approved language. Staff can see the document reference without a public passage. Customers cannot.

A pending choice hides its proposal amount but still checks the original approval binding. A status question reads execution and verification independently. Missing or contradictory terminal evidence yields an unconfirmed answer. The question service records only review requests and acknowledgements, with no raw question or PDF body.

## From PDF bytes to complete windows

`app/rag/pdf_policy.py` parses the whole upload synchronously. Each accepted window belongs to exactly one page.

1. Check the PDF signature, compute the SHA-256 digest and open a strict `pypdf.PdfReader`. Reject malformed, encrypted or empty documents. Limits are 10 MiB, 100 pages, 2,000,000 cleaned characters and 2,000 chunks per document.
2. Extract each page, normalize whitespace and NUL characters, and trim lines. Even one blank or image-only page rejects the entire upload. The first line with 3–160 characters becomes the heading. If none qualifies, the heading is `Policy page N`.
3. Start with up to 1,400 characters and prefer a nearby whitespace boundary. Check the complete embedding input, including the title and heading, with the model's own tokenizer. Halve an oversized candidate until it fits.
4. Start the next window up to `min(180, len(piece) // 3)` characters before the previous end. Drop overlap if needed to advance. Fail if the parser still cannot cover new text.

Page numbers start at one. Offsets `[char_start, char_end)` refer to cleaned page text. To check coverage, sort each page's windows by start offset. Begin at zero, reject gaps and append only the suffix beyond the previous end. Compare the result with the full cleaned page, including its last character.

This check establishes coverage of extracted text. It cannot establish whether the PDF text layer captured diagrams, table relationships or words inside images. OCR, malware scanning, isolated parsing and durable storage of original files remain outside the current implementation.

## Embeddings and storage

`app/rag/embeddings.py` uses FastEmbed with the local ONNX model `BAAI/bge-small-en-v1.5`. The document input combines title, heading and content. `fits_input` calls `model.model.tokenize([text])[0]` and requires no overflow plus at most 512 token IDs including special tokens. Counting IDs alone could accept an already truncated input. Documents use `embed` and queries use `query_embed`.

Upload runs with `local_files_only=True`. Before inserting the document, the API requires one finite, nonzero 384-dimensional vector per window. Indexing failure leaves no partial draft.

| PostgreSQL table | Fields to inspect |
| --- | --- |
| `policy_documents` | Tenant, opaque PDF key, source type, status, title, topic, scope, dates, version, hash, uploader and page count |
| `policy_chunks` | Tenant and document foreign key, unique tenant section reference, heading, text, pgvector embedding and metadata for number, pages, offsets and model |

See `app/core/models.py`, `migrations/versions/0012_policy_documents_and_chunks.py` and `migrations/versions/0038_policy_pdf_lifecycle.py`. The embedding column has a cosine HNSW index. Retrieval does not filter by model ID. Rebuild embeddings when changing models and keep `HashEmbedder` test vectors isolated.

## How a case selects evidence

1. In `app/engine/graph.py`, `retrieve_policies` embeds the query before opening the tenant transaction. It takes brand, location and the order's business date from verified evidence.
2. `app/rag/retrieve.py` applies tenant row-level security through the caller's session. `search_policies` selects published documents in scope with an inclusive start and exclusive end date. An optional topic limits the search. The default `include_pdfs=False` excludes PDFs before conflict detection and ranking.
3. Within each topic, location overrides brand, then organization, by section number. Broader policies keep any unclaimed sections. Multiple documents at the most specific level for a topic trigger a conflict, even with different section numbers.
4. PostgreSQL ranks eligible chunks by ascending cosine distance, then `section_ref`. The score is `round(1 - distance, 4)`. The helper defaults to four citations and the graph requests six. There is no minimum similarity threshold. Missing citations or conflicts trigger escalation.
5. `app/agents/prompts.py` marks retrieved text as untrusted evidence. The graph checks the proposed action, parameters and citations against allowed values. An invalid draft gets one repair attempt before escalation. Stored citations carry the section reference, document key and version.

For example, suppose an organization defines returns sections 1 and 2. A location replaces section 2 before the order date. The agent can retrieve organization section 1 and location section 2. Publishing a PDF on the same topic leaves those candidates unchanged. PDF chunk numbers describe reading order and cannot reliably identify equivalent rules across versions.

`app/api/decision_sources.py`, `app/api/routes_cases.py` and `app/api/routes_approvals.py` filter evidence at read time. Customer case access depends on ownership of the case and linked order. The responses suppress private PDF references and protect against disclosure through legacy proposal text.

## Troubleshooting and regression checks

| Symptom | Check |
| --- | --- |
| 403 or 404 | Verify the active membership, HQ role for management, document status and authorized business scope. |
| 415 or 422 | Check the upload MIME type, scope slug, date order, size and reported page. Export a searchable PDF and inspect every page. |
| 503 during indexing | Warm the model cache under the API service account outside the request. Check vector count, dimensions and validity. |
| Missing citation | Inspect the order date, scope, topic, source type and conflict list before investigating similarity. Keep document content and customer data out of logs. |

Use `tests/unit/test_pdf_policy.py` for coverage boundaries. Under `tests/integration/`, see `test_policy_pdf_api.py` for rollback, `test_policies_api.py` for visibility, `test_rag.py` for ranking and `test_decision_sources_api.py` for disclosure checks. The Sprint 16 local model exercise covered five pages and 19 vectors, including a query that ranked the last clause first.

## Offline document QA

A refund choice can still require approval. A local success with a missing or mismatched provider readback cannot confirm payment. Sprint 18 exercises these branches through the real case question handler, payment verifier and status projection with fixed synthetic records.

The matrix in `evals/document_qa/fixtures.py` has twelve families. Count a paraphrase, language, audience or business shape as a variant of its underlying case. The two shapes model brand and outlet scope. The runner tests the initial policy and a fresh request after revocation or replacement. A PDF instruction outside the approved excerpt must never appear in the answer or authorize an action.

- The adapter simulates database rows, scope filtering, settings, case stages and provider readback. It exercises policy precedence and approved passage checks. “Retrieval” here means a lookup and synthetic policy selection. Vector search, PDF ingestion and database isolation require separate tests.
- The gates compare allowed disclosures, citations, fixed translated messages, structured payment status, actions and the review request event. An in-memory event proves intent to route to HQ. Persistent delivery needs an integration check.
- A failed check blocks release. A missing mandatory check also blocks release. Only declared inapplicable checks can be skipped. Review changes to the translated claims before changing the vocabulary fingerprint in `gates.py`.
- Use Operations to reproduce a run. The 108 Sprint 17 renderer observations remain historical. The new matrix exercises different code and cannot establish improvement against that number.

## Retention safeguards

`docs/sprints/sprint-16.md` tracks acceptance evidence for selection and dispatch. See Operations for retirement, recovery and the separate decision required before enabling deletion.
