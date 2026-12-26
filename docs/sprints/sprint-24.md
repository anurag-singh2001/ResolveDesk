# Sprint 24 · Simulated delivery-partner webhooks

**Owner ask, 26 December 2026 · two lanes: A (backend) and B (web panel and terminal script)**

Owner: "we can't have proper integration right now... simulate it, make some webhooks, experiment and show the client we are capable of doing it."

Goal: a client demo showing that ResolveDesk can take live order events from delivery partners (Swiggy-, Zomato-, ONDC-style) safely:
- signed requests;
- replay protection;
- duplicate events ignored;
- every event logged;
- orders appearing in the product.

Everything is **simulated** and labelled so. Nothing calls or claims a real partner, and the Channels page never says "Connected".

## Shared contract (both lanes build to this; do not change it without telling the coordinator)

### Receiver (lane A)

`POST /webhooks/partners/{source_key}` takes no user login. Headers:
- `X-RD-Endpoint`: opaque endpoint id (uuid).
- `X-RD-Timestamp`: unix seconds.
- `X-RD-Signature`: `sha256=` + hex HMAC-SHA256(secret, f"{timestamp}.{raw_body}").

Rules:
- **Signing secret:** never stored. Derived as HMAC-SHA256(server JWT secret, "partner-sim:" + endpoint_id). It exists only when `APP_ENV` is dev or test. In any other env the route returns 404.
- **Uniform rejection (401):** a missing or bad signature, an unknown endpoint, an endpoint whose `source_key` differs from the path, and a timestamp skew over 300 s all return the same 401 body `{"status":"rejected"}`, with no detail.
- **Rejection log:** rejections for a known endpoint are logged with a reason code (`bad_signature`, `stale_timestamp`, `source_mismatch`). Unknown endpoints are not logged.
- **Body limits:** max 32 KB. Strict JSON schema (extra fields forbidden). Money as integer paise.
- **Event shape:**
  `{"event_id": str(1..80), "type": "order.placed"|"order.delivered"|"order.cancelled"|"complaint.raised", "occurred_at": iso8601, "order": {...}}`
  - `order.placed`: `order.ref`, `customer_ref`, `items[{sku,name,qty,unit_paise}]`, `total_paise`, `promised_at`.
  - `order.delivered`: `order.ref`, `delivered_at`.
  - `order.cancelled`: `order.ref`, `reason`.
  - `complaint.raised`: `order.ref`, `category`, `text` (≤500 chars; stored redacted/truncated; never shown to customers).
- **Results** (all 200): `{"status":"applied"|"duplicate"|"ignored","reason"?:str}`.
  - Duplicate `(endpoint, event_id)` gives `duplicate`, with no change.
  - An unknown customer_ref, an unknown order for follow-up events, or an out-of-order event gives `ignored` with a reason.
- **Writes:**
  - One short DB transaction per event. No network calls. The tenant is set from the endpoint row, never from the body.
  - `order.placed` creates the canonical transaction, line items, payment (collected by the partner) and fulfilment, with `source = source_key`, at the endpoint's location. Existing lateness rules then apply.
  - `complaint.raised` records the event only. It never proposes or executes a refund (the partner app handles refunds).
- **Source check:** `source_key` must be a channel catalogue card of kind `delivery_app` that is in `aggregator_order_sources`, so a customer case on these orders is refused a refund ("handled in the partner app"). Otherwise 404.
- **Audit:** an audit event for each applied event.

### Admin and simulator API (lane A; dev/test only, else 404; HQ owner of the tenant)

- `GET /admin/partner-endpoints` returns `[{endpoint_id, source_key, label, location_name, secret}]`. The secret is returned only in dev/test.
- `GET /admin/partner-events?limit=20` returns the newest first: `[{received_at, source_key, type, event_id, order_ref, status, reason}]`, from the tenant's own events.
- `POST /admin/partner-sim/send` takes `{source_key, scenario: "new_order"|"late_delivery"|"on_time_delivery"|"cancel"|"complaint"|"replay_last"|"bad_signature"}`.
  - The server builds a realistic synthetic event (a demo customer of the tenant, its catalogue items, paise totals) and signs it.
  - The event goes through **the same receiver function** in-process (raw bytes plus headers; no HTTP self-call).
  - It returns `{sent: {...event summary}, result: {status, reason?}, http_status}`.
  - `replay_last` resends the previous event unchanged and should come back `duplicate`. `bad_signature` should come back 401 `rejected`.

### Data (lane A, migration 0042; do not apply to any shared database)

- `partner_endpoints`: id uuid pk, tenant_id, source_key, location_id, label, created_at, disabled_at. RLS enabled and forced. The app role gets SELECT only.
  - The receiver must find the tenant before one is set, so use a narrow SECURITY DEFINER function `partner_endpoint_lookup(endpoint uuid)`. It returns tenant_id, source_key, location_id, disabled, and nothing else. EXECUTE is granted to the app role.
- `partner_events`: tenant_id, endpoint_id, event_id, type, status, reason, order_ref, received_at, summary jsonb (redacted: no names or phones, complaint text truncated). Unique (tenant_id, endpoint_id, event_id) for applied, ignored and duplicate events. Rejections use a separate nullable path, so a rejected event_id can't block a later valid one. RLS forced. App role: SELECT/INSERT only.
- Additive, idempotent dev seed `scripts/seed_partner_endpoints.py`: one endpoint per tenant per delivery_app catalogue source, at a location the tenant has.

### Channels honesty (lane B, web; lane A, backend status)

- New channel status `simulated` ("Simulated"). It appears when the tenant has an enabled endpoint for that card and at least one applied event in the last 24 h.
- Card text: "Receiving simulated events from a test endpoint. Not a live connection."
- `check_honest` must still make "Connected" impossible without a real connector.

### Demo panel (lane B)

- **Placement:** in Demo controls (dev only, HQ owner), add a "Partner webhooks (simulated)" card.
- **Controls:** a source picker (from partner-endpoints) and scenario buttons.
- **Result:** shows the result of each send, including signature verified, duplicate and rejected.
- **Live log:** the last 20 events, refreshed after each send and on a Refresh button.
- **Order link:** where the order exists, a link to it in the orders view.
- **Layout:** 390 px, light and dark.
- **Script:** `scripts/simulate_partner.py`, so the demo can also run from a terminal. It logs in as a demo HQ user against a local API, reads the endpoints and secret, then signs and POSTs scenarios to `/webhooks/partners/{source}` over HTTP. It prints the result per scenario and runs `--scenario all` as a scripted story: new order, late delivery, complaint, replay (duplicate), bad signature (rejected).

## Done-when

- Unit tests (both tenants, no tenant names) cover signing, skew, schema, scenario builders and the status rule.
- Integration and isolation DB tests are written (run only when the coordinator says the shared test DB is free). They cover:
  - an applied order appearing in the tenant's orders;
  - a duplicate making no change;
  - a bad signature getting 401;
  - another tenant's endpoint being unable to touch this tenant's data;
  - a case on a webhook order being refused a refund as partner-handled.
- Web tests pass.
- Docs are updated: developer handbook (api, operations, the integration story), owner guide (what "Simulated" means), a DECISIONS entry, the work-log and a demo run-sheet step.
- Safety review is clean.

## Contract clarifications made during the build

- `POST /admin/partner-sim/send` always answers 200 for a send; the receiver's status is in `http_status` (a 401 inside the body never signs the web user out). It answers 404 when the tenant has no enabled endpoint for the source, and 409 for `replay_last` before anything was sent in this API process, or when the endpoint's location has no demo customer or catalogue item.
- `GET /admin/partner-events` rows carry an extra optional `order_id`: the order with that `source` and `order_ref` in the caller's tenant, or null.
- Duplicates are logged as their own rows. The unique event key is a partial index over `applied` and `ignored` rows only. Rejected and invalid rows keep `event_id` NULL.
- A body that is signed correctly but fails the schema returns 422 `{"status":"invalid","reason":"schema"}` and is logged as `invalid`. A body over 32 KB returns 413 `{"status":"rejected"}`.
- A partner order may mix brands that its kitchen serves. The transaction takes the first item's brand, and every item's brand must be served at the endpoint's location (otherwise `ignored`, `brand_not_at_location`).
- `replay_last` re-signs the previous body with a fresh timestamp, as a partner retry would, so it comes back `duplicate` and not `stale_timestamp`.

## Evidence · lane A (backend, branch feature/S24-sim-api)

| Check | Result |
| --- | --- |
| Unit: `tests/unit/test_partner_webhooks.py`, `tests/unit/test_migration_partner_webhooks.py` | 39 passed, both tenants, no tenant names |
| Full unit suite (`APP_ENV=test uv run pytest tests/unit -q`) | 2831 passed, 5 skipped, 10 xfailed |
| `uv run ruff check .`, `ruff format --check app tests mocks migrations scripts` | clean |
| `make docs`, `make docs-check` | regenerated `api.md` and `schema.md`; check passes |
| Integration `tests/integration/test_partner_webhooks_api.py` | written, **not run** (shared test DB busy; 0042 not applied) |
| Isolation `tests/isolation/test_partner_webhooks_scope.py` and partner rows in the isolation seed | written, **not run** |
| Migration 0042 applied | **no**, on no database |
| Safety review (merged branch) | no blocker; findings 1 to 11 fixed on `feature/S24-integ` (see below) |

## Evidence · safety review fixes (branch feature/S24-integ, 26 December 2026)

| Check | Result |
| --- | --- |
| `tests/unit/test_partner_webhooks_hardening.py` (follow-up scope and lock, rejection and duplicate caps, log failure still 401, integrity-error mapping, partner-collected refund rule for both tenants, control characters, phone redaction, chunked body over 32 KB) | 33 passed in 0.53s |
| Full unit suite | 2880 passed, 5 skipped, 10 xfailed |
| ruff check and format, `make docs`, docs check | clean |
| Web: `tsc --noEmit`, vitest (rejected and invalid rows hide the empty event part) | clean; 49 files, 443 tests passed |
| DB tests: concurrent duplicate, concurrent delivered vs cancelled, seeded and other-location orders untouched, every webhook source (ondc included), case on a webhook order refused a refund through `POST /cases`, isolation `unknown_customer` with a this-tenant-only customer and an item valid in the other tenant | written, **not run** |

## Evidence · demo database and browser walkthrough B13 (26 December 2026)

The Sprint 23 full run held the shared test DB, so the DB tests above are still not run. The demo DB is separate and was used for this.

| Check | Result |
| --- | --- |
| Migration 0042 on the demo DB (`alembic upgrade head` from this branch) | 0041 → 0042 applied |
| `scripts.seed_partner_endpoints` on the demo DB | 3 endpoints per tenant (zomato, swiggy, ondc), 0 already present |
| `scripts.simulate_partner --scenario all`, both tenants | new order, late delivery and complaint applied; replay duplicate; bad signature rejected (401); "All steps answered as expected" |
| B13 demo card (HQ owner, Demo controls, Zomato source) | new order, late delivery, complaint applied; send-again duplicate; bad signature rejected; cancel after on-time delivery ignored with the new hint (below) |
| B13 "View order" panel | brand, kitchen, rupee amount, promised and delivered times, "Refunds for this order stay in the partner app." |
| B13 Channels | Zomato and ONDC read "Simulated" (events in the last 24 h), Swiggy "Demo data"; no card reads "Connected" |
| B13 390 px, light and dark (`/channels`, `/demo`) | no horizontal overflow |
| Recording | `s24_b13_partner_webhooks_demo.gif` (browser downloads) |

**Found and fixed in B13.** Cancel and on-time delivery act on the endpoint's newest *open* order. After a late delivery there is none, and the panel only said "Event ignored: unknown order", which reads like a fault in a client demo. The send result now says "no open order from this partner to update. Send a New order first." The receiver's answer and the event log still say `unknown_order`. Test: `web/src/pages/PartnerWebhooksCard.test.tsx`.

## Evidence · DB tests on the combined head (26 December 2026, after Sprint 23 reached `test`)

| Check | Result |
| --- | --- |
| `tests/integration/test_partner_webhooks_api.py`, first run (applies 0042 to the test DB) | 25 passed, 1 skipped, **2 failed**: `test_concurrent_copies_of_one_event_apply_once`, both tenants |
| Cause | the losing copies tripped `uq_transactions_source_ref`, were logged as `ignored/conflict`, and that row hit `uq_partner_events_event` (the winner's `applied` row has the same event id): unhandled IntegrityError |
| Fix (`app/engine/partner_inbox.py`) | after an order-ref conflict, a now-known event id answers `duplicate`. The conflict log runs in a savepoint, where an event-key hit maps to `duplicate`. Duplicate logging takes a transaction advisory lock per (endpoint, event id), so the cap of 3 holds when copies arrive together (safety review, medium) |
| Unit tests | 4 new in `tests/unit/test_partner_webhooks_hardening.py`; partner unit files 70 passed |
| Integration rerun on the fix | 27 passed, 1 skipped (needs a multi-location tenant); concurrency tests repeated twice more, 4 passed each |
| Isolation, all (`-m isolation`) | 432 passed, 3 skipped, 0 failed |
| Safety review of the fix | no blocker; the medium (cap not atomic) and the low (missing re-raise case) are fixed |

## Evidence · browser check before merging `test` to `main` (26 December 2026)

API restarted on `97e5a11` (the `test` head, Sprints 23 and 24) against the demo DB; web on the same code.

| Role | Checked | Result |
| --- | --- | --- |
| HQ owner, cloud kitchen | Home (per-brand rows, "Demo data"), Cases to handle, Channels, partner panel new order then send again | pass: applied then duplicate; Zomato and ONDC "Simulated", nothing "Connected" |
| HQ owner, coffee chain | Home (the waiting ₹230 refund decision flagged past target), Channels | pass: ONDC "Simulated", POS "Demo data", Google reviews "Available on request" |
| Franchisee owner | Home, menu | pass: only their outlets (the HQ-owned outlet's refund is not shown) |
| Location manager | landing page, `/home`, `/channels` | pass: lands on the queue; Home and Channels say "Page not found" |
| Customer | My orders, `/channels` | pass: orders with partner badges; Channels says "Page not found" |
| Console | errors | none |

Recording: `release_v4_precheck_roles.gif` (browser downloads). The home page took about 5 s to load on the demo DB.

## Demo run-sheet step (backend)

1. Apply migration 0042 to the demo database, then run `make partner-endpoints`.
2. Sign in as the HQ owner. Under Demo controls, open "Partner webhooks (simulated)" and send new order, then late delivery, complaint, replay and bad signature. The results should read applied, applied, applied, duplicate and rejected (401).
3. Open the order from the log, then open Channels. The delivery-app card reads "Simulated", never "Connected".
