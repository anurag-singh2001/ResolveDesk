# ResolveDesk v4 release notes

Draft for `docs/releases/v4.md`. Covers Sprints 23 and 24. Dated 26 December 2026. Released to `main` as 0ab4af0.

## What is new for owners

**HQ home**

- HQ and franchisee owners land on one page that answers "what needs me today?": approvals, open signals and privacy requests near their target date, most urgent first.
- Yesterday's orders, late orders, complaints and refunds, by outlet or brand. Comparisons say "too few to judge" on small numbers; the actual counts always show.
- Money lost in rupees, and one thing to fix this week. Delivery-app deductions say "No payout data yet".
- A franchisee sees only their own outlets, totals included. Location managers still land on their queue.

**Channels**

- One card for each system a business may use, with what ResolveDesk could read and do there, and an honest status. Demo data is never shown as "Connected".
- HQ can send a "We use this" request. It is saved for the ResolveDesk team; nothing is sent to any outside company and no password is asked for.

**Simulated delivery-partner events**

- Demo controls can play a delivery app sending orders: new order, late delivery, complaint, a repeat and a forged message.
- The channel card then says "Simulated", never "Connected". This is a test endpoint, not a real partner.
- Refunds for orders collected by a delivery app stay in the partner app. ResolveDesk does not refund them.

## For developers

- Migrations: `0041_channel_requests` and `0042` (`partner_endpoints`, `partner_events`, `partner_endpoint_lookup`).
- New routes: `GET /home`, `GET /channels`, `POST /channels/{key}/requests`, `GET /platform/channel-requests`, `POST /webhooks/partners/{source_key}`, and, in dev and test only, `GET /admin/partner-endpoints`, `GET /admin/partner-events` and `POST /admin/partner-sim/send`.
- New tools: `scripts/simulate_partner.py` (`--scenario all`) and `make partner-endpoints`.
- New pack settings: `home_group_by`, `privacy_due_soon_days`, `channels_hidden`.

## Upgrade notes

- Run `make migrate` (in a development setup it also reloads the business settings), then `make partner-endpoints` if you want the webhook demo.
- Never run `make seed` on the demo database.

## Verification

| Check | Result |
| --- | --- |
| Full batch run, Sprint 23 head | 5,051 passed, 1 failed (a test list missing the new view; fixed, 71 passed on recheck) |
| Sprint 24 integration | 27 passed, 1 skipped |
| Sprint 24 isolation | 432 passed, 3 skipped |
| Unit tests on 0ab4af0 | 2,884 passed, 5 skipped, 10 expected failures (the `label_stage` exercise) |
| Safety reviews | No blocker; findings fixed |
| Browser | B11 (home), B12 (channels), B13 (partner webhooks) and a role check before the merge; 390 px light and dark |
| Continuous integration | Green on `main` at 0ab4af0 |

## Known limits

- Partner events are a simulation. There is no real Swiggy, Zomato, ONDC, payment, POS or messaging integration.
- The home page takes about 5 seconds to load on the demo database.
- Steps 2 to 4 of the HQ module spec are not planned.
- Privacy wording and retention are not checked by a lawyer. Hindi wording awaits native review.
- One unit test failed once in a full unit run and could not be reproduced.
