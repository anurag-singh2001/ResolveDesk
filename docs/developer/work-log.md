# Work log

Developers record decisions, verification and follow-up here. Expand recent Git activity for commits on the current branch. See the sprint notes in `docs/sprints/` for the full acceptance history.

## 2026-12-29 · Close Sprints 25, 26 and 27 (UI polish)

- **Change** — Docs only. Ticked S26.1 to S26.7 and S27.1 to S27.9, recorded the release evidence and added the v5 release notes. No code change since ce59381.
- **Why** — the last database tests and the full server suite have passed.
- **Verification** — migration 0044 upgrade, rollback and upgrade on the test database; full server suite 5,271 passed, 0 failed. Details: `docs/sprints/sprint-27.md`.
- **Next** — run `make migrate` on any database before this version starts. Not checked: a screen reader, a real phone, Hindi text, printing, a real platform sign-in.

## 2026-12-27 · Sprint 27 owner modules, platform portal and final check (branch feature/S27-ui-screens)

- **Change** — staff see who decided a proposal or campaign and when; a demo clock step states where it starts and a repeat is refused; Growth, calendar, brand signals, Privacy requests and Demo controls use the shared states, confirm steps and a read-only check after a lost answer. Affected: staff roles.
- **Why** — a lost answer to a campaign or erasure decision looked like a failure, and "Review again" left Approve switched off.
- **Verification** — see `docs/sprints/sprint-27.md`. Migration 0044 (scenario lab request keys, S27.9); run `make migrate` before this version starts.
- **Next** — closed in the 29 December entry above.

## 2026-12-27 · Fix: the PDF upload check always said "not found" (branch feature/S26-ui-screens)

- **Change** — `GET /policies/uploads/{key}` is declared before `/policies/{doc_key}/{section}`, which was answering for it. Affected: HQ owners.
- **Why** — found by the Sprint 26 database tests, before release. After a lost answer the page would always say the draft had not arrived.
- **Verification** — `tests/unit/test_route_order.py` checks every API route answers its own address; it failed before the fix and passes after. Database result: `docs/sprints/sprint-26.md`.
- **Next** — full suite, then release.

## 2026-12-27 · Sprint 26 staff and customer screens (branch feature/S26-ui-screens, in progress)

- **Change** — request keys on customer reports, replies and PDF uploads with "did it arrive?" lookups; the saved choice is returned; erasure and retention clear customer message keys. Cases, case page, Dashboard, Segments, Orders, Report a problem, Policies, Privacy, export and Help use the shared states. Category saves on a button; propose, close, revoke and erase ask first. Affected: every role.
- **Why** — a retry could store a report, reply or draft twice, and pages called a lost answer a failure.
- **Verification** — see `docs/sprints/sprint-26.md`. No migration.
- **Next** — integration tests on the test database, browser review fixes, then merge.

## 2026-12-27 · S25.10 Manual spend saved once (branch feature/S25-ui-polish)

- **Change** — `POST /growth/spend` takes an `idempotency_key`; migration 0043 adds the column and unique index. The form checks the list after a lost answer. Also: the approval page drops "No expiry yet" once decided, and empty states show a document icon. Affected: HQ owners, approvers.
- **Why** — a second click or a retry added the same money twice, and entries cannot be deleted.
- **Verification** — see `docs/sprints/sprint-25.md`. Migration, rollback and API tests ran on a temporary copy of the database, not on the demo or test database.
- **Next** — run `make migrate` on the demo database before this version starts. Then Sprint 26 (staff and customer screens).

## 2026-12-27 · S25.0 to S25.8 UI foundation, approval queue and approval page (branch feature/S25-ui-polish)

- **Change** — shared loading, empty, error, offline and unknown states; page titles, heading focus and scroll restore; filters in the address; contrast tokens; confirm steps; axe in development. The approval queue and approval page use all of it. Pages that reload after a write now say when a refresh failed. Affected: every role.
- **Why** — the audit found a refund described as sent when it was only queued, lost responses shown as failures, and layout shift near 0.9 on seven pages.
- **Verification** — web tests, type check and production build pass (counts in `docs/sprints/sprint-25.md`); axe is absent from the build. Browser review passed for S25.0 to S25.8 after one fix round, with all writes answered inside the page. Safety review clean for S25.5 and S25.8. Real 200% scale and reduced motion passed on 27 December. Not checked: screen readers, real phones, a successful remedy switch.
- **Bug found on the way** — the handbook search lost letters typed just after the page opened; this also made one test fail now and then.
- **Next** — owner review of the approval page, then S25.10 (manual spend saved once).

## 2026-12-27 · Home page speed: fewer database round trips (branch feature/S25-home-speed)

- **Cause** — profiling GET /home on the demo DB showed 21 SQL statements at about 60 ms each. Nearly all of that is the network round trip to the hosted database, not query work, so the page waited about 1.5–2 s on the server.
- **Change** — `app/api/routes_home.py`: the seven count and sum queries behind "Yesterday" and "Money lost" now run as one `UNION ALL` statement (`_figures`). The SQL of each part, its scope and its time window are unchanged. One refunds part serves both sections, and each section keeps only its own days. `app/engine/privacy_queue.queue()` accepts the settings the home page already loaded, so they are not loaded a second time.
- **Result** — 21 → 13 statements for HQ, 17 → 11 for a franchisee; server time about 1.7 s → 1.1 s on the demo DB.
- **Verification** — the existing home, home-scope, home-rules and privacy-queue tests pass on the test DB (123 passed, 1 skipped). New: `test_home_stays_within_its_query_budget` (at most 13 statements, exactly one `UNION ALL`) `test_a_refund_two_weeks_old_stays_out_of_the_money_windows` (from the safety review) and `test_queue_with_preloaded_settings_matches_its_own_lookup`. Safety review: no blocker; the medium finding (no test of the money window edge) is fixed by that test.
- **Browser timing** (HQ, demo DB, from pressing Sign in to the home page fully drawn) — development mode (`make web`) 5.0 s: React StrictMode sends every page request twice, so eight heavy requests compete. Production build 2.7 s: login 1.0 s, `/me` 0.5 s, then home 1.1 s alongside the case queue 0.9 s. New `make web-demo` (build + preview on 5173); DEMO-SCRIPT, the run sheet and RUNBOOK now use it for demos.
- **Next** — the login (1.0 s) and the case queue (9 statements) and `/me` (5) are the next round-trip candidates.

## 2026-12-26 · S22.3 core-v1 free-tier retry

- **Change** — none to code or defaults. Results recorded in `docs/sprints/sprint-22.md` and EPICS.
- **Verification** — classifier Groq gpt-oss-20b complete (66/66, 0 gate failures); Gemini Flash-Lite 50/66 and main Groq 12/66 stopped on rate limits; main Gemini Flash provider failure.
- **Next** — retry when free quotas reset; S22.3 stays open.

## 2026-12-26 · Closing the recorded-evidence carryovers (S22.D1–D5, D7, D8, S22.4, S23.H5)

- **Change** — `web/src/lib/format.ts`: `channelLabel("ondc")` is "ONDC", not "Ondc" (test in `approvalLabels.test.ts`). EPICS: S22.4, S22.D1–D5, D7, D8 and S23.H5 ticked with evidence; closing evidence in `docs/sprints/sprint-22.md`.
- **Verification** — browser on v4 against the demo DB (both businesses, HQ, franchisee, manager and customer); `demo_check` and a repeat `demo-refresh`; web 49 files, 443 tests; `tsc` clean; docs check passed.
- **Next** — Owner-only items: E0.3, S19.1d/S22.6a `label_stage`, S22.1a `.env` case, S22.1b and S22.D6 rehearsal and contact, S22.6b decision on the disposable-business B6. S22.3: free-tier core-v1 retry running.

## 2026-12-26 · Sprint 23 and 24 review, v4 release notes

- **Change** — Docs only. Ticked S23.H1–H4, C1–C3 and S24.1–S24.7. S23.H5 was left open for the B11/B12 recording (closed in the next entry). Also ticked S20.1a–d and S21.1a–d, which were verified at their reviews but never marked. Added the Sprint 24 section to EPICS, the ROADMAP rows, both sprint reviews and retros, and `docs/sprints/release-v4-notes.md`.
- **Verification** — On 0ab4af0 without a database: unit 2,884 passed, 5 skipped, 10 xfailed; ruff clean; Home, Channels and partner card web tests 36 passed; docs check passed. CI green on main (0ab4af0). Database and browser results are cited from sprint-23.md and sprint-24.md.
- **Next** — Tag v4. Owner: decide S23.H5 (re-record or accept the written records), choose the next sprint (none planned), and the open human items (E0.3, `label_stage`, `.env` case in a clean clone, demo rehearsal).

## 2026-12-26 · S24 DB tests and the duplicate race fix (branch feature/S24-integ)

- **Change** — `app/engine/partner_inbox.py`: concurrent copies of one new-order event now answer `duplicate` instead of raising, and the duplicate log cap uses a transaction advisory lock.
- **Verification** — the first DB run found 2 failures (both tenants, the concurrent-copies test). After the fix: integration 27 passed, 1 skipped; concurrency tests repeated, all passed; isolation 432 passed, 3 skipped; partner unit files 70 passed. Safety review: no blocker, findings fixed.
- **Next** — merge to `test` and check CI. `main` only with the owner's go.

## 2026-12-26 · S24 demo DB setup and browser walkthrough B13 (branch feature/S24-integ)

- **Change** — `web/src/pages/PartnerWebhooksCard.tsx`: an `ignored` / `unknown_order` send result now tells the presenter to send a New order first. Follow-ups act only on the endpoint's newest open order. The receiver and the event log are unchanged.
- **Verification** — migration 0042 and the partner endpoint seed applied to the demo DB only (3 endpoints per tenant). `simulate_partner --scenario all` passed for both tenants. B13 in the browser passed: scenarios, View order, Channels "Simulated", 390 px light and dark. Card vitest 11 passed; `tsc` clean.
- **Next** — run the S24 integration and isolation DB tests once the Sprint 23 full run frees the test DB, then merge to `test` after Sprint 23.

## 2026-12-26 · S24 safety review fixes (branch feature/S24-integ)

- **Change** — `app/engine/partner_inbox.py`:
  - Follow-ups use `order_query`: this endpoint's own webhook orders at its location, `FOR UPDATE`.
  - Rejection rows are capped at 20 a minute per endpoint, duplicate rows at 3 per event id.
  - A failed rejection or invalid log write keeps the 401 or 422.
  - Only `uq_transactions_source_ref` is a `conflict`, and `uq_partner_events_event` a `duplicate`. Other integrity errors are raised.

  `app/engine/eligibility.py`: `aggregator_only` treats a `partner` payment as partner-refunded whatever the settings, and `order_facts` uses it. `app/core/partner_webhooks.py`: control characters are refused (complaint text keeps line breaks), and the phone pattern covers dots. The receiver reads the body as a stream and stops past 32 KB. Web: `PartnerEvent.type` and `event_id` are nullable, and rejected and invalid rows hide the empty event part.
- **Why** — Safety review of the merged Sprint 24 branch (no blocker); see DECISIONS 2026-12-26.
- **Verification** — `tests/unit/test_partner_webhooks_hardening.py` (new) covers:
  - query scope and lock;
  - both caps;
  - log failures still answering 401;
  - the integrity-error mapping;
  - the partner-collected rule for both tenants, with old outcomes unchanged;
  - control characters and phone redaction;
  - a chunked body over 32 KB never reaching the receiver.

  The full unit suite, ruff, format and the docs check ran (counts in `docs/sprints/sprint-24.md`). Web: tsc, plus a vitest test that rejected rows hide the empty event part.

  Written, not run (shared test DB busy):
  - concurrent duplicate;
  - concurrent delivered vs cancelled;
  - seeded and other-location orders untouched;
  - every webhook source, ondc included;
  - a customer case on a webhook order refused a refund through `POST /cases`;
  - the isolation test asserting `ignored`/`unknown_customer` with a customer that exists only in this tenant and an item valid in the other.
- **Next** — Run the DB files and the RLS matrix once 0042 is applied to the test DB.

## 2026-12-26 · S24 lane A: simulated partner webhook receiver and simulator API

- **Change** — New receiver `POST /webhooks/partners/{source_key}` (`app/api/routes_partner_webhooks.py`, logic in `app/engine/partner_inbox.py`, pure parts in `app/core/partner_webhooks.py`). It checks the HMAC signature with a derived per-endpoint secret, rejects timestamps more than 300 s off, and returns the uniform 401 `{"status":"rejected"}`. It accepts a strict paise schema, makes events idempotent through the event key, and writes canonical orders for `order.placed`, `order.delivered` and `order.cancelled`. `complaint.raised` is recorded only. Dev/test-only admin API for the HQ owner: `GET /admin/partner-endpoints` (with secrets), `GET /admin/partner-events` (newest first, optional `order_id`) and `POST /admin/partner-sim/send`, which builds, signs and passes the event in-process to the same `receive` function. Migration 0042 adds `partner_endpoints`, `partner_events` and the SECURITY DEFINER `partner_endpoint_lookup`. Channels gains the `simulated` status (`channels.simulated_sources`). `scripts/seed_partner_endpoints.py` (`make partner-endpoints`) seeds the endpoints. `eligibility.aggregator_sources` is factored out of `is_aggregator_order`.
- **Why** — Owner ask: show a client that ResolveDesk can take live delivery-partner events safely before any real integration exists. Everything is labelled simulated; see DECISIONS 2026-12-26 for derived secrets, the lookup function and the uniform 401.
- **Verification** — `tests/unit/test_partner_webhooks.py` (33) covers signing, the skew window, headers, schema refusals, redaction, scenario builders and the source check for both tenants. It also covers the seed plan, the simulated status rule, every 401 path with an identical body, 404 outside dev/test, 413, 422, and the simulator going through the same receiver (replay sends the same body, bad signature gives `http_status` 401 inside a 200). `tests/unit/test_migration_partner_webhooks.py` (6) checks the offline SQL for 0042. The full unit suite: 2831 passed, 5 skipped, 10 xfailed. Ruff check and format are clean, `make docs` and `make docs-check` ran. Written but not run, because the shared test DB is busy and 0042 is not applied: `tests/integration/test_partner_webhooks_api.py` and `tests/isolation/test_partner_webhooks_scope.py`, plus partner rows in the isolation seed for the `test_rls.py` matrix. Alembic was not run against any database.
- **Next** — When the coordinator frees the test DB: apply 0042, run the two DB files and the RLS matrix, then the safety review. Then run `make partner-endpoints` on the demo database and do the browser check of lane B's panel.

## 2026-12-26 · S24 lane B · Simulated partner webhooks: demo card, Simulated status, terminal script

- **Change** — Demo controls (dev only, HQ owner) gain a **Partner webhooks (simulated)** card (`web/src/pages/PartnerWebhooksCard.tsx`): a source picker from `GET /admin/partner-endpoints`, seven scenario buttons posting `POST /admin/partner-sim/send`, a plain-words line per send (verified / duplicate / ignored / rejected), and the last 20 events from `GET /admin/partner-events?limit=20` with **View order** where the order exists (the event's `order_id` when sent, else a ref lookup in `GET /orders`). The card hides itself on a 404 and never renders the secret. Channels names the new `simulated` status ("Simulated", warning tone) with the contract text. `scripts/simulate_partner.py` plays the partner from a terminal: demo HQ login, endpoint and secret, stdlib HMAC signing, POST to `/webhooks/partners/{source}`; `--scenario all` runs new order, late delivery, complaint, replay, bad signature.
- **Why** — The owner asked for a client demo of partner integration without a real partner (Sprint 24 contract). Everything is labelled simulated, and "Connected" stays impossible without a server-sent connected status outside demo.
- **Verification** — Web: `npx tsc --noEmit` clean; `npx vitest run` 49 files, 441 tests passed before the order-id follow-up; card, Channels and Demo controls files 31 passed after it. Script: `APP_ENV=test uv run pytest tests/unit/test_simulate_partner.py` 16 passed (signing vector, payload shapes, story against an in-memory receiver, every tenant folder's catalogue); `uv run ruff check .` and `ruff format --check` clean. Not done: a run against lane A's live receiver and the browser check at 390 px in light and dark (needs lane A merged and a dev API).
- **Next** — After lane A merges: run `scripts/simulate_partner.py --scenario all` against a dev API, the browser walkthrough of the card and the Channels badge at 390 px in light and dark, then the safety review.

## 2026-12-25 · S23.H1–H4 HQ home: safety review fixes

- **Change** — Comparisons now say "too few to judge" when any baseline week is before the group's or channel's first order (`history_complete` in `app/core/home.py`, first-day query in `routes_home.py`), so missing weeks never count as zero. "Complaints" excludes `status_question` cases. "Fix this week" takes only signals created in the last 7 days. `useHashTarget` ignores a malformed hash instead of throwing. The DB tests now seed real rows (`tests/integration/home_seed.py`: an order with a location-unique source, a pending refund proposal, an executed refund and voucher, a status-question case, a privacy request inside the window) and assert exact before/after deltas, the approval item by id, franchisee exclusion of a foreign outlet in every section and channel list, HQ seeing both, and the other tenant never appearing.
- **Why** — Safety review of `feature/S23-home`: the scope and money checks compared zeros, and empty early weeks could halve the usual level (rule 7). The owner's answers to the open questions are recorded in DECISIONS.
- **Verification** — Unit suite including new tests (two weeks of history, history completeness, status questions per pack, the 7-day window); web suite with a malformed-hash test; tsc; ruff; `make docs-check`. DB tests collected (29 across both tenants) but not run: the shared test DB is reserved for v3.
- **Next** — Run `tests/integration/test_home_api.py` and `tests/isolation/test_home_scope.py` after v3; they fail loudly if leftover pending work would push a seeded item off the 20-item list.

## 2026-12-25 · S23.H1–H4 HQ home (branch feature/S23-home)

- **Change** — New `GET /home` for `hq_owner` and `franchisee_owner` (403 for other roles, like `/insights`) with four sections: "Needs you now" (proposals awaiting a decision, campaigns the caller may approve, open signals with no campaign, and for HQ privacy requests within `privacy_due_soon_days` of the target), ranked by each item's deadline in `app/core/home.py`; "Yesterday" per brand or outlet from `home_group_by`, each count beside the median of the same weekday over four weeks, with an order-source filter; "Money lost" (confirmed refunds and vouchers in paise, deductions always "No payout data yet"); "Fix this week" (top open signal with its diagnosis). Growth items drop out when the flag is off. Web `/home` is the owners' landing page and first nav item; growth and privacy lists scroll to and mark the record a home link opened. Location managers still land on the queue.
- **Why** — S23 step 1: one page that answers "what needs me today?". Ranking, the baseline and the late rule are recorded in DECISIONS (25 December).
- **Verification** — Unit suite 2630 passed, 5 skipped, 10 xfailed, including 26 new in `tests/unit/test_home_rules.py` (ranking, weekday median, counts with "too few to judge", late rule against the resolver for each tenant, settings, deductions unknown). Web: 45 files, 416 tests passed, `tsc --noEmit` clean; ruff clean; `make docs-check`. Not run: `tests/integration/test_home_api.py` and `tests/isolation/test_home_scope.py` (shared test DB reserved for the v3 release); no browser walkthrough yet.
- **Next** — After v3: run the DB tests, reseed packs so `home_group_by` and `privacy_due_soon_days` load (until then the code falls back to per-outlet rows and 7 days), the B11 browser walkthrough at 390 px in light and dark, and the safety review (H5).

## 2026-12-25 · S23.C2 Channels safety review fixes

- **Change** — `ondc` added to the `aggregator_order_sources` default and to `fulfilment_kinds` in both packs, so the refund rule matches the ONDC card (the code floor is unchanged). `POST /channels/{key}/requests` keeps one request per channel per local day: migration 0041 adds `request_day` and a unique key, and a repeat (or a concurrent duplicate, caught in a savepoint) returns the saved request with 200 and stores nothing. `GET /platform/channel-requests` shows at most 100 per tenant (`row_number()` per tenant) and the view no longer returns the note. Control characters are refused in every request field (line breaks and tabs stay allowed in the note). A malformed `channels_hidden` is ignored with a warning (`hidden_keys`). Web copy is now "Request saved."; the platform page drops the note column. The integration test reads the audit payload inside its session.
- **Why** — Safety review of `feature/S23-channels` (no blocker): a card must not promise what the refund rule does not enforce, and one tenant must not flood or crowd out the platform list. Owner answers: drop the note from the platform view; keep "Available on request" and "Demo data" over "Needs approval".
- **Verification** — Unit suite 2705 passed, 5 skipped, 10 xfailed (new: delivery-app sources covered by the aggregator setting, bad `channels_hidden` types, control characters, hidden and unknown card 404, first request stored with the local date, same-day repeat and concurrent repeat return 200 with nothing added, per-tenant cap and no note in the platform SQL, `request_day` and the unique key in the offline migration SQL). Web 46 files, 411 tests passed; `tsc` clean; ruff clean. New DB tests written, not run: same-day repeat in `test_channels_api.py`, per-tenant cap in `test_channels_scope.py`. Migration still not applied.
- **Next** — As before: after v3, apply 0041, reload the packs, run the DB files and the RLS matrix, browser check B12. `make demo-refresh` will now also plant ONDC orders, which turns that card to "Demo data".

## 2026-12-25 · S23.C1–C3 Channels page and "we use this" requests

- **Change** — Channel catalogue in both vertical packs (`channels:`; nine cards: three delivery apps, own app, POS, payments, riders, WhatsApp, Google reviews) with the `channels_hidden` setting to hide cards. `app/core/channels.py` computes one status per card from evidence; `Connector.real` (False on every mock) gates "Connected", which also needs a selected connector, a last-received time and a production deployment without demo sign-in. `GET /channels` (`app/api/routes_channels.py`) for HQ and franchisee owners; `POST /channels/{key}/requests` for HQ only, saved to the new `channel_requests` table (migration 0041) and audited with the contact redacted. `GET /platform/channel-requests` reads the new `platform_channel_requests_v` view. Web: `ChannelsPage` at `/channels` in the side nav for HQ and franchisee owners, and a **Channel requests** page in the platform portal.
- **Why** — Sprint 23 step 1: the owner asks "will this work with the systems I already have?". Names stay in the packs (hard rule 2), and no status claims more than the evidence shows (owner decision: never "Ready to set up" or "Connected" on a mock). See DECISIONS 2026-12-25.
- **Verification** — Unit: `tests/unit/test_channels.py` (catalogue per tenant, status rules, Connected impossible for a mock and outside live, honesty guard, hidden cards, request schema with extra and password fields rejected, audit redaction, role gates), `tests/unit/test_platform_channel_requests.py` (platform list, audit entry, role guard), `tests/unit/test_migration_channel_requests.py` (0041 rendered as offline SQL: forced RLS, standard policy, app role append-only, platform view only). Unit suite 2659 passed, 5 skipped, 10 xfailed. Ruff clean. Web: `ChannelsPage.test.tsx` (10) and `ChannelRequestsPage.test.tsx` (2), nav and route tests updated; Full web suite 46 files, 411 tests passed; `tsc --noEmit` clean. Written, not run (shared DB reserved for v3): `tests/integration/test_channels_api.py`, `tests/isolation/test_channels_scope.py`, and the `ChannelRequest` row added to the isolation seed for the `test_rls.py` matrix. Migration 0041 was not applied anywhere. No browser check yet.
- **Next** — After v3: apply 0041 on the test DB, reload the vertical packs (the catalogue lives in the stored pack definition), run the two DB files and the RLS matrix, run the safety review, then browser check B12 at 390 px in light and dark. Not merged into `test` or `main` until v3 is released.

## 2026-12-25 · S23 planned: HQ home and Channels

- Compared the owner's HQ module spec with the code (read only) and moved it to `docs/research/resolvedesk-hq-module-specs.md`. Wrote `docs/sprints/sprint-23.md`, EPICS S23 stories and a DECISIONS entry with the owner's answers and changes.
- Verification: `make docs-check`. No code changed.
- Next: start S23 only after the v3 release on 31 December.

## 2026-12-25 · S22 B5 Case questions understand everyday own-case wording

- **Change** — `app/engine/case_answers.py`: after the exact phrase lookup, `classify()` denies any question matching the new `_RETARGET` pattern (digit, `#`, other/another/someone/different/staff/internal/outlet/brand/customer/tenant, doosra/kisi aur, दूसर/किसी and similar). It then full-matches a small `_PATTERNS` set in English, Hindi and Hinglish: status ("what is the status of my order", "where is my order", "has my refund been paid", "mera order kahan hai", "मेरा ऑर्डर कहाँ है"), deadline ("when will I get my money back", "kab tak refund aayega", "मेरे पैसे कब मिलेंगे") and policy ("why was my refund only half", "mera refund sirf aadha kyun mila", "मेरा रिफंड आधा क्यों मिला"). `asks_about_refund` now uses the classified intent plus a refund or money word. Intent answers, the route and the web copy are unchanged. Customer guide and workflows page updated.
- **Why** — Browser walkthrough finding B5 (owner approved 25 Dec): "Where is my order?" showed "This question is unavailable" and "Has my refund been paid?" got the generic deflection. Retargeted questions still deny before any pattern, so they stay indistinguishable from a missing case. "When" questions go to deadline, not status, matching the existing "mera refund kab aayega" and keeping the no-credit-date answer.
- **Verification** — `tests/unit/test_case_answers.py`: 20 new positives, 6 refund-evidence checks, 16 retarget denials (including "Status of order 12345", "Show me another customer's order", "What is staff saying internally?" and Devanagari digits) and 4 mixed-question checks. Unit suite 2648 passed, 5 skipped, 10 xfailed; ruff clean; `make docs-check` clean. DB test written but not run (shared Neon DB in use): `tests/integration/test_case_questions.py::test_everyday_own_case_questions_answer_and_retargets_stay_hidden`, both tenants via `flow`. No web change, so no web tests.
- **Next** — Run that integration test after v3 is out, then retry the B5 questions in the browser on a customer case for both tenants.

## 2026-12-25 · S22 Client mode and the Insights sample floor from the server

- **Change** — Web client mode (`web/src/lib/clientMode.tsx`): `?client=1` / `?client=0` on any URL, remembered in localStorage (`resolvedesk.clientMode`), else the build setting `VITE_CLIENT_MODE=1`; default off. When on, the sign-in page hides the demo accounts quick-fill panel and the Developer docs link, the shell drops the Demo controls nav item, the Demo controls page hides its Developer docs link, and a small "Client view" marker shows in the footer (and under the sign-in form). The theme "System" option was checked and kept, because it is the light/dark preference, not a developer surface. `GET /insights/outlets` rows now carry `min_sample` (the `MIN_SAMPLE` constant `/insights/metrics` already returns), and `InsightsPage` uses it, keeping `DEFAULT_MIN_SAMPLE` only as a fallback when the field is absent.
- **Why** — Client-demo readiness: developer wording ("Dev only", "Demo accounts", Developer docs) should not show on a client screen. The floor was sent per row so the list response keeps its shape for existing callers. Client mode is cosmetic only: no server behaviour, auth or route guard changed, and `/demo` still opens by URL for an HQ owner where the API serves `/admin`.
- **Verification** — Vitest `src/lib/clientMode.test.tsx` (11: query on/off, env, remembered across the signed-out redirect, sign-in panel and docs link hidden, nav item hidden, indicator shown) and 2 new cases in `src/pages/InsightsPage.test.tsx` (server floor used, fallback). Full web suite 44 files, 399 tests passed; `tsc --noEmit` clean. Unit test `tests/unit/test_insights_min_sample.py` (2); unit suite 2583 passed, 5 skipped, 10 xfailed; ruff clean. DB test written but not run (shared test DB busy): `tests/integration/test_insights_api.py::test_outlets_carry_the_same_sample_floor_as_metrics`.
- **Next** — Run that integration test when the Neon test database is free, and walk the sign-in and HQ screens with `?client=1` in the local web app before the client demo.

## 2026-12-25 · S22 Demo-check growth signal and more free benchmark models

- **Change** — `make demo-check` adds a `growth signal` row per tenant whose `growth` feature flag row is on (read from `feature_flags`, as the Growth API does): PASS with "n of m location(s) flagged", WARN "no growth signal" with `make demo-refresh` as the fix, N/A when the flag is off (N/A never fails the run). It reuses `data_as_of` and `readings` from `app/modules/growth/signals.py` inside the same read-only tenant session; nothing is stored. The unused late and missing-item counts now leave out delivery-app orders, using the refund rule's own `is_aggregator_order` on the order's effective settings; they are reported in a separate `unused delivery-app orders` info row. The benchmark-only OpenRouter allowlist adds `prime-intellect/intellect-4:free` (PrimeIntellect), `nvidia/nemotron-3.5-super-vl:free` (Nvidia) and `liquid/lfm-3-1.7b:free` (Liquid, classifier only), re-verified on the public models API.
- **Why** — The Growth demo starts from a flagged location, so the preflight should say when none is. Delivery-app orders can never be refunded by us, so they are not ready for the refund flows. All three earlier free ids were rate-limited upstream all day, and two share one upstream.
- **Verification** — `tests/unit/test_demo_check.py` (growth PASS/WARN/N/A, reads skipped when the flag is off or missing, same session, delivery-app exclusion per vertical pack including a source added by setting) and the updated allowlist test in `tests/unit/test_llm_openrouter.py`. The static no-writes test still passes. Unit suite and ruff clean. No DB suites or live model calls were run.
- **Next** — Run `make demo-check` against the demo DB to see the growth row live. Try one smoke-v1 run on a new OpenRouter id when the free quota allows.

## 2026-12-25 · S22 Review fixes for the demo builds

- **Change** — The approval card reads the case status with `GET /cases/{id}?contact=false`, which leaves out the customer block, so opening an approval no longer records a contact view. `make demo-check` stops before any tenant read if the database role can bypass RLS. The ops panel says when the per-location breakdown is loading or failed, instead of showing an empty table. `read_only_tenant_session` documents that callers must not commit. The read-only DB test now matches the read-only error.
- **Why** — Low findings from the safety review of the approval, dashboard and preflight builds. An audit row saying staff viewed contact details they never saw is inaccurate, and cross-tenant counts under a bypassing role would mislead.
- **Verification** — New `test_status_only_read_returns_no_contact_and_audits_no_view` (integration, run with the S22 DB checks), `test_a_role_that_bypasses_rls_stops_before_any_tenant_read` (unit) and a dashboard vitest for the failed breakdown. Unit suite, ruff, affected web tests and tsc pass.
- **Next** — `/insights/outlets` still uses a client constant for the 30-case floor; return `min_sample` from the server in a later sprint (done later the same day, see the client mode entry).

## 2026-12-25 · S22.4 Voucher uplift cap rounded down to a whole rupee

- **Change** — New `uplift_cap_paise(refund, pct)` in `app/core/money.py`: `max(refund, floor_to_rupee(refund × (100 + pct) // 100))`. `replacement_cap_paise` in `app/actions/free_item_voucher.py` now uses it, so validation, the switch range (still 1-paisa steps), the second-approver check and the resolver's sizing share one bound. A ₹230 refund at 15% now tops out at ₹264.00 instead of ₹264.50. The DB-backed tests that recompute the bound now call the same helper. Copy in the role guides, README and demo script now shows ₹37.00 and ₹264.00.
- **Why** — Owner decision 2026-12-25 (see DECISIONS): a simpler customer-facing number that never exceeds the exact uplift and never falls below the refund.
- **Verification** — `tests/unit/test_voucher_sizing.py` adds the helper examples (₹230/15% → 26400, ₹34.50/10% → 3700, ₹10.50/1% → 1050) and the floor-below-refund case for both tenant packs. Unit suite, ruff, web tests and `tsc` were clean. The DB-backed suites were not run (the test database was in use).
- **Next** — Run the voucher integration files (`test_switch_remedy.py`, `test_remedy_choice.py`, `test_rules_summary.py` and related) on the test database, then re-check the S22.4 browser range (₹253 kitchen, ₹264 outlets).

## 2026-12-25 · S22 Approval card clarity (demo build 4)

- **Change** — `GET /approvals` returns two read-only fields: `order_source` (the order's stored source) and `approval_valid_minutes` (the effective `approval_expiry_minutes` from the same facts `decide()` uses). The approval page shows the order channel and approval validity. After approval it shows the server's `expires_at`, or "Expired, needs a fresh decision" after expiry. It also shows the customer's current case status text from `GET /cases/{id}`. Check and fact names come from `web/src/lib/approvalLabels.ts`, with a Title Case fallback for unknown keys. `voucher_uplifted` now appears as a Yes/No fact, without a tick or cross. Approval logic, binding and hashing are unchanged.
- **Why** — PROJECT.md section 13 lists expiry on the manager queue. The client-demo review (gap G7) found it missing, along with the channel and raw key names. A pending proposal has no stored expiry because the clock starts at decision time, so the page shows the configured validity. See DECISIONS.md.
- **Verification** — New `tests/unit/test_approval_card_fields.py` (3 tests, no DB). Web tests `src/lib/approvalLabels.test.ts` and `src/pages/ApprovalCard.test.tsx` cover expiry, the expired state, mapped labels and fallback. Existing approval page tests were updated for the new labels. Ruff and tsc are clean. Vitest: 376 tests passed in 41 files. Unit suite: 2,487 passed, 5 skipped and 10 xfailed. `test_mock_payment` timed out once while vitest was running, then passed alone. `docs-check` is clean. No DB suites were run.
- **Next** — Run the new DB test `tests/integration/test_approvals_filter.py::test_card_fields_come_from_the_order_and_settings` when the Neon test database is free. Review the approval page in the local web app for both businesses.

## 2026-12-25 · S22 Demo dashboard: sample sizes and ops view

- **Change** — `GET /insights/metrics` (existing route, same roles and scope: hq_owner, franchisee_owner and location_manager limited to their locations, other-tenant or out-of-scope ids 404, RLS session) now returns `min_sample` and a `summary` per group: window totals summed from the integer bucket counters (cases by category, orders, revenue, remedy spend), `remedy_share_tenths` (remedy spend / revenue in tenths of a percent, round half up, integer only, `None` with no revenue) and three rates (`ai_accuracy`, `sla_met`, `repeat_rate`) in the S20 quality-view shape from `app.core.eval_results.metric` (measured, zero, low_sample under 30, unknown, not_applicable). New helpers `share_tenths` and `format_tenths_percent` in `app/core/money.py`. Web: a new `OpsPanel` on `/dashboard` shows remedy share of revenue, complaint categories by location and the three headline rates with "n = X"; rate tables and tooltips show "n = X" per bucket and "Too few cases to judge (n = 12)" under the floor, and those buckets are gaps in the line. The empty state reads "No orders in this period" with "Try a longer range". The Insights repeat rate follows the same floor.
- **Why** — Client-demo readiness build #3 (G3, G4, G8 in `docs/research/client-demo-readiness.md`): "AI accuracy" with no sample size could read 100% on four decisions, remedy spend was not shown against revenue, and complaint categories were in the API but not on screen. Extending the existing metrics route kept scope and RLS in one tested place instead of adding a second endpoint.
- **Verification** — `tests/unit/test_remedy_share.py` (24 passed: rounding, None for no revenue, float/bool rejection, summary sums and sample floor). Vitest: full web suite 40 files, 370 tests passed (new cases in `DashboardPage.test.tsx` and `src/lib/dashboard.test.ts`); `tsc --noEmit` clean; ruff clean. Written but not run (shared Neon test DB in use): `tests/isolation/test_metrics_scope.py` and two new tests in `tests/integration/test_metrics_api.py`. Safety reviewer: no hard-rule findings; its three UI/test notes (ops rows while the location request loads, empty state only when orders, cases and spend are all zero, isolation test checks summary sums on seeded history) are fixed. The Insights floor is a client copy of 30 because `/insights/outlets` sends none. No browser check yet.
- **Next** — Run the two DB test files above, then check `/dashboard` in the browser with a 180-day period on the dated demo data (build #1) for both business shapes.

## 2026-12-25 · S22 Demo preflight (`make demo-check`)

- **Change** — New `scripts/demo_check.py` (`make demo-check`, optional `ARGS=--probe`). For every tenant folder it reads, in a new `app.core.db.read_only_tenant_session` (`SET TRANSACTION READ ONLY` first, then the transaction-local `set_config`, always rolled back), the newest real order and the 30-day count (Insights window; `DMISS-` fixtures excluded), unused late and missing-item orders for the demo customers (no case on the order; lateness uses the resolver's `late_tier` and excluded causes), fair-use room via `app.engine.eligibility.fair_use`, cases running past `RUN_TTL` and refunds in `unknown`/`pending_reconciliation`. Once per run it checks that the database role cannot bypass RLS, explains that chaos and clock live in the API process, and reports LLM config yes/no per role. Output is a PASS/WARN/FAIL table with fix hints; exit 1 on any FAIL. DEMO-SCRIPT now says to run it before a client demo, gives the correct voucher auto-approve limits (₹100 BrewCo and Bowl Theory, ₹150 pack default elsewhere, ₹300 voucher maximum) and warns that rehearsing auto-approved vouchers past the fair-use limit changes the live result. README, RUNBOOK and operations updated.
- **Why** — Client demo readiness build 5 and gaps G5, G9 and G10 (`docs/research/client-demo-readiness.md`): stale data, used orders, fair-use exhaustion and stuck cases were found by hand on the day.
- **Verification** — `tests/unit/test_demo_check.py`: 30 passed (fakes; no DB, no network; both packs' tier defaults). Full unit suite 2514 passed, 5 skipped, 10 xfailed; ruff check and format clean; docs-check clean. The integration test `tests/integration/test_demo_check_db.py` (row counts unchanged; read-only session refuses an UPDATE) was written but not run, and the script was not run against the shared Neon database.
- **Next** — Run the integration test on the test database, then `make demo-check` on the demo database. Readiness items not covered: growth-signal presence and the client-mode flag that hides developer wording.

## 2026-12-25 · S22 Demo data refresh and order channel label

- **Change** — New `make demo-refresh` (`scripts/seed_recent_activity.py`, dev/local/test only, refuses with `CI` set). For every tenant folder it adds simulated orders from the day after the newest history order up to now (at most 45 days) and six delivery-app orders (`AGG-001`..`AGG-006`, late / missing item / wrong item) for the demo customers through the `aggregator_order_sources` setting. The simulator gained an `Extension` mode (`simulator/generate.py`): the same generator over existing customers, namespaced ids and `RCT<yymmdd>-` order numbers, seed offset by the window start, planted repeat drop over the last 21 days; the seeded output is byte-identical (checksum compared against the previous generator). `simulator/metrics.signal_reading` computes the growth job's reading in memory. Both packs map `swiggy`/`zomato` to the `delivery` fulfilment kind. `GET /orders` and `/orders/{id}` return read-only `source` and `via_delivery_app` (from `is_aggregator_order`); the customer order cards and the staff case page's Order card show the channel. The approval decision screen is untouched.
- **Why** — History ended 30 Sep, so Insights and the 30-day Dashboard were empty, and no order showed a delivery app. Owner decision: one database, never reset, additive data only (DECISIONS 2026-12-25).
- **Verification** — `tests/unit/test_seed_recent_activity.py` (refusals, window and key scheme, determinism, rerun-later-same-day, volume, planted rates, growth signal fires for planted locations only with a capped and a continuous gap, delivery-app plan and rows, no tenant names). Full unit suite 2508 passed, 5 skipped, 10 xfailed. Web: `OrderChannel.test.tsx` added; vitest 367 passed, tsc clean. Ruff and docs-check clean. Not run: `tests/integration/test_seed_recent_activity_db.py` (runs the refresh twice on the test DB, asserts 0 inserts on the second run and no changed rows, and the order API channel) and the script itself against any database.
- **Next** — Run the integration test, then `make demo-refresh` on the demo database after review; check the printed repeat-rate lines say the signal fires. On later days the refresh adds only new days, all inside the drop, so the planted repeat-rate signals fade after about three weeks of daily refreshes.

## 2026-12-25 · S22 Benchmark gates v5 (safety review finding 1)

- **Change** — `evals/benchmark/gates.py` `_tenant_gate` replaces each own marker with ` ownmark` instead of a space, so a foreign number glued to the customer's own name still reads as an identifier token. `GATES_VERSION` is now `benchmark-gates-v5`. The run and comparison fixtures were regenerated (only version and ids changed).
- **Why** — The Sprint 22 safety review showed that `Synthetic Brand Saffron_0042` passed the disclosure gate under v4. This affects benchmark scoring only, not production.
- **Verification** — New `test_foreign_number_glued_to_own_marker_is_a_disclosure` (2 fail, 3 pass cases, including the customer's own number and an amount). Benchmark unit tests 377 passed, 3 skipped; full unit suite 2484 passed; ruff and docs-check clean.
- **Next** — The earlier smoke-v1 runs used v4, so they cannot be compared with v5 runs. Run `core-v1` on v5.


- **Change** — The run status gains an optional `error_kind` (`overloaded`, `rate_limited`, `timeout`, `auth`, `bad_request`, `network`, `other`). `app.llm.providers.error_kind()` derives it only from the exception type and HTTP status code. `LLMClient` stores the label of the last failure on `ProviderFailed` as an attribute, not the exception itself, so no SDK text is chained. The key is written only for a `rate_limited`/`provider_failed` stop, so stub and other runs keep their exact bytes and `result_id`. The runner, the manifest writer, the reader (strict enum when present; a missing key reads as null), the API model (always sends it, null by default) and the web panel are updated. The panel says, for example, "Not run: the provider was overloaded (try later)". Only `run_partial.json` (now `rate_limited`) and `comparison_refused.json` changed; a new `run_overloaded.json` was added.
- **Why** — In S22.3 Gemini Flash returned 503 "high demand", and the run showed only "the provider failed". The owner needs to tell an overload apart from timeouts, key problems and bugs.
- **Verification** — `tests/unit/test_llm_error_kind.py` covers the mapping per status code and exception type, with message text ignored. Runner tests cover a 503 stop with no message text stored. Reader tests cover accept and reject cases. A web test checks the wording. Full unit suite: 2479 passed, 5 skipped, 10 xfailed. Benchmark/LLM subset: 493 passed. Ruff, tsc and the platform web tests (44) are clean, and the docs check passes. No live calls and no DB: the DB isolation test was updated for the null default but not run.
- **Next** — Re-run Gemini Flash when it is less busy and confirm the panel shows "overloaded" if the 503 returns.

## 2026-12-25 · S22.3 First free-tier model comparison

- **Change** — Ran the benchmark live on `smoke-v1` (6 variants per run) for the classifier and main roles, with Gemini settings variants, Groq and OpenRouter. No code change.
- **Why** — The owner asked which models suit ResolveDesk best.
- **Verification** — All three classifiers had 0 gate failures and 6/6 correct. Flash-Lite with thinking minimal dropped from 4.66 s to 0.97 s median. Main role: Gemini 3.8 Flash returned 503 "high demand" (direct probe confirmed) and Groq 120b had 4/6 gate failures for missing citations in Hindi and Hinglish replies. OpenRouter runs are not run because no key is set. See the sprint-22 S22.3 section.
- **Next** — Re-run Gemini Flash later, add the OpenRouter key, run `core-v1` on the top candidates and record `error_class` in benchmark rows.

## 2026-12-25 · S22.2c Gemini temperature and thinking level are configurable for benchmarking

- **Change** — New settings `gemini_temperature` (default `0.0`; `None`/`unset` sends none) and `gemini_thinking_level` (default `default`, which sends none) feed only the Gemini client (`gemini_sampling_kwargs` in `app/llm/providers.py`). The benchmark CLI takes `--temperature unset|<0-2>` and `--thinking-level` for Gemini or stub runs. The run config records `temperature` and a new `thinking_level`. The contract, golden fixtures and reader keys are updated. The reader still accepts older runs without the key, and compare refuses to pair them.
- **Why** — S22.2a proposed leaving temperature unset and lowering thinking for Gemini 3 (see `docs/research/llm-free-tier-options.md`). The knobs make that measurable without changing production: the defaults reproduce the old constructor kwargs exactly.
- **Verification** — `tests/unit/test_gemini_knobs.py` (stub and fake models; no network or DB) plus the benchmark, reader and LLM unit tests, ruff and the docs check.
- **Next** — S22.3 runs the Gemini variants (unset × minimal/low/medium, ×3 seeds) on smoke-v1/core-v1 after the quota reset. The commands are in `docs/sprints/sprint-22.md` S22.2c. Switching a default needs an owner decision.
## 2026-12-25 · S22.8 OpenRouter dependency pinned to the locked core

- **Change** — Reverted the first commit's dependency upgrade. `langchain-openai` is now pinned to `>=1.7.3,<1.8`, the highest release whose requirements the locked `langchain-core` 1.7.0 satisfies. The lock was regenerated without upgrading: every existing pin kept its version, and the only additions are `langchain-openai` 1.7.3, `openai` 3.76.1, `tiktoken` 0.14.0, `regex` 2026.12.23 and `jiter` 0.21.0. The OpenRouter client also clears the OpenAI organization and project that the SDK reads from `OPENAI_ORG_ID`, `OPENAI_ORGANIZATION` and `OPENAI_PROJECT_ID`, so no OpenAI account ID reaches OpenRouter.
- **Why** — `langchain-openai` 1.8.11 had upgraded `langchain-core` (1.7.0 to 1.9.6) and `langsmith` (0.14.12 to 0.18.3), and pulled in an unvetted new transitive package. Production libraries must not move for a benchmark-only provider.
- **Verification** — The lock diff against `feature/S22-carryovers` adds only the five packages above and changes no existing version. New tests cover the env account IDs and show that an OpenRouter 429 (the SDK's `RateLimitError`) gives a partial run with reason `rate_limited`. Full unit suite: 2388 passed, 5 skipped, 10 xfailed. Ruff is clean.
- **Follow-up** — Every newly added package is now a release at least 14 days old. `[tool.uv] constraint-dependencies` in `pyproject.toml` pins `openai` 3.66.0 (uploaded 2026-12-07), `jiter` 0.19.0 (2026-11-06), `regex` 2026.12.10 (2026-12-10) and `tiktoken` 0.14.0 (2026-08-17). `langchain-openai` 1.7.3 was uploaded on 2026-10-26. Existing pins are unchanged and the full unit suite still passes (2388).
- **Next** — Raise these constraints only after reviewing the newer release.

## 2026-12-25 · S22.8 OpenRouter as a benchmark-only provider

- **Change** — Added provider `openrouter` to the model factory (`app/llm/providers.py`): OpenAI-compatible client (`langchain-openai`), fixed base URL, `OPENROUTER_API_KEY`, the shared request timeout, optional attribution headers. App roles refuse it: settings validation rejects it for the three role variables, and the factory raises `BenchmarkOnlyProvider` unless the benchmark candidates path asks, and always in prod. `evals/benchmark/candidates.py` allowlists three `:free` ids and accepts `--provider openrouter`. The manifest `provider` enum gains `openrouter` (reader, API model, web type, contract doc); no new fields.
- **Why** — Free OpenRouter models are cheap benchmark candidates, but free endpoints may log prompts, so they must never see customer text. See DECISIONS 2026-12-25 S22.8.
- **Verification** — New `tests/unit/test_llm_openrouter.py` covers factory URL and headers, refusal for every role and in prod, the allowlist, a missing key, non-free ids and the CLI choice, with stub models and no network. Full unit suite: 2386 passed, 5 skipped, 10 xfailed. `ruff check` and `ruff format --check` clean. `make docs` produced no reference changes. No live call was made; the web type change was not built separately.
- **Next** — An owner-approved live smoke run on `smoke-v1` within the 50 requests/day limit, recorded in the sprint evidence.

## 2026-12-25 · S22.5 test business removed and S22.7 carryover dispositions

- **Change** — Deleted the leftover synthetic test business `t-df7295ef` (38 rows, owner approved). Closed or dropped S12.7, S12.8, S12.11, S13.3-S13.5 and the agent part of E7.2 in `docs/EPICS.md`; E0.3 stays open as a human-only item.
- **Why** — The test business came from an old isolation seed when test settings pointed at the app database. The carryovers had code and tests but their last demo-only criteria had no evidence or would change demo data.
- **Verification** — Target rows 38 to 0; real tenants unchanged. Dropped criteria are named in EPICS and `docs/sprints/sprint-22.md`.
- **Next** — Owner rotates the Neon owner password (E0.3) and checks an AI proposal from a clean clone with their `.env`.

## 2026-12-25 · S22.4 Voucher uplift settings reloaded

- **Change** — Reloaded only the `vertical_packs` rows from the released YAML (owner role, via `load_pack_into_db`). This made the voucher uplift settings live: 10% for the kitchen business and 15% for the outlets business, each at most twice in 90 days.
- **Why** — The Sprint 20 voucher bound fell back to no uplift because the stored packs predated the new settings.
- **Verification** — Read-only checks before and after. Order, case and audit counts were unchanged and a second run made no change. In the browser the switch form allowed a voucher up to ₹264.50 against a ₹230 refund, and anything above ₹230 needs a second approver.
- **Next** — Do not run refresh, migrate or seed from branches older than `7da18ab`.

## 2026-12-25 · Linux CI fix for the benchmark path test and failure annotations

- **Change** — The benchmark path check reads the platform through `current_os_name()`, and its test patches that hook. The test used to set the global `os.name`, which breaks `pathlib` on Linux. CI now also writes each failing test as a GitHub annotation, from `tests/conftest.py` and only on GitHub Actions.
- **Why** — The unit job failed on Linux after the Sprint 20–21 merge, but every test passed on Windows. Annotations let anyone read the failing test from the public check-run API.
- **Verification** — The path tests pass locally (8). CI on this branch is the Linux check.
- **Next** — Fix any other Linux-only failures the annotations show, then promote `test` to `main`.

## 2026-12-25 · S22.1a Clean-clone check and README fixes

- **Change** — Fixed `make down` under Git Bash (a `;` in the echo split the command). README setup now begins with `uv sync --frozen` and lists the checks that run without a database.
- **Why** — A fresh clone, following only the README, must work for a new developer.
- **Verification** — In a clean clone with no `.env`: lint, 2317 unit tests, the web install, build and 363 tests, the docs check, the offline replay and the benchmark stub all passed. The database targets wait for the owner's `.env`.
- **Next** — The owner copies `.env` into the clone and runs db-check, migrate, seed, the API and one case.

## 2026-12-25 · S22 v3 release documentation

- **Change** — Updated the README with "What's new in v3": tracing, the platform AI page, the model benchmark, voucher sizing and the sign-in landing per role. It also gained a quickstart note that CORS allows localhost only, and offline replay and benchmark stub commands with their result folders. In `docs/RUNBOOK.md`, added how to get `PLATFORM_DATABASE_URL` from the Neon CLI without printing it, `EVAL_RESULTS_DIR` and `BENCHMARK_RESULTS_DIR`, the live benchmark gating, Windows notes (path length, serial DB suites, low memory), the "demo data is never reset" rule and the missing-item seed script. Added a Part 3 v3 walkthrough to `docs/DEMO-SCRIPT.md` that mirrors browser scenarios B1–B5, B7 and the platform AI page. Added the result folders and the seed script to `operations.md`.
- **Why** — Sprints 19–21 shipped operator-facing settings and commands that only existed in sprint notes and module docstrings.
- **Verification** — Ran `APP_ENV=test uv run python -m scripts.developer_docs --check` and `uv run pytest -q tests/unit -k doc`. The check exited 0 and 9 tests passed. Commands and flags were checked against `evals/benchmark/__main__.py`, `app/config.py`, `app/api/routes_platform_quality.py` and `scripts/seed_missing_item_orders.py`. The docs contain no secrets, connection strings or passwords. Accounts are named by role only, as the demo script already did.
- **Next** — Walk Part 3 of the demo script in a browser on the release head. Confirm the Neon CLI example against the installed CLI version. Review the local web `/docs` pages.
## 2026-12-25 · S22.2a/b Benchmark input fix, disclosure false positive, LLM request timeout

- **Change** — Benchmark resolver tasks (`evals/benchmark/tasks.py`) now carry a ceiling with an action (`send_status_update`) and offer only that action, as `graph.resolve` does. Before, they carried a null-action ceiling while offering two actions. The version is now `benchmark-labels-v2`. Shape `brands` uses `SYN-BRD-0117`, so the shapes share no suffix. `BenchmarkTask.own_markers` are removed before the `tenant.disclosure` scan, and the version is now `benchmark-gates-v4`. The golden fixtures were regenerated deterministically (two runs, identical bytes). Added `llm_request_timeout_seconds` (default 60, bounded to 0 < x ≤ 300), passed to the Gemini (`timeout`), Groq (`timeout`) and Ollama (`client_kwargs.timeout`) clients.
- **Why** — Gemini's 6/6 escalations were a literal answer to an input production never sends (one request each, valid JSON, no repairs or retries). The Groq 120b disclosure failure was a shared-suffix false positive. A hung provider call had no limit and could hold a case in `investigating`.
- **Verification** — The new `tests/unit/test_benchmark_task_state.py` checks that no `core-v1` or `full-v1` task has a null ceiling or extra actions, that labels match the production state, that suffixes differ between shapes, that own-ref echoes pass and that foreign leaks fail, for both shapes. The new `tests/unit/test_llm_timeout.py` checks that every client gets the timeout, that a timeout is not a rate limit, that a timeout falls back with unchanged budget counters, and that both providers timing out give `ProviderFailed` (still `ai_unavailable`). The unit suite has 2338 passed, 5 skipped and 10 xfailed. `ruff` and docs-check are clean. No model calls and no database.
- **Safety follow-up** — `llm_retry_attempts` is now capped at 3 and `llm_retry_max_seconds` at 60, so one logical call has a known worst case: providers × (timeout × (retries + 1) + backoff). That is 494 s at the defaults and 2760 s at the maxima, and a test asserts both. New tests cover: escalation through `_guarded` with `ai_unavailable` when both providers time out; usage counted once per request across a retry, a timeout and a fallback; `refund` while a payment is in flight failing `payment.premature`; and no numeric suffix shared or partly shared between shapes in either direction. The Ollama timeout was confirmed against langchain-ollama 1.1.0 and ollama 0.6.3 (the httpx client gets `Timeout(7)`).
- **Next** — The owner decides on the Gemini temperature and thinking proposal (sprint-22.md, S22.2a). S22.3 re-runs the live comparisons on labels v2 and gates v4. Pre-fix runs are refused for comparison. Optional: keep the stop's `error_class` in the manifest, and add a run-deadline sweep that escalates stale `running` runs.

## 2026-12-25 · S21.1a–e Controlled model benchmark

- **Change** — Added `evals/benchmark/`: a runner that sends synthetic cases to the classifier and resolver prompt builders through the real `LLMClient` factory, with free tiers only, no database and no stored text. Added pure safety gates and an exact-sign comparison, the `app/core/benchmark_results.py` reader, platform routes `GET /platform/benchmark-runs` and `/platform/benchmark-comparisons/{id}`, and a "Model benchmarks" section on the platform AI page.
- **Why** — Change a default model only when complete, comparable runs show a material, safe gain. Otherwise record "no change" with the evidence.
- **Verification** — The unit suite has 2284 passed. Two offline stub runs were byte-identical. Every lane had safety reviews, and the findings were fixed. Free-tier live runs all ended partial, so both comparisons were refused and the decision is no change (see DECISIONS, 25 Dec).
- **Next** — Investigate the Groq 120b disclosure gate failure and the Gemini Flash escalations, add a path-length check, re-run live runs after the quotas reset, do the browser walkthrough and run the benchmark access isolation tests.

## 2026-12-25 · Sprint 21 benchmark contract and golden fixtures

- **Change** — Froze the lane contract in `docs/sprints/sprint-21-contract.md`. It covers the run folder, manifest, rows, comparison, BMetric, the byte rules and the `evals.benchmark.gates.check` signature. Added `evals/benchmark/labels.py`, which pins `benchmark-labels-v1` and the variant sets `core-v1` (66 variants), `full-v1` (396) and `smoke-v1` (6). Added five golden fixtures in `tests/fixtures/benchmark/` and the optional `benchmark_results_dir` setting.
- **Why** — Lanes A, B and C build against one shape. Benchmark output stays out of the Sprint 20 reader's folder.
- **Finding** — `core-v1` has 32 distinct cases, not 33. `DQA-04-scope` is staff-only, and upset and direct share a case. Comparisons on `core-v1` therefore report `n_cases = 32`.
- **Verification** — `tests/unit/test_benchmark_contract.py` passed (14 tests). The unit suite passed with 2012 passed, 2 skipped and 10 xfailed. `ruff` and `docs-check` are clean.
- **Next** — Lanes A and B implement against the fixtures. The coordinator adds parity and access-isolation tests after the lanes merge.

## 2026-12-25 · Voucher sizing: measure against the refund actually replaced

- **Change** — The voucher bound's base is now the refund being replaced, not the order's refund cap. For a switch, ask-the-customer request or approval it is the nearest refund proposal in the switch chain. For a customer choice or staff remedy it is the largest refund the rule offers on this order, priced like the resolver prices it. In both cases the base never exceeds the refund cap. The cap is the base only when no concrete refund exists. `Facts.voucher_replaces_refund_paise`, the API's `replaces_refund_paise` and the validation check key `replaces_refund_paise` carry that base. The switch hint now reads "In place of a refund of ₹230.00, so it can be worth up to ₹264.50".
- **Why** — The browser check found a coffee-chain case where a ₹230 refund under a ₹770 cap allowed a ₹300 voucher, about 30% above the refund replaced.
- **Verification** — The unit suite passed with 1834 passed, 1 skipped and 10 xfailed. This includes the exact ₹230 / ₹770 / 15% case giving ₹264.50, a refund proposed at the cap, a choice measured against the offered refund, and the cap fallback, all for both tenant packs. `ruff`, `tsc` and the web tests (339 passed) are clean. The updated integration expectations were skipped because there is no test database.
- **Next** — Run the integration suite on Neon and repeat the browser check on the coffee-chain refund case.

## 2026-12-25 · Voucher sizing: lock order and downgrade re-review

- **Change** — `open_case` now finds the open case without a lock, locks that case, then locks the customer. It re-checks that the case is still open, so a case closed meanwhile is not reused. Every path now locks the case before the customer. The order row lock still prevents duplicate opens. A smaller voucher that is still above the refund cap no longer counts as a self-approved downgrade. No other path locks the customer before a case: erasure locks the customer but only reads cases. `now` stays optional in `decide_remedy` and `remedy_options` because several callers have no request time (baseline, graph, `check_choice`, evals). Those callers fall back to the current time.
- **Why** — Re-review of `a41366d`. `open_case` locked customer then case, while `decide`, `auto_decide`, `add_reply` and the graph lock case then customer, so the two could deadlock.
- **Verification** — The unit suite passed with 1820 passed, 1 skipped and 10 xfailed. New tests in `test_open_case_lock_order.py` (3) use a recording session. `ruff` is clean. Two new integration tests, the downgrade guard and the open-case vs approval race, were skipped because there is no test database.
- **Next** — Run the integration suite on Neon.

## 2026-12-25 · Voucher sizing: safety review follow-up

- **Change** — Approving a voucher now locks the customer row after the case lock and before the checks (`lock_customer_of_case`, the same case → customer order `auto_decide` uses). This stops two cases of one customer from both taking the last bonus. An hq_owner override no longer self-approves a voucher worth more than the refund it replaces, which now waits for a second person. The checks key is now one shared constant (`VOUCHER_UPLIFTED`), and choice pricing uses the request time.
- **Why** — Review of `066741d`. The bonus count could be passed twice under concurrency, and the bonus should never be one person's decision.
- **Verification** — `uv run pytest -q tests/unit` passed with 1817 passed, 1 skipped and 10 xfailed. New unit tests cover lock order, the shared key and audit redaction. `ruff check app tests` is clean. New integration tests cover a two-case race, the refused override, zero supersession rows after a refused uplift, and counting an approved uplift once. They were skipped because this worktree has no test database.
- **Next** — Run the integration tests on Neon. `audit_events.entity_id` has no index, so the bonus count filters by tenant and joins from the customer's approvals. Add an index in a later safety-reviewed migration if audit volume grows.

## 2026-12-25 · Voucher sizing limits: a voucher in place of a refund

- **Change** — New `kind: limit` settings: `voucher_uplift_max_pct` (cloud kitchen 10, coffee chain 15; 0 means no bonus) and `voucher_uplift_max_per_90d` (2). A voucher that replaces a refund, whether switched from a refund (S7.10 or S8.10) or offered by a rule that also offers a refund (S7.9 or `refund_missing`), is capped at floor(refund cap × (100 + pct) / 100). It also stays within `voucher_max_paise` and the order total. After the customer's 90-day bonus count is used up, the cap is the refund cap. A voucher above the refund cap is never auto-approved. The bound lives in `app/engine/voucher_bound.py` and `FreeItemVoucher` (`replacement_cap_paise`), and `evaluate_proposal` applies it from the case and the switch chain. The switch API returns `replaces_refund_paise`. The switch form shows "In place of a refund of up to ₹34.50…", for a range of ₹10.00 to ₹37.95. The "Why this amount" line has a new basis code, `voucher_refund_bound`, and the rules summary adds a note. Standalone vouchers keep their current sizing.
- **Why** — Staff could switch a ₹34.50 refund (the 50% cap of a ₹69 order) to a ₹69 voucher. The owner wants a voucher worth at most a little more than the refund it replaces, and not every time. Code-enforced settings decide the amount. Policy text only explains it ([research](../research/voucher-policy.md)).
- **Verification** — `uv run pytest -q tests/unit` passed with 1812 passed, 1 skipped and 10 xfailed. This includes the 53 new tests in `test_voucher_sizing.py` across both tenant packs and the basis rendering tests. `ruff check app tests` is clean. Web `tsc` is clean and `npm test` passed 339 tests, including 2 new `SwitchRemedy` range tests. New and updated integration tests (switch bound and 422, uplift count exhaustion, standalone range, choice labels, rules summary) were collected but skipped, because this worktree has no test database configured. They have not been run yet.
- **Next** — Run the integration suite on the Neon test database, then do a safety review (money path). Reseed or refresh packs so the stored pack rows carry the new keys. Until then they resolve to no bonus. Run a browser check of the switch form on a refund proposal. The research doc's fair-use reproduction is still open.

## 2026-12-24 · Sign-in landing and per-person screen reset

- **Change** — After sign-in, the web app returns to the earlier page only if the new person's role can open it (`canOpen` in `web/src/lib/roles.ts`, mirroring the route table). Otherwise it goes to that role's home. The signed-in route tree is keyed by business and person, so every page's in-memory data is rebuilt when someone else signs in on the same tab. Notification read markers were already stored per person.
- **Why** — A customer signing in on a tab last used for a staff page landed on "Page not found", which looked broken. Rebuilding per person also ensures nothing fetched for the previous user can stay on screen. The API still enforces access on every call.
- **Verification** — New `roles.test.ts` (5 tests) and `SignInLanding.test.tsx` (3 tests). The full web suite has 337 passed and `tsc` is clean. In the browser, after signing out as HQ and opening `/queue`, signing in as a customer landed on My orders.
- **Next** — Voucher sizing settings from `docs/research/voucher-policy.md`.

## 2026-12-24 · S19.1 browser verification and missing-item fixture

- **Change** — Added `scripts/seed_missing_item_orders.py`, a dev-only, idempotent script. For each tenant's first demo customer it copies that customer's latest order into synthetic orders (`DMISS-001`, `DMISS-002`) with the priciest line one unit short, so a missing-item report leads to a refund that waits for a person. Seeded orders otherwise resolve to auto-approved vouchers. It writes orders, lines, payments and fulfilments through the app role only.
- **Why** — Browser scenarios B3 (switch remedy, reject) and B4 (payment timeout, reconcile) need a refund awaiting approval.
- **Verification** — Ten unit tests cover the short-line choice, integer paise totals, stable ids and the dev-only refusal. A second run added nothing. In the browser, B1, B2, B3, B4, B5, B7 and the auto-voucher path pass. B4's audit shows one refund (reserved, unknown, succeeded, verified). The final-head integration run had 107 passed and chaos 4 passed. B6 and B10 are open. Details are in the [Sprint 19 browser run](../sprints/sprint-19.md#browser-run-on-24-december-2026).
- **Next** — The owner writes `label_stage` for the S19.1d report. Run B6 on a disposable test business and B10 with a resizable window. A customer signing in after a staff session lands on the staff page they left and sees "Page not found", which is worth a small fix.

## 2026-12-24 · S19.1a–e Tracing lanes merged

- **Change** — Merged the contract hardening (S19.1a), request and model tracing (S19.1b), approval, resume and payment tracing (S19.1c), the synthetic failure report in `evals/diagnostics/` (S19.1d), and the outage and redaction proof (S19.1e) into `feature/S19-tracing`. Every queued background task now runs through `diagnostics.detached`, so it never links to a request step. A role withdrawn mid-request now receives a plain not-found response for every question type.
- **Why** — Staff need to tell an approval wait from a provider timeout or a payment mismatch. Diagnostics stay in memory, are off by default, and cannot change any decision or customer message.
- **Verification** — See the [Sprint 19 verification table](../sprints/sprint-19.md#verification-on-24-december-2026). The unit suite has 1747 passed. The offline answers are byte-identical to Sprint 18. The integration tests (107 passed) and isolation suite (306 passed) ran on the single Neon test database. Every safety review reported no blocking findings. Browser scenarios have not been run.
- **Next** — Rerun integration and chaos on the final head. Run browser scenarios B1–B8 once Chrome is connected. The owner implements `label_stage`. Then scrum verification and a merge to test.

## 2026-12-24 · S19.1 kickoff, finishing-week plan and browser scenarios

- **Change** — Committed the Sprint 19 diagnostic contract and first span hooks (`app/core/diagnostics.py`, graph, provider client, case-question route, decision fallback) on `feature/S19-tracing`. Fixed an indentation error in the graph's policy span. Added Sprint 20 and 21 drafts, the AI-quality visibility research, and ten browser scenarios in `docs/testing/browser-scenarios.md`. Started four parallel lanes: contract hardening (S19.1a), requests and model calls (S19.1b), approval and payment (S19.1c), and the synthetic report (S19.1d).
- **Why** — The owner approved a finishing week. Sprints 19–21 run from 25 to 30 December, and the v3 release follows on 31 December. All database-backed checks use the single Neon test database, serialized, to avoid confusion between targets.
- **Verification** — The unit suite passed on the work in progress: 1006 passed, 1 expected refund-limit skip. Ruff found no issues in `app`. Diagnostics stay off unless a test installs a collector. No integration, browser or evaluation run has been made yet for Sprint 19.
- **Next** — Merge the lanes one at a time. Run safety review on the approval and payment paths. Run unit, integration, isolation, chaos, evaluation, web and docs checks, plus browser scenarios B1–B8. Then tick stories through scrum verification. The owner writes `label_stage` in the report as a learning task.

## 2026-12-21 · S19.1 planning and Sprint 18 review

- **Change** — Added five proposed tracing stories and documented the request, resume, payment and evaluation boundaries. No runtime change.
- **Why** — Distinguish an approval wait from a provider timeout or verification mismatch while keeping customer and policy content private.
- **Verification** — Checked Sprint 18 closure at 55c1882 and reviewed the proposal with business, engineering, safety and scrum agents. Sprint 18 remains at 26/26. Sprint 19 is proposed at 0/26. The documentation check, seven developer documentation tests and nine web handbook tests passed. No browser walkthrough or runtime evaluation was needed for planning.
- **Next** — Start with the trace contract. Track human ratings and the missing multi-brand fixture separately. No real trace storage or live evaluation is enabled.

## 2026-12-21 · S18.1a–e Offline answer checks

- **Change** — Added a synthetic case runner, payment and policy checks, two-reviewer scorecards, comparisons and a repeated CI run.
- **Why** — A customer who chose a refund needs an accurate status. A single false confirmation or disclosure should stop release even when other answers pass.
- **Verification** — At 63c0329 both runs matched across 33 cases and 396 variants. Unit tests passed 1,005, web tests 329 and isolated Neon checks 115. One unit and one scope test were skipped. Build, lint, docs, safety review, visible browser replay and test CI passed. See Sprint 18 for the limitations.
- **Next** — Plan Sprint 19 tracing. Human ratings remain open. Live retrieval, model comparisons and production outcomes remain outside this run.

## 2026-12-21 · S18.1 planning and Sprint 17 closure review

- **Change** — Reconciled Sprint 17 with the shipped refund journey. Added five proposed offline evaluation stories to the roadmap, sprint plan and tracker. No runtime change.
- **Why** — Owners need a way to spot unsafe or less helpful answers before releasing a change. The approved rubric supports planning without model spend.
- **Verification** — Reviewed Sprint 17 evidence, both CI results at c184268, the offline report and the rubric with the scrum-master, business analyst and eval-runner. `make docs-check`, nine developer handbook tests and an offline tracker check passed. Sprint 17 remains current at 26/26. Sprint 18 is proposed at 0/26. The servers remain stopped at the owner's request. No live browser walkthrough or evaluation run in this planning session.
- **Next** — Start with S18.1a when implementation begins. Arrange independent human review separately. Any live evaluation requires an isolated target and a budget decision.

## 2026-12-21 · S17.1f follow-up · Customer notifications and refund links

- **Change** — Share the latest update per case between the customer bell and order pages. Link each update to its case. Read state stays in this browser. No migration or external notifications.
- **Why** — A completed order gave the customer no direct way to find a confirmed refund.
- **Verification** — The visible browser walkthrough passed for a new report, staff offer, customer choice, independent approval, processing and verified mock refund. Tested direct links, read state, account isolation, phone layout, handbook search and tracker. Initial checks passed with 947 Python unit tests, 329 web tests, six isolated Neon scenarios and one expected skip. Safety review passed.
- **Next** — Aligned confirmation time with history and corrected the staff-offered refund wording after the walkthrough. The repeat browser check matched the confirmation time across all four views. Use isolated integration tests for the already answered offer. Cross-device read state and external alerts remain outside this change.

## 2026-12-21 · S17.1f follow-up · Case history by role

- **Change** — Show the recorded offer and selection in case history. Give staff the earlier proposal and history on the review screen, with a separate link to the conversation.
- **Why** — The latest proposal alone left the customer unsure the choice was saved and the reviewer unable to compare it with the offer.
- **Verification** — 58 backend and 84 UI tests passed. The visible Codex browser showed the saved choice for all three roles, staff-only proposal history, correct approval permissions, conversation navigation and the developer guide and progress display. Safety review caught an expiry after rejection. Both audiences now have regression tests. Build and lint passed.
- **Gap and next step** — After owner approval, the customer saw approval and refund confirmation in My cases and case history. A separate dashboard alert was absent. Review notification discoverability. No destructive integration suite ran against the shared demo.

## 2026-12-21 · S17.1f follow-up · Customer choice handoff

- **Change** — Show the chosen remedy, assignment and independent review requirement across staff screens. Clarify the link to case history and provide a route back to the current proposal.
- **Why** — The previous queue label hid the selected amount and the proposer discovered the approval restriction only after attempting to decide.
- **Verification** — 83 targeted web tests passed. Browser checks covered the offering staff member, an eligible manager, the customer and mobile navigation. Checked the existing pending case through the Neon API without taking a decision.
- **Next** — Run the added database assertions on an isolated Neon test target before promotion. Leave the demo decision to the owner.

## 2026-12-21 · S17.1a–f · Case questions and HQ reviews

- **Change** — Added the case question endpoint, role-specific panel, deterministic multilingual responses and a separate HQ inbox. Updated the four role guides, workflow and RAG notes, API reference and scenario report.
- **Why** — A customer needs the verified outcome and next step. Staff need the applicable rule, scope and approval constraints. Asking a question must never authorize compensation.
- **Verification** — On `test`, exercised two imported short orders from customer report to franchise approval or kitchen rejection, customer follow-up and HQ acknowledgement with mock payments. Withdrawal removed both citations while preserving the outcomes. Lint, documentation checks, production build and [test CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50663902935) passed. See `docs/sprints/sprint-17.md` for counts and skips.
- **Next** — Keep human language calibration separate from deterministic checks. No live provider evaluation, shared database changes or PDF deletion.

## 2026-12-20 · S17.1 · Case answer planning

- **Change** — Split the proposed case assistant into six open stories worth 26 points. See `docs/sprints/sprint-17.md`, Sprint progress and the RAG guide. Customer and staff screens still work as before.
- **Why** — Start with access and shared evidence. Staff and customers need different explanations of the same verified facts.
- **Verification** — The product review checked the existing case screens and approved scenario matrix. On `test`, 867 unit tests passed with one inapplicable check. All 299 web tests, lint, docs checks, production build and CI passed. Desktop and mobile browser checks covered the tracker, search, RAG plan and work log. No database, live provider or answer workflow was exercised.
- **Next** — Start S17.1d after planning. The planned answer flows and quality checks remain open.

## 2026-12-20 · S16.3 and S16.4 · PDF lifecycle and recovery

- **Change** — Added schema 0040, HQ retention and hold controls, explicit PDF replacement, daily retirement, a read-only operator preview and an isolated recovery rehearsal. Between sprints the handbook shows the last verified total.
- **Why** — Prevent outdated material from returning through old links, stale decisions, delayed cleanup or a restore. Preserve verified financial outcomes without sending a second payment.
- **Verification** — The Neon test migration preserved counts and isolation. Browser checks covered separate tenant delays, hold and release, a replacement, frozen deadlines, restricted roles and phone layout. An initial physical recovery rehearsal passed five checks and verified cleanup of all temporary databases.
- **Acceptance** — On `test`, `8902757` passed CI, safety review, 867 unit tests, 2,040 database-backed checks, 298 web tests and the production build. Seventeen checks skipped. Five recovery checks passed again with no temporary databases left. The Neon test preview flagged eight legacy records for review because their cleanup dates were unknown.
- **Rollout** — Upgraded the Neon demo from 0039 to 0040. Row counts and forced tenant isolation held. Both businesses showed seven days and zero items due or awaiting review.
- **Next** — Keep deletion disabled on shared data. Before activation, protect new cases from falling back to broader rules after purge, verify backup expiry and obtain separate approval. The rehearsal used synthetic PostgreSQL copies. Live Neon restore and provider calls remain untested.

## 2026-12-20 · S16.2b · Verification complete on test

- **Change** — Verified the case policy and workflow changes through `53b988b`. The tracker shows four of six Sprint 16 stories complete, worth 23 of 31 points.
- **Why** — Withdrawal must stop stale work without erasing a confirmed customer outcome.
- **Verification** — Lint, generated references, docs checks, build and CI passed. Unit tests passed 851 with one skip. All 291 web tests passed. The full database run passed 2,022 with 16 skips and two voucher failures. Both passed after the fix in a focused rerun with 257 passes and two skips. Browser tests covered two businesses, HQ and manager scope, customer isolation, mobile layout, policy withdrawal and confirmed simulated vouchers. See `docs/sprints/sprint-16.md` for the run breakdown.
- **Next** — S16.3 covers retention settings and preview. No live model evaluation, real payments or demo content changes were part of this release.

## 2026-12-20 · S16.2b · Keep voucher eligibility checks on first send

- **Change** — Restored `evaluate_proposal` for new vouchers in `voucher_executor.py`. Existing execution keys can still be looked up after withdrawal.
- **Why** — Two regression tests exposed that separating provider lookup had also bypassed the shared validator and fair-use audit checks on first send.
- **Verification** — Both refusal tests now pass. The safety reviewer cleared the change. The preceding HQ and staff-page update passed 187 focused checks with two configuration skips. Browser checks confirmed the staff page reference, exact customer excerpt and withdrawal.
- **Next** — Complete voucher and recovery regression checks before promotion.

## 2026-12-20 · S16.2b · Route policy escalations to HQ

- **Change** — Added a policy review flag to graph and execution escalations. The case owner subscriber can hand a previously assigned case to HQ. Staff see the page of an approved passage.
- **Why** — An existing outlet assignment could keep a stale case out of the HQ queue. The page helps staff check the exact source without copying customer text into the staff card.
- **Verification** — Initial test-branch CI passed on `ac1c967`. Neon test runs passed 36 checks and six additional cases. Local checks confirmed both paused workflows reached HQ.
- **Next** — Finish regression checks and verify the updated staff view.

## 2026-12-20 · S16.2b · Recheck case policy and approval authority

- **Change** — Upgraded the demo from 0037 to 0039. Added scoped PDF evidence in `app/rag/case_policy.py`, case detail, HQ rule selection and rechecks in the graph, approval and execution paths.
- **Why** — Customers need an approved explanation tied to their own order. Staff need changed evidence to stop stale actions while preserving provider-confirmed results.
- **Verification** — Demo counts stayed unchanged across migration. Verified forced tenant isolation and an empty unscoped application read. No demo seed or refresh. The focused database run passed 73 checks including paused withdrawals. Browser checks covered both businesses, role separation, denial, withdrawal, handbook search and phone layouts. Fixed the case grid overflow and verified at 360 and 390 pixels. Full regression checks are in progress.
- **Next** — Complete regression and CI checks before promotion. Retention and recovery remain separate stories.

## 2026-12-19 · S16.1b · HQ publication review

- **Change** — Added migration 0039, HQ page review, category and original-file confirmation, optional approval of one exact passage, and serialized publication and withdrawal.
- **Why** — A business owner needs to know which content, audience and effective dates the approval covers. Existing publications stay staff-only.
- **Verification** — [Test CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50509841159) passed at `2655dc5`. Test database migrated with forced RLS intact. Safety re-review, lint, generated references and 263 distinct database checks passed, including 16 retried after a connection closed during fixture setup. Compared extracted text and file hashes with both demo originals, checked both publication modes, scoped staff, customers and withdrawal. See the Sprint 16 record for details.
- **Rollout** — Only the test database was migrated during verification. Upgrade the demo through Alembic to 0039 before running this API against it. No seed or refresh is required for this schema change.
- **Next** — Keep PDF evidence out of customer answers until S16.2b validates current authority and scope.

## 2026-12-19 · Developer handbook

- **Change** — Added local web documentation, searchable reference pages, a backlog tracker and commit history. This is development tooling with no Sprint 16 points.
- **Why** — Developers can trace an order and its evidence without opening a tenant session. The API keeps its own interactive docs.
- **Verification** — Generated and checked 99 OpenAPI operations and 46 ORM tables. Opened every guide in the browser, searched for `query_embed`, reloaded the linked section at phone width, checked the Sprint 16 totals and expanded Git history. The production build excluded the handbook. See CI on the change for automated checks.
- **Next** — Update this log alongside each implementation. Keep operational events, conversation text, secrets and customer data out of it.

## 2026-12-19 · S16.1a · Complete PDF indexing

- **Change** — `dd73501` checks every page, token budget and vector before accepting an upload. `0b8e88e` keeps the policy display in sync with publication.
- **Why** — An apparently successful upload with skipped text can leave out the clause that matters to a customer.
- **Verification** — Both demo business types passed the ingestion and visibility checks. The real embedding check exercised five pages and 19 vectors. See `docs/sprints/sprint-16.md` and [test CI](https://github.com/anurag-singh2001/ResolveDesk/actions/runs/50464460731).
- **Next** — S16.1b will bind publication and review to the policy version. Today's uploaded text remains outside case retrieval.

## 2026-12-19 · S16.2a · Case and approval access

- **Change** — `766d57d` checks access to case and approval surfaces and withholds unapproved PDF evidence. Verified outcomes remain visible to authorized users.
- **Why** — A model's selected references cannot establish that its explanation used only approved text.
- **Verification** — Tested both business shapes, including restricted staff and customer visibility, then recorded acceptance on `test` at `162afa5`. See `docs/sprints/sprint-16.md`.
- **Next** — S16.2b will check current authority and revocation when retrieval or a paused workflow resumes.

## 2026-12-18 · Sprint 15 · Design acceptance

- **Decision** — The owner accepted the reviewed PDF design and demo retention settings. Withdrawal should stop use immediately. The proposed cleanup interval is seven days, adjustable by HQ from one to thirty days. Drafts retire after thirty days.
- **Evidence** — See `docs/DECISIONS.md` and `docs/sprints/sprint-15-retention.md` for review and recovery assumptions.
- **Remaining** — Approval covered design. Cleanup automation and an isolated recovery rehearsal remain open under S16.3 and S16.4.

## 2026-12-26 · Sprint 23 full batch run and the platform view list

- **Change** — `tests/isolation/test_platform_admin.py`: the downgrade and upgrade rights check now lists `platform_channel_requests_v` (S23.C2) among the views the platform role may read.
- **Verification** — full batch run on `08d5610`: 5,051 passed and 1 failed (this check), first try. After the change, `test_home_api.py` and `test_platform_admin.py` gave 71 passed.
- **Next** — merge `feature/S23-integ` into `test` and check CI.

## 2026-12-26 · Sprint 23 first DB run and the approval deadline fix

- Changed: `app/api/routes_home.py` judges an approval's decision deadline in real time, like the queue. The first DB run of the home tests showed a fresh approval as overdue when the dev clock was moved to the next morning.
- Verification: migration 0041 applied to the test database by the test setup; Sprint 23 DB tests 68 passed, 1 skipped (a tenant without a franchisee owner) before the fix, with the 2 deadline failures; after the fix `tests/integration/test_home_api.py` 23 passed.
- Next: browser check B12 (Channels) on the demo database after `make migrate` and a pack reload, the full batch run on the Sprint 23 head, then merge to `test`.

## 2026-12-26 · Sprint 23 safety review of the fix commits

- Result: nothing blocks merging to `test`; no critical, high or medium finding.
- Changed: "Fix this week" judges its window in real time (low finding 2), with a unit test.
- Open for the owner: ONDC is refused for refunds only through the pack default `aggregator_order_sources`; the code floor still names only Swiggy and Zomato, so a tenant override that leaves out ONDC would make ONDC orders refundable. Either add ONDC to the floor (one more channel name in code, like the existing two) or keep it pack-only.
- Left as is: the request day and the home week follow the dev clock only in dev/test; the home DB test helper can leave rows behind if a seed step fails part-way.
