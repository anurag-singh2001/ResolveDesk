# Sprint 25 · UI polish: shared foundation and approvals

**Status: active from 27 December 2026 · 42 SP · approved by the owner on 27 December · first of three UI polish sprints (25, 26, 27)**

Goal: every screen gets the same honest loading, empty, error and success behaviour, and the approval queue and approval page are the first to use all of it.

Branch: `feature/S25-ui-polish`, from `test` (d2dbbcf). Finished stories merge into `test`; `test` goes to `main` at sprint close with the owner's go-ahead.
Rules: `.claude/skills/ui-standards/SKILL.md`. Look: `.claude/skills/chaiui/SKILL.md`.

## Every story closes only when
- Keyboard only, reduced motion, 320 px and 200% zoom checks pass.
- axe is clean in a real browser in light and dark, contrast included.
- Each state touched has a test; `make web-test` and `make web-build` pass; both businesses are checked.
- ui-reviewer passes it. Stories marked Safety also pass safety-reviewer.

## Stories
| Story | SP | Lane | Outcome |
| --- | --- | --- | --- |
| S25.0 axe in a real browser | 2 | A | Development-only check of a page in both themes; never in the production build |
| S25.1 Arriving on a page | 5 | B | Title, heading focus, scroll, page transition, full return address, offline reload keeps the session |
| S25.2 Tokens and contrast | 3 | A | Input border, focus ring, muted fill, legend text and step labels meet the minimums; spacing, type, layer and motion tokens |
| S25.3a Loading and refresh | 5 | A | Skeletons, "Updating", offline sign, old content kept, layout shift 0.1 or less |
| S25.3b Empty states and section errors | 3 | A | Shared empty states; a failed section offers "Try again" and never takes down the page |
| S25.4 Buttons, fields, confirm panels | 5 | A | Pressed and busy styles, steady width, linked errors, Escape and focus return |
| S25.5 Safe actions | 5 | B, Safety | Unknown is not failed; re-read before retry; optimistic updates for low-risk actions only |
| S25.6 Filters | 3 | B | Filters live in the address, with "Clear filters" |
| S25.7 Approval queue | 3 | after A and B | Uses all of the above |
| S25.8 Approval page | 5 | after A and B, Safety | "Queued", not "sent"; waiting for the customer is not "already decided" |
| S27.3 Manual spend saved once | 3 | after the owner's review, Safety | Moved from Sprint 27; server change. A migration and its rollback are tested on a copy of the data first |

S25.9 (show who decided) moved to Sprint 27. Work stops after S25.8 for the owner's review.

## Shared contract
Lanes share one worktree, so each edits only its own files.

**Lane A owns** `web/tailwind.config.js`, `web/src/index.css`, `web/package*.json`, `components/ui.tsx`, `components/StageStepper.tsx`, `lib/useApi.ts`, the chart legends in `DashboardPage.tsx` and `SegmentsPage.tsx`, and new `components/states.tsx`, `components/ConfirmPanel.tsx`, `lib/axeCheck.ts`.
**Lane B owns** `main.tsx`, `App.tsx`, `index.html`, `auth/session.tsx`, `api/client.ts`, `components/AppShell.tsx`, `components/CustomerUpdates.tsx`, and new `lib/usePageArrival.ts`, `lib/useAction.ts`, `lib/useOptimistic.ts`, `lib/useFilters.ts`, `components/FilterBar.tsx`.
Neither lane edits other pages. Existing names and props keep working.

- `useApi(fn, deps, { keepPrevious?: boolean })` adds `refreshing` and `refreshError`. A failed reload keeps `data`. Changing `deps` still clears data by default, so one record never shows under another's address; `keepPrevious` is for filters only.
- `states.tsx`: `Skeleton`, `SkeletonRows`, `SkeletonCard`, `Updating`, `OfflineNotice`, `NoMatch` (with "Clear filters"), and `Section`, which takes a `useApi` result, a skeleton and an empty state and renders the right one. A skeleton appears only after about 200 ms.
- `request()` gains a time limit. For a write, no response, a timeout or a 5xx throws `UnknownOutcomeError` (a subclass of `ApiError`, so existing callers still work).
- `useAction({ run, check })` returns `status` (`idle`, `sending`, `checking`, `unknown`, `succeeded`, `refused`), `error`, `start` and `recheck`. After an unknown outcome it calls `check()`, a read, and offers another try only if that read shows nothing happened. It never resends by itself, and a second `start` while busy does nothing.
- `useOptimistic` is for low-risk actions only (mark a notice read, saved view choices). It undoes the change and says why if the server refuses. Money, approval, campaign, policy, consent, privacy and case-status actions must not use it.
- `useFilters(defaults)` reads and writes the address (replace, not push), and gives `values`, `set`, `clear` and `active`.

## Evidence
- Baseline on d2dbbcf, 27 December: 49 web test files, 443 tests passed; type check clean.
