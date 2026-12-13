# Sprint 14: close the hardening evidence

**Dates:** 2026-12-12 → 2026-12-13 (proposed). **Planned:** 15 SP, all carry-over. **Goal:** close the remaining Sprint 13 acceptance checks with recorded evidence; make no new product changes unless an evaluation exposes a specific defect.

This plan continues S13.3–S13.5 without changing their estimates or acceptance criteria. They remain `[~]` in `docs/EPICS.md` until their original done-when checks have evidence. See the [Sprint 13 acceptance review](sprint-13.md#acceptance-review-9-december-2026).

## Stories

### S13.3 · BrewCo wrong-item evaluation and voucher-limit note (5 SP, carry-over)

**User story:** As a BrewCo customer reporting a wrong item, I want the remedy to match the affected item and the effective voucher limit so that the offer is clear and fair.

**Acceptance criteria:**
- Given a protected scratch database and configured model credentials, when `bc-wrong-002` is run with the agents pipeline, then the result is checked against the expected free-item voucher.
- Given the scenario does not pass, when the run is inspected, then the first divergent step and expected/observed result are recorded; any proposed prompt or policy fix gets a regression and is compared on both tenants before promotion.
- Given the rules summary has an organisation limit and a stricter brand or outlet limit, when it renders in English, Hindi or Hinglish, then it explains the narrower effective limit. Existing focused checks cover both tenant shapes and lower, equal and higher overrides.

**Owner:** main session + `eval-runner`; a builder is assigned only if the evaluation identifies a fixable defect. **Dependencies:** designated disposable/protected eval target and live model credentials. **Safety:** required for any change to customer text or policy behavior.

**Done when:** the protected scratch check and live scenario have a recorded result, expected vs observed outcome, first divergence if any, commit and report; the scenario passes and all original rule-summary checks remain valid. If credentials or the scratch target are unavailable, record the blocker and leave the story `[~]`.

### S13.4 · Demo reseed, Spice Route ROI and staff mobile walkthrough (5 SP, carry-over)

**User story:** As the demo owner, I want a verified Spice Route campaign measurement and current staff mobile walkthrough so that I can show the growth flow reliably.

**Acceptance criteria:**
- Given the named demo, when its O0005931 offer status and reseed history are checked, then the current state is recorded before any reseed.
- Given the previous offer has expired and a reseed is still needed, when the already-approved reseed is performed, then its before/after state is recorded.
- Given the demo data is ready, when the Spice Route campaign is measured, then the displayed campaign and ROI or insufficient-data result is recorded.
- Given the staff pages, when viewed at 375px, then no page overflow is present. The November walkthrough already recorded this; link or cite that evidence rather than repeating it unless the UI changed.

**Owner:** main session / demo operator. **Dependencies:** access to the named demo and current offer state. **Safety:** no code safety review for observation; do not reseed until the offer state and need are confirmed.

**Done when:** the offer/reseed decision, Measure result and mobile evidence are recorded in the sprint notes. If the demo is unavailable, record the access blocker and leave the story `[~]`.

### S13.5 · Queue controls, order-card language and demo sweep (5 SP, carry-over)

**User story:** As a staff member, I want the case queue controls and customer's order-card language to work, and the demo sweep to be accounted for, so that cases can be handled and interrupted work reconciled.

**Acceptance criteria:**
- Given the Cases to handle queue, when amount sorting, action filtering and risk are used, then the existing component checks pass.
- Given a customer's preferred language, when the order card is shown, then its labels follow that language; the existing component checks pass.
- Given the named demo's job history, when the one-shot sweep is checked, then its status is recorded; if it has not run and remains needed, run the documented sweep once and record target, time and counts.

**Owner:** main session / demo operator. **Dependencies:** access to the named demo's job history. **Safety:** no code safety review for read-only verification; if a sweep is needed, use the documented demo control and record its effects.

**Done when:** the existing component evidence is cited and the demo sweep is recorded as already complete or run once with target, time and counts. If demo access is unavailable, leave the story `[~]` and record the blocker.

## Execution order and agent use

1. `scrum-master`: keep this plan and the carry-over statuses aligned; do not tick stories without evidence.
2. `eval-runner`: run only the protected `bc-wrong-002` check described in S13.3, after the target and credentials are confirmed available. Do not point it at the demo database.
3. `test-runner`: if a code or regression-test change is made, run the narrowest relevant tests and report only counts/failures. Both tenant shapes must be covered.
4. `safety-reviewer`: review any resulting change to money, approvals, tenancy/RLS, migrations or customer-facing policy text before it is committed.
5. Main session / demo operator: perform S13.4 and S13.5 only with access to the named demo; record observations in this file. The agents cannot supply demo credentials or owner-only access.

The evaluation is the only planned model run. Do not run the full suite or unrelated evals in parallel with it. If S13.3 finds a defect requiring more than a narrow regression fix, pause and plan that implementation separately rather than expanding this evidence-close sprint silently.

## Owner follow-up outside these three carry-overs

- Review the new Hindi/Hinglish copy identified in Sprint 13 (`rules.narrower`, `erase.reject.*`, `erase.stage.rejected*` and Order card labels).
- Confirm the ₹60,000 cloud-kitchen campaign budget before real use.
- Record the separate demo checks noted in Sprint 13: payment-timeout walkthrough, manual spend and an approval with an actual calendar overlap.

These are not added to the 15 SP carry-over scope. The demo operator and owner must confirm availability before scheduling the demo checks.

## Execution and verification, 12 December 2026

| Check | Result |
|---|---|
| Unit suite | 800 passed, 1 skipped. |
| Lint | `make lint` passed. |
| Web tests | `make web-test`: 257 passed. |
| Web build | Passed; 713 modules, entry bundle 203.85 kB, dashboard bundle 384.87 kB. |
| Test collection configuration | The `importlib` collection fix lets `make test`, `make test-isolation` and `make test-chaos` collect. Each then stops during PostgreSQL DNS setup because `<direct-host>` cannot resolve. With `-x`, the first failures were `tests/integration/test_admin_clock.py::test_get_returns_now_and_offset[brewco]`, `tests/isolation/test_api_scope.py::test_staff_see_exactly_their_scope[brewco]`, and `tests/chaos/test_chaos_growth.py::test_campaign_send_survives_messaging_chaos[brewco]`, respectively. These are environment/setup failures; the DB-backed suites did not complete. |
| S13.3 live evaluation | Not run: the eval runner found no database or model environment variables. It did not read `.env`. Protected scratch target and credentials remain prerequisites. |
| S13.4 and S13.5 demo checks | Not run: access to the named demo was unavailable. |
| Browser walkthrough | Not completed. The required native computer-use pipe failed after recovery. A local browser smoke received HTTP 200 from Vite, but did not inspect rendered DOM; this is not walkthrough evidence. |
| Pytest collection fix | Added `--import-mode=importlib` to the pytest options; collection now proceeds past duplicate module names. |

No S13 story is closed by these checks. S13.1 and S13.2 retain their previously recorded evidence; S13.3, S13.4 and S13.5 remain `[~]`. The unit, lint and web results do not replace the blocked database, live-eval, demo or browser acceptance checks.

## Read-only environment and demo verification, 13 December 2026

The local `.env` contains six database URLs. `DATABASE_URL`, `MIGRATION_DATABASE_URL`, and `MAINT_DATABASE_URL` target `resolvedesk_s7b`; `TEST_DATABASE_URL`, `TEST_MIGRATION_DATABASE_URL`, and `TEST_MAINT_DATABASE_URL` target `resolvedesk_test`. Both groups share the exact endpoint host and port, so they are separate logical PostgreSQL databases on the same Neon endpoint/branch, not separate Neon branches. `scripts.db_check` passed for `DATABASE_URL` and `TEST_DATABASE_URL`; both app-role checks report `resolvedesk_app`, `superuser=false`, `bypassrls=false`, and `vector=true`.

Tests use `TEST_*` URLs. The test fixture automatically migrates and seeds synthetic tenant/history data; `load_history` replaces only the selected tenant's commerce rows in the test database. By contrast, `make seed` targets `DATABASE_URL` plus the main maintenance/migration roles and can replace demo history. This read-only audit performed no database writes. `resolvedesk_test` is shared test data, not an approved scratch target for paid S13.3 evaluation; that story remains blocked pending a separately approved isolated target and model-call budget.

Read-only tenant-scoped queries against `DATABASE_URL` found no BrewCo order `O0005931`, no cases or offers for that order, no tenant job runs for either tenant, and no Spice Route campaigns or playbook measurement rows. Therefore the required named demo data and sweep history were not available to verify S13.4/S13.5. No seed, reseed, sweep, or write was performed. Keep S13.4 and S13.5 `[~]` and blocked pending confirmed demo target/data and job history. S13.3 remains blocked: `resolvedesk_test` is shared synthetic test data, not an approved paid-eval scratch target; no live evaluation was run.
