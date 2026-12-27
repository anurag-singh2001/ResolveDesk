# Workflows and agent execution

Follow a report from its order to the final provider check. The database records what the business authorized and what actually happened. Use the graph to understand how the system reached a proposal.

## Following a customer choice

When a customer answers a staff offer, the original proposal is superseded. The staff case and pending approval both expose `staff_review` for a pending decision. It identifies a customer pick, whether the viewer authored the proposal and the assigned staff name when available. The assignee is not proof of authority. The server still enforces live scope, limits and independent approval.

Trace the same order through the queue, proposal and case in both staff sessions. Verify the previous proposal cannot be approved, the replacement points back to the correct case and a customer receives no staff review details. The approval page refreshes on focus and checks every 15 seconds while waiting for a choice.

## Reading case history by role

Both staff screens read `GET /cases/{id}/timeline`. The approval shows the history inline. **View conversation** opens the messages on the case. Follow the order reference when switching views because the proposal ID changes after a selection.

In `app/engine/case_timeline.py`, read the options and amounts as recorded on `ProposalOffer` at `asked_at`. Match `chosen_code` to that snapshot and use `chosen_at` for the selection. A matching amount alone cannot establish a choice. Staff can compare the previous proposal with the replacement. Customers see the options the business actually offered and their own selection. Keep superseded internal proposals and reviewer information out of their history.

Check approval and provider confirmation separately. A pending choice cannot establish either. Verify the selected amount, decision and payment status against the same order after each handoff.

## Customer notifications and refund links

`GET /customer/updates` returns one current update per case for the signed-in customer, newest first. Staff receive 403. The tenant-scoped query checks ownership of the case and any linked order. It reads the current proposal, offer, approval, execution, verification and refund ledger together. The same status rules drive the case and the feed. Order completion alone cannot establish a refund. An open offer shows **Choose an option** without a suggested refund amount. On the case, the offer states the exact proposed refund subject to approval. For a confirmed refund, the visible time follows the provider execution in case history. A later verification gates the confirmed status without moving that timestamp.

`CustomerUpdatesProvider` shares this response between the bell, order list and order detail. Match orders by transaction ID and navigate by case ID. Several cases can share one order. The visible page checks every 30 seconds and refreshes on focus, navigation and opening the bell. The response uses `private, no-store`. A fetch failure hides outdated entries and offers **Retry** in the bell.

Selecting a bell entry or **Mark all as read** stores opaque update IDs in browser local storage under a key scoped to the tenant and user. Opening the bell alone leaves entries unread. A replacement proposal can generate a new unread update even at the same amount. With storage blocked, read state lasts only in memory. There is no cross-device read sync, database migration or external delivery. Use the case history for earlier steps.

## From an order to a case

In `web/src/pages/ReportProblemPage.tsx` a customer selects an issue on `/orders/:orderId/report`. A category triggers `GET /orders/{order_id}/remedy-options`. The server calculates eligible options, amounts and timing. The form sends the selected remedy, category and message to `POST /cases`. Free text sends a null category.

`GET /orders` and `GET /orders/{id}` also return the read-only channel: `source` (the order's `transactions.source`) and `via_delivery_app`, which is `is_aggregator_order` from `app/engine/eligibility.py` with the order's effective settings, so the label can never disagree with the refund rule. The customer's order cards (`ChannelBadge`) and the staff case page's Order card show it.

`app/api/routes_cases.py` checks identity and mode. `app/engine/cases.py` locks the customer and checks for an active case on that order. Active states are `open`, `investigating`, `awaiting_info`, `awaiting_approval` and `executing`. A repeat report reuses the case, recording messages up to the 50-message limit. A reply during `awaiting_info` schedules a resume.

**Sent once.** `POST /cases` and `POST /cases/{id}/messages` take an `idempotency_key`, stored on the message as `customer:<user>:<key>:<digest>`. The lookup runs under the order or case lock: the same send again returns the first case (200) and starts nothing; the same key with other details is a 409. `GET /customer/sent/{key}` answers "did it arrive?" for the caller only (404 otherwise). Erasure and retention clear the key with the words, because of the digest. PDF uploads derive the document id from tenant, person and key, so the primary key stops a second draft; `GET /policies/uploads/{key}` is the matching check.

- **Categorized report.** `resolver.py` uses business rules directly, including when agent mode is enabled. `ENGINE_MODE=deterministic` is the default and returns 422 for a missing category.
- **Uncategorized report.** With `ENGINE_MODE=agents`, a new investigating case schedules `agent_runner.run_agents` after commit. The customer follows progress in `/cases/:caseId`.

## Case questions and HQ review

The question panel on an order-linked case is separate from the agent graph. The browser submits a single question to `POST /cases/{case_id}/questions` in `app/api/routes_case_questions.py`. The language selector controls the answer copy. Staff context and source material retain their own wording.

1. Resolve the authenticated tenant, check `visible_case` and match the linked order to the case customer. The question cannot choose a different target. `app/engine/case_answers.py` matches whole phrases in English, Hindi or Hinglish. Next it denies any pointer elsewhere (`_RETARGET`: a digit, `#`, other, another, someone, different, staff, internal, outlet, brand, customer, doosra, kisi aur and Hindi equivalents). Then it tries whole-question own-case patterns (`_PATTERNS`, for example "where is my order", "has my refund been paid", "kab tak refund aayega"). Anything else naming a case or order is denied and the rest redirected, all before policy retrieval. The question text only picks an intent and never selects a record. Status questions that mention a refund or money (`asks_about_refund`) still need payment evidence.
2. Derive status from case and payment records. An open or closed case or a confirmed voucher cannot prove a refund. For policy, review and options questions, reuse the case evidence checks. Return only the permitted source fields. Staff can also see business scope, escalation limits and proposal or option details.
3. Recheck access before returning a supported answer. Unconfirmed outcomes, missing required policy evidence and exact credit date requests can trigger HQ review. The answer path does not post a reply, rerun the graph, approve or execute a remedy. The browser clears prior answers on focus changes and does not automatically resubmit questions.
4. HQ reads `GET /case-question-reviews` from **Cases to handle**. Pending state comes from the latest request or acknowledgment event per case. A transaction lock serializes changes so repeated questions share an open request. The inbox returns only the case ID and request time. The review events omit question and policy text.
5. Opening a request passes its timestamp to the case page. HQ sends that timestamp to `POST /cases/{case_id}/question-review/ack`. A stale acknowledgment returns 409. Refresh the inbox before retrying. Acknowledgment clears that request without closing the case.

For a regression walkthrough, report a missing item from an existing order, request a refund where eligible, check the pending case as scoped staff and verify status again as the customer after the decision. Ask a question requiring HQ review twice. Verify one inbox item, acknowledge it as HQ and confirm the payment count is unchanged.

## LangGraph state and routing

`app/engine/graph.py` defines `CaseState`. The identifiers are `tenant_id`, `case_id` and `run_id`. Routing uses `category`, `need`, `proposal_id`, `approval_status`, `execution_status`, `outcome` and `step_count`. Message text, evidence, citations and drafts stay in working memory during a run. `checkpoint.py` uses a direct autocommit connection to schema `lg`. Checkpoint tables lack tenant RLS, so derive the thread key `tenant_id:case_id` only from trusted context. Read durable decisions from application tables when resuming.

| Node | What happens | Alternate path |
| --- | --- | --- |
| `classify` | Reuse a known category or validate structured classification against the pack. Observe reply language. | Missing details or confidence below 0.6 leads to `ask`. Privacy grievances go to staff. |
| `investigate` | Gather evidence from the linked order. | Missing order leads to `ask`. |
| `ask` and `wait_info` | Send a templated question and interrupt. | Resume on the reply and classify again. |
| `policy` | Search with category and message in the order's business context. | Missing or conflicting policy escalates. |
| `resolve` | `decide_remedy` computes the permitted action and ceiling from verified facts. The model drafts within that action's schema. | No permitted action, `none` or an explicit escalation requires a person. |
| `propose` | Lock and recheck the investigating case before storing a validated proposal. | A staff takeover ends the run as `skipped`. |
| `approve` | Interrupt for a pending decision and reread approval on resume. | Rejection ends the graph. Approval enters `execute`. |
| `execute` and `verify` | Run the registered executor. Only `executed` routes to the verification node. | An action without an executor can remain approved. |

`retrieve_policies` embeds the query before opening the transaction. It filters published Markdown using the order's business date, brand and location. Published PDF text remains outside the case graph. `_check_draft` checks parameters, order identity, eligibility, the amount limit and retrieved citation references. The model gets one repair attempt. A second invalid draft escalates. Routing after classify, investigate, policy and resolve also escalates when the step counter reaches 12.

For the customer's view, follow `app/engine/case_timeline.py` and `app/api/decision_sources.py`. They derive status and explanation from recorded events, structured rule codes and visible policy references. A source that falls outside the reader's current access appears changed. Keep raw model quotes out of the response.

## Model selection and cost controls

`app/agents/` holds prompts, schemas and tools. `app/llm/providers.py` creates clients by role from `app/config.py`. Defaults select Groq `openai/gpt-oss-20b` for classification and Gemini `gemini-3.8-flash` for the main role. Groq `openai/gpt-oss-120b` is the default main fallback. Ollama supports local configuration with `qwen2.5:3b`.

The client backs off on rate limits and can switch to a configured alternative on provider failure. Both roles share a `RunBudget`. Defaults allow eight logical calls including cache hits and repairs, and 24 actual provider requests including retries and fallback. Budget exhaustion or model initialization failure sends the case to staff. Inspect `app/core/telemetry.py` for usage and job records. Check configured token prices before interpreting cost estimates.

## Approvals, execution and recovery

Staff use `/queue` and `/approvals/:proposalId`. `routing.py` assigns above-threshold or outlet-less work to HQ. Otherwise it prefers the location manager, then franchisee owner, then HQ. `approvals.py` independently checks permission. Eligible vouchers can auto-approve. Refunds always require human approval.

Voucher sizing. A standalone voucher, such as a late-delivery tier or a quality voucher, is limited by the order total, `voucher_max_paise` and, when the resolver sizes it, `voucher_percent` and the auto-approve cap. A voucher replaces a refund in two cases: when its case's pack rule offers a refund (a customer choice or `refund_missing`, with refunds going through the tenant), or when it supersedes a refund proposal anywhere up its switch chain. In both cases `app/engine/voucher_bound.py` adds a further limit. The base is the refund actually replaced: the nearest refund proposal in the switch chain, else the largest refund the rule offers on this order. Either way, the base never exceeds the refund cap (`refund_max_percent` of the total less refunds already held). The refund cap itself is the base only when no concrete refund amount exists. The cap is the base multiplied by `(100 + voucher_uplift_max_pct) / 100`, rounded down to a whole rupee and never below the base (`app/core/money.py` `uplift_cap_paise`). The bonus applies only while the customer has had fewer than `voucher_uplift_max_per_90d` uplifted vouchers in 90 days, counted from `approval.approved` audit events whose checks carry `voucher_uplifted`. After that the cap equals the base. `evaluate_proposal` derives the bound from the case and the supersession chain, never from params. The same bound feeds the switch and ask-the-customer ranges (`replaces_refund_paise`, single-paisa steps), the customer choice amounts, the staff remedy ranges and the rules summary note. A voucher above the refund cap is never auto-approved, and the existing four-eyes and owner-override rules still apply to it. Packs stored before these settings existed resolve to no bonus.

1. `proposals.py` binds the action, case and validated parameters to an immutable payload hash. `lifecycle.py` records the proposal and moves the case to `awaiting_approval` or `executing`.
2. `execute_approved` uses `dispatch.py` for both `refund` and `free_item_voucher`. Recheck the approval hash, expiry and eligibility. For a refund, lock the order, recheck the refundable balance and commit the reservation and execution together.
3. Call the connector outside the transaction with `P-<proposal_id>:refund:1` or `P-<proposal_id>:voucher:1`. Persist its result separately. Treat a timeout as `unknown`. Reconcile by the same key before retrying.
4. `verifier.py` compares the refund's provider status, amount and reference. Only verified success resolves it. A confirmed failure or mismatch escalates. `voucher_executor.py` requires provider confirmation before resolution.

`sweeper.py` recovers missed executions, reconciles unfinished requests, verifies missed refunds and escalates stale investigations. With `SCHEDULER_ENABLED` on, `scheduled_jobs.py` defaults to five-minute sweep and alert intervals plus daily retention and growth jobs. Retention defaults to a dry run. Review the target and results before enabling `SCHEDULER_RETENTION_APPLY`.

## Case policy changes during work

A PDF can explain a policy and prevent a stale action. It cannot set a refund amount, change order facts or grant approval. The graph compares current evidence before drafting and again when saving a proposal. Only a fingerprint of the selected publication and order context is stored in proposal validation. A changed selection requires a fresh decision, including when an older proposal had no PDF. Information replies rerun retrieval. On a policy escalation, the case owner subscriber uses the internal policy_review flag to route the case to a brand-authorized HQ owner. Redelivery respects later manual assignments.

Approval checks live membership and order scope. New human decisions record membership identity, role and update time in the audit event. Dispatch rechecks that authority and the proposal's policy before a new write or retry. Legacy decisions still require current authority. On a mismatch, review the case and its scope before creating a new proposal. New voucher reservations run the shared `evaluate_proposal` eligibility and fair-use checks. An ineligible voucher is recorded as failed and escalated before sending. For refunds and vouchers already sent, reconcile the original execution key first. A verified outcome survives withdrawal and must never trigger a second payout.

## Privacy and growth

Customer `/privacy` and `/privacy/export` use identity-bound `/me/*` endpoints. HQ reviews `/privacy-requests`. `data_rights.py` defers erasure for active work, holds or the one-year floor. Eligible erasure redacts contact, identity and message data while preserving financial records and audit history.

The growth feature flag gates `/growth`. Nightly analysis stores signals. Campaign execution in `app/modules/growth/executor.py` requires an intact audience and two approvals for the payload. Check marketing consent and exclude holdouts from sends. `verdict.py` compares repeat orders across assigned groups, including failed sends. Small samples or weak evidence yield `inconclusive`.

## HQ home read model

`GET /home` (`app/api/routes_home.py`) reads, never writes. "Needs you now" gathers undecided proposals on cases awaiting approval (minus those still waiting for the customer, as in `/cases/queue`), pending campaigns the caller may approve (in scope, unexpired, not proposed or already decided by them), open signals with no campaign and, for HQ only, privacy requests from `privacy_queue.queue` within `privacy_due_soon_days` of the target or past it. `rank_needs` in `app/core/home.py` sorts by the item's own deadline (privacy target, campaign expiry, proposal created + `DECISION_SLA_MINUTES`), then undated signals by drop size. With the growth flag off, campaign and signal items and "Fix this week" are left out.

"Yesterday" counts orders, late orders, cases and confirmed refunds per local day in `business_timezone`, grouped by `home_group_by`. The usual level is the median of the same weekday over four weeks; `compare` hides it and any percentage when those days had fewer than `MIN_SAMPLE` orders, or when any baseline day is before the group's (and channel's) first order (`history_complete`): a week with no data is unknown, never a zero day. Complaints leave out `NOT_COMPLAINTS` (`status_question`). "Fix this week" takes only signals created in the last `FIX_WINDOW_DAYS` (7). An order is late at the lowest non-apology late tier in force that day (`late_threshold_minutes`), excluding `late_delivery_excluded_causes`. "Money lost" reuses the insights attribution (refunds and vouchers by `updated_at`); deductions are always `unknown`.

## Simulated partner webhooks

Sprint 24 shows how ResolveDesk would take live order events from a delivery partner, without connecting to a real one. Every part is labelled **simulated**. No real partner calls these endpoints, and the Channels page never says "Connected".

`POST /webhooks/partners/{source_key}` (`app/api/routes_partner_webhooks.py`) needs no login. `receive` in `app/engine/partner_inbox.py` authenticates each request by its signature and runs these checks in order:

1. Outside dev and test the route returns 404. The signing secret exists only in those environments.
2. A body over 32 KB returns 413. A `source_key` that is not a slug returns 404.
3. The checks below all return the same 401 body, `{"status":"rejected"}`. Missing or malformed `X-RD-Endpoint`, `X-RD-Timestamp` or `X-RD-Signature` headers, and an unknown or disabled endpoint, are not logged. An endpoint whose source differs from the path (`source_mismatch`), an HMAC mismatch (`bad_signature`) and a timestamp more than 300 s from now (`stale_timestamp`) are logged for that endpoint.
4. The source must be a delivery-app card in the tenant's catalogue that also counts as an aggregator source (`partner_card`). Otherwise the route returns 404. This keeps the refund rule in force: a case on one of these orders is refused a refund because "the partner app handles it".
5. The body must match the strict schema in `app/core/partner_webhooks.py`: extra fields are refused, money is integer paise, the total must add up, and control characters are refused in every string field (complaint text may keep line breaks). A mismatch returns 422 and is logged as `invalid`.
6. Each event is handled in one short transaction with the tenant taken from the endpoint row. An event key already applied or ignored returns `duplicate`, which changes nothing; only the first `DUPLICATE_LOG_MAX` (3) copies of one event are logged. Follow-up events (`order.delivered`, `order.cancelled`, `complaint.raised`) match only an order this endpoint's webhook created at its location (`order_query`), and lock it `FOR UPDATE`, so a seeded order or another location's order is never touched and a concurrent delivered and cancelled cannot both apply. If a concurrent request wins the order ref, the event is `ignored` with `conflict`. If it wins the event key, the event is `duplicate`. Any other integrity error is raised. Otherwise the event is applied or ignored with a reason (`unknown_customer`, `unknown_item`, `brand_not_at_location`, `order_exists`, `unknown_order`, `order_cancelled`, `already_delivered`, `out_of_order`). An applied event writes an audit row.

The signature is `sha256=` followed by the hex HMAC-SHA256, keyed with the endpoint secret as UTF-8 bytes, over `f"{timestamp}."` plus the raw body bytes. The secret is never stored. It is `HMAC-SHA256(JWT_SECRET, "partner-sim:" + endpoint_id)` as hex.

The receiver must find the endpoint's tenant before any tenant is set, so it calls `partner_endpoint_lookup(uuid)` (migration 0042). This SECURITY DEFINER function returns only the tenant, source, location and disabled flag for one id.

Each event type maps onto the canonical order tables:

- `order.placed` writes the transaction (`source = source_key`, `status = placed`, at the endpoint's location), its line items, a `partner` payment that is captured, and a pending fulfilment. The existing lateness rules apply from there.
- `order.delivered` completes the order with its delivery time.
- `order.cancelled` cancels the order and its fulfilment.
- `complaint.raised` is recorded only. It never opens a case or proposes a refund.

The event log keeps a redacted summary: counts, paise amounts and times, with free text redacted and truncated. Emails and phone-like digit runs (with spaces, dots, dashes or brackets) become `[redacted]`. Names written inside free text are **not** removed; the summary keeps only short, truncated text and no customer reference. Rejections are logged at most `REJECT_LOG_PER_MINUTE` (20) times a minute per endpoint, and a failed log write still returns the same 401. An order whose payment was collected by a partner (`PARTNER_COLLECTED_METHOD`) is refunded by the partner whatever `aggregator_order_sources` says (`eligibility.aggregator_only`).

The demo controls are `GET /admin/partner-endpoints`, `GET /admin/partner-events` and `POST /admin/partner-sim/send`. They are for the HQ owner in dev and test only. The simulator builds a synthetic event from the tenant's demo customers and catalogue, signs it, and passes the raw bytes and headers to the same `receive` function in-process. It always answers 200, with the receiver's status in `http_status`; a 401 there never signs the web user out. `replay_last` re-signs the previous body with a fresh timestamp, as a partner retry would, and returns `duplicate`. The Channels card shows `simulated` when the tenant has an enabled endpoint at a location the caller can see and at least one event applied in the last 24 hours (`channels.simulated_sources`).

## Scenarios and regression checks

`evals/run.py` compares the agent graph with a single-call baseline using `tenants/<slug>/scenarios/`. `evals/metrics.py` scores classification, outcome, action, amount and injection resistance. Inspect `evals/reports/` even on exit code zero. Scenario errors and ceiling violations fail the run, while low scores alone do not.

The default evaluation can replace history. Use a dedicated scratch target with `--require-scratch`. The platform scenario lab runs one child process at a time and loses in-memory status on restart. Each confirmed run carries a stored request key, so a repeat after a lost answer or a restart never starts a second paid run.

| Check | Scope |
| --- | --- |
| `uv run pytest -q tests/unit` | Fast Python checks used by CI |
| `npm test` and `npm run build` in `web/` | Component behavior, TypeScript and production bundle |
| `tests/integration/`, `make test-isolation` and `make test-chaos` | Database behavior, access boundaries and recovery. Verify dedicated test URLs first. Missing test configuration can skip database checks. |
| Browser walkthrough | Report twice, inspect the same case, approve in scope, verify provider outcome and check access from another tenant. |
