# Sprint 23 · HQ home and Channels (HQ modules, step 1)

**Status: done, released to main (0ab4af0) on 26 December 2026 · 27 of 28 SP verified (S23.H5 open) · approved by the owner on 25 December 2026**

**Goal** — Give the HQ and franchisee owners one page that answers "what needs me today?", and a Channels page that says honestly which systems ResolveDesk can work with. Demo data only; no real integration.

Source: [HQ module specs](../research/resolvedesk-hq-module-specs.md) (written without the code) and the 25 December spec-versus-code comparison. Steps 2–4 of that spec are not planned yet.

## Owner decisions (25 December 2026)

- All eight stories approved. Build starts only after v3 is released.
- The HQ home is the landing page for `hq_owner` and `franchisee_owner`. Location managers keep the queue as their landing page.
- "We use this" channel requests are saved and shown only to the platform owner. Nothing is sent externally.
- H2 always shows yesterday's actual counts. "Too few to judge" applies only to the comparison with the usual level and to percentages, so a small outlet never sees an empty page.
- C1 never shows "Ready to set up" while the connector is only a mock. It shows "Available on request" instead.
- Where the spec conflicts with recorded decisions, the decisions win: two approvers (one of them HQ) for every campaign, the agenda list instead of a month grid on the campaign calendar, and no legal time limits shown in the UI.

## Stories

| ID | Story | SP | Database change |
|---|---|---|---|
| S23.H1 | `GET /home` "Needs you now": approvals waiting (oldest and soonest-expiring first), open signals nobody has picked up, privacy requests within N days of their target date (setting). Ranked in code; a switched-off module drops its items; scope from the token. | 5 | None |
| S23.H2 | "Yesterday" per outlet, or per brand where the setting `home_group_by` says so (kitchen pack default `brand`): orders, late orders, complaints, refunds. Actual counts always shown; the comparison with the median of the same weekday over the last 4 weeks, and any percentage, shows "too few to judge" below 30. Channel filter by order source. Tenant time zone. | 5 | None |
| S23.H3 | "Money lost" (confirmed refunds and issued vouchers, integer paise; delivery-app deductions shown as "No payout data yet", never ₹0) and "Fix this week" (top open signal with its existing evidence and link, or "nothing to fix this week"). | 3 | None |
| S23.H4 | Web HQ home: landing page for HQ and franchisee owners, four sections, each item opens the exact case, approval, signal or request; quiet-day text; "Demo data" label; 390 px; light and dark. | 5 | None |
| S23.C1 | Channel catalogue in the vertical packs (reads, can do, cannot do, what the business provides, platform approval needed). Status from code: Demo data (only mock or seeded orders), Needs approval (config), Available on request (mock connector), Connected only for a connector marked real with a last-received time (none exists). | 3 | None |
| S23.C2 | "We use this" request: HQ only; channel key must be in the catalogue; contact name, email or phone, note; schema forbids extra fields (no password or token); audited with personal details redacted; visible only to the platform owner; nothing sent. | 3 | Yes: `channel_requests` (tenant_id, forced RLS; platform read path) |
| S23.C3 | Channels web page: cards, status badges, "refunds and complaints stay in the partner app" on delivery-app cards, request form for HQ, no password input, 390 px. | 3 | None |
| S23.H5 | Handbook and role guides, work-log, `make docs-check`, browser walkthrough (B11 home, B12 channels) with GIFs, safety review. | 1 | None |

## Tests (every test for both businesses through the `tenant` fixture; none names a business)

- Unit: urgency ranking; weekday-median baseline; counts shown while comparisons say "too few to judge"; channel status from evidence; "Connected" impossible for a mock connector and in demo; "Available on request" for a mock connector; extra and password fields rejected.
- Integration: each home section against seeded data; a quiet day returns empty sections and no invented work; growth off hides its items; per-brand or per-outlet grouping from settings; totals equal the database sums.
- Isolation: a franchisee sees only their own outlets, totals included; another business's records and channel requests are 404; a location manager cannot open the home; only HQ creates a channel request; only the platform owner reads them.
- Web: each item links to the exact record; quiet-day text; no `input[type=password]`; no "Connected" badge on demo data; 390 px.

## Status

Done. v3 was released first, then Sprint 23 reached `test` and, with Sprint 24, `main` (0ab4af0) on 26 December 2026. The lane notes below are the history as written at the time.

### Evidence: S23.H1–H4 (branch `feature/S23-home`)

- Built: `GET /home` (`app/api/routes_home.py`, rules in `app/core/home.py`), pack settings `home_group_by` and `privacy_due_soon_days`, web `/home` (`web/src/pages/HomePage.tsx`) as the owners' landing page, deep links `/growth#signal-<id>` and `/privacy-requests#request-<id>`.
- Run (after the safety-review fixes): unit suite 2635 passed, 5 skipped, 10 xfailed (31 in `tests/unit/test_home_rules.py`); web 46 files, 418 tests; `tsc --noEmit` clean; ruff clean.
- Written, not run (the shared test database is reserved for v3): `tests/integration/test_home_api.py` (12) and `tests/isolation/test_home_scope.py` (3), 29 cases across both tenants, seeding real rows through `tests/integration/home_seed.py`.
- Safety review: no blocker; its medium and low findings are fixed (see the work log).
- Still open before the stories close: run those DB tests, reseed packs so the new settings load, the H5 browser walkthrough (B11) at 390 px in light and dark, and the safety review.

### Evidence: full batch run on the merged head (26 December 2026)

- `scripts/run_test_batches.py --fresh` on `08d5610` (S23-home, S23-channels and `test` merged): 21 batches, 5,051 passed, 1 failed, first try (unit 2,788; chaos 4; integration 1,840; isolation 419).
- The failure was in the test, not the product: `tests/isolation/test_platform_admin.py::test_downgrade_then_upgrade_restores_exactly_the_same_rights` keeps a list of the views the platform role may read. S23.C2 adds `platform_channel_requests_v` (a view only, no table grant), so the list now includes it.
- Recheck on the fixed head: `tests/integration/test_home_api.py` and `tests/isolation/test_platform_admin.py`, 71 passed.

## Browser record

| ID | Result | Evidence |
|---|---|---|
| B11 HQ home (preview on 25 Dec, S23 code on a side port against the demo data, read only) | Passed | Spice Route HQ and BrewCo HQ land on Home; franchisee A sees only Baner and Viman Nagar, including the total; BrewCo HQ sees the overdue DMISS-003 refund with a link to that approval ("Past decision target"); the location manager lands on the queue; a quiet business says "Nothing needs you right now"; actual counts shown with "Too few to judge" only on comparisons; deductions say "No payout data yet"; "Demo data" label shown; 390 px with no sideways scroll in light and dark. Rows are per outlet for the kitchen because the stored packs are not reloaded yet (expected until after v3). |
| B12 Channels (26 Dec, Sprint 23 integration code on the demo database after migration 0041 and a pack reload) | Passed | Spice Route HQ: Swiggy, Zomato, own app, payments and WhatsApp say "Demo data"; ONDC, POS and riders say "Available on request"; "Connected" appears nowhere. BrewCo HQ: POS says "Demo data" (its mock POS), Google reviews "Available on request". "We use this" on ONDC saved with "Request saved."; a same-day repeat returned 200 with the first request's time and stored nothing; a NUL in the name and an extra password field were refused (422); an unknown card is 404; a location manager gets "Page not found". Channels and Home fit 390 px in light and dark. After the reload Spice Route's home rows are per brand. One synthetic request (contact "B12 Test Contact", example.test address) is now in the demo database. |

### Channels lane (S23.C1–C3), branch `feature/S23-channels`, 25 December 2026

Built early on its own branch per the owner's instruction; not merged into `test` or `main` until v3 is released.

- **C1** — Catalogue in both packs (`channels:` in `verticals/*.yaml`, nine cards) and the `channels_hidden` setting. Status rules in `app/core/channels.py`; `Connector.real` flag (False on every mock); `GET /channels` for HQ and franchisee owners (others 403, as on Insights). "Connected" needs a real, selected connector with a last-received time and a production deployment without demo sign-in; a final guard raises otherwise.
- **C2** — `channel_requests` model and migration `0041_channel_requests.py` (forced RLS, app role select and insert only, platform role reads only `platform_channel_requests_v`). `POST /channels/{key}/requests` (HQ only, catalogue key, `extra="forbid"`, audit payload redacted, nothing sent). `GET /platform/channel-requests` with the platform audit entry. **Migration not run on any database** (the shared Neon DB is reserved for v3); checked as offline SQL in a unit test.
- **C3** — `web/src/pages/ChannelsPage.tsx` (badges in plain words, partner-app note, HQ-only request form with no password input, one column on a phone) in the side nav for HQ and franchisee owners; platform portal **Channel requests** page.
- **Verified** — unit and web tests only (see the work log). Written, not run: `tests/integration/test_channels_api.py`, `tests/isolation/test_channels_scope.py`, and the new `ChannelRequest` row in the isolation seed (`tests/isolation/conftest.py`, which feeds the generic `test_rls.py` matrix).
- **Before ticking** — after v3: apply 0041 on the test DB, reload the packs, run the two DB files and the RLS matrix, safety review (migration and roles), browser check B12 at 390 px light and dark.
- **Review fixes (same day)** — Safety review found no blocker. Fixed: ONDC added to the aggregator sources default (refund rule matches the card); integration test reads the audit payload inside the session; one request per channel per local day (`request_day` plus a unique key in 0041; a repeat returns 200 and stores nothing); platform list capped at 100 per tenant; platform view without the note; "Request saved." copy; malformed `channels_hidden` ignored with a warning; control characters refused; operations note on removing a user who sent a request; hidden-card 404 unit test.

## Sprint review · 26 December 2026

Evidence: full batch run on `08d5610` (5,051 passed, 1 test-list failure, rechecked with 71 passed), browser checks B11 and B12, safety reviews with no blocker, pre-merge role check ([sprint-24.md](sprint-24.md)). Re-run at review on 0ab4af0, without a database: unit suite 2,884 passed, 5 skipped, 10 expected failures; ruff clean; Home, Channels and partner card web tests 36 passed.

| Story | SP | Result | Evidence |
|---|---|---|---|
| S23.H1 | 5 | Done | 9b610c9, da0b00d, 3e45d5f; `test_home_rules.py`, `test_home_api.py`, `test_home_scope.py` |
| S23.H2 | 5 | Done | 9b610c9, 80e4b94; counts and comparisons, grouping, channel filter, totals |
| S23.H3 | 3 | Done | 9b610c9, 80e4b94, 115d986; exact paise against seeded rows |
| S23.H4 | 5 | Done | 9148db2, 14effec (B11, 390 px light and dark), `HomePage.test.tsx` |
| S23.C1 | 3 | Done | 0fe9aa9, ff8a364; `test_channels.py`, B12 |
| S23.C2 | 3 | Done | 0fe9aa9, ff8a364, a691c76; migration 0041, integration and isolation tests |
| S23.C3 | 3 | Done | 63ce342, 1a385a0 (B12), `ChannelsPage.test.tsx` |
| S23.H5 | 1 | Open `[~]` | Docs, B11, B12 and safety review done. The done-when also asks for GIFs: none is recorded for B11 or B12. The later role-check recording `release_v4_precheck_roles.gif` never reached disk either, so no recording exists; a re-record with a working download is needed, or the owner accepts the written browser records. |

## Retro

**Went well**
- The home and Channels lanes were built in parallel and merged without rework of each other.
- The first database runs found two real bugs: approvals shown as overdue when the dev clock moved, and the "Fix this week" window following the dev clock (3e45d5f, 115d986).

**To improve**
- A test list (the views the platform role may read) was not updated with migration 0041, so the full run had one failure.
- The home page takes about 5 s to load on the demo database.
- The B11 and B12 walkthroughs did not record the GIFs the story asked for.

**Action** — A migration story updates the role and view lists in the isolation tests in the same commit, and names the GIF file in its browser record. (Owner: builder, checked by coordinator.)

**Previous retro actions** — Sprint 22 actions: no data recorded at this close.

