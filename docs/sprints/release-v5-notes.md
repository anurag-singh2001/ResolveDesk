# ResolveDesk v5 release notes

Draft for `docs/releases/v5.md`. Covers Sprints 25, 26 and 27 (UI polish). Dated 29 December 2026.

## What is new

**Every role**

- A lost answer is no longer shown as a failure. The page says it does not know yet and lets you check, without sending again.
- Pages keep their place: they jump less while loading, filters survive Back and refresh, and one failed section no longer takes down the page.
- Checked by keyboard, at 200% scale, with reduced motion, at 320 px wide, and for contrast in light and dark.

**Customers**

- A report or reply sent twice counts once. The case page shows the choice you saved.

**Managers and owners**

- A queued refund is described as queued, not sent.
- Decisions on campaigns and privacy requests ask you to confirm first. Staff see who decided and when, within their scope.
- A manual spend entry and a PDF upload are saved once, even after a retry.

**Platform team**

- One paid scenario lab request starts one run, also after a server restart.

## Upgrade notes

- Run `make migrate` before starting this version. Migrations: `0043` (manual spend key) and `0044` (`lab_run_requests` and `platform_lab_run_claim`). Without 0044 a lab run cannot start.
- Never run `make seed` on the demo database.

## Verification

| Check | Result |
| --- | --- |
| Full server suite at ce59381 | 5,271 passed, 0 failed, both businesses |
| Web tests | 818 passed on 29 December, type check clean |
| Migration 0044 | Upgrade, rollback, upgrade on the test database |
| Safety reviews | Findings fixed with tests, except one demo-only note in `sprint-27.md` |
| Browser | Every screen in the main demo roles; the platform portal with a fake session |

## Known limits

- Not checked: a screen reader, a real phone, Hindi text, printing, and a real platform sign-in.
- Growth was not browser-checked with a real signal on the demo data, which has none.
- Smaller open notes are listed in `docs/sprints/sprint-27.md`.
