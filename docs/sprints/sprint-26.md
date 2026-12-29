# Sprint 26 · UI polish: staff and customer screens

**Status: closed 28 December 2026 · started 27 December · 32 SP · approved by the owner on 27 December · second of three UI polish sprints (25, 26, 27)**

Goal: the daily staff screens and every customer screen use the Sprint 25 foundation, and a repeated send never counts twice.

Branch: `feature/S26-ui-screens`, from the end of Sprint 25. Finished stories merge into `test`, then `main` when the pipeline is green.
Rules: `.claude/skills/ui-standards/SKILL.md`. Look: `.claude/skills/chaiui/SKILL.md`. Shared pieces: `docs/developer/architecture.md`.

## Every story closes only when
- Keyboard only, reduced motion, 320 px and 200% zoom checks pass.
- axe is clean in a real browser in light and dark, contrast included.
- Each state touched has a test; `make web-test` and `make web-build` pass; both businesses are checked.
- ui-reviewer passes it. Stories marked Safety also pass safety-reviewer.

## Stories
| Story | SP | Lane | Outcome |
| --- | --- | --- | --- |
| S26.1 Cases and case page | 5 | Staff, Safety | A failed poll keeps forms and typed text; a resent staff reply cannot message twice; category saves only on confirm |
| S26.2 Dashboard and Segments | 5 | Staff | Stable charts, no overflow after rotating a phone, section errors with "Try again", tables scroll by keyboard |
| S26.3 Policies and PDFs | 5 | Server, Safety | No duplicate draft on retry, confirm before revoke, larger contents links |
| S26.4 Orders, order detail, report a problem | 5 | Server, Safety | No jump when updates load; Back keeps your place; a repeated report counts once; a lost response is not called a failure |
| S26.5 Customer case page | 5 | Server, Safety | Shows the choice the customer saved; failed offers are visible; a repeated reply counts once |
| S26.6 Privacy, export, policies, help | 5 | Customer, Safety | "Sending…" on consent, no jumps, no overflow at 320 px |
| S26.7 Audit of the franchisee view and platform portal | 2 | ui-reviewer | Findings before Sprint 27 starts |

## Server changes approved by the owner, 27 December
- S26.3: one draft per upload form. S26.4: a request key on "report a problem". S26.5: a request key on a customer's reply, and the saved choice in the customer's case.

## Evidence
- Started 27 December. All seven stories are closed.
- Safety review, 27 December: no leak, no double send, no loss of the second approver. Fixed with tests: a saved choice reported as not saved after the case moved on; a published or revoked PDF called a draft; a refused reply that vanished with its words; a digest of the words left after erasure.
- Browser review, 27 December: failed first on axe and keyboard scroll at 320 px, a long link pushing the case page sideways, layout shift on Policies, missing "Sending…", focus lost after an action, and an outcome lost when the case moved on. All fixed with tests.
- Measured again after the fixes, one HQ owner, one franchisee and one customer, both businesses, 320 and 1280 px: layout shift 0.058 or less (limit 0.1), no sideways scroll (a 220-character link included), axe clean in light and dark. Real 200% scale with reduced motion by keyboard: no hidden focus, no animation. No write reached the server.
- Database tests, 27 December: 263 passed, 4 failed (2 tests, both businesses). Cause: `/policies/{doc_key}/{section}` came first and answered 404 for `GET /policies/uploads/{key}`, so an upload whose reply was lost always looked as if it never arrived. The route now comes first; `tests/unit/test_route_order.py` fails if any API route hides another.
- Not checked: screen readers, real phones, printing the export.
- S26.7 audit, for Sprint 27. Franchisee: campaign approve, reject, propose and measure have no unknown state and no confirm step (must); Insights table and Campaign calendar fail axe (must); spinners instead of skeletons. Platform portal (code only, no demo sign-in): Lab runs have no busy state, so a lost answer can start a second paid run (must); tables have no keyboard scroll (must); one failed read hides Health, Jobs, Logs and AI; unsaved Lab text is lost when the business changes.
- Open notes from that review: switching between the conversation and case views gives the staff reply box a new key; the "did it arrive?" lookup needs an `EXPLAIN` before volumes grow; a second report added while the AI is waiting is not picked up by the sweeper if the process stops (existed before).
- **Full server suite at 96e2043, 28 December:** 23 of 23 batches, 5,245 passed, 0 failed, both businesses.
- **Release, 28 December:** `test`, then `main`, at 96e2043. Continuous integration green on both (runs 52216436909 and 52216807351). No migration.
