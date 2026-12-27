# Sprint 27 · UI polish: owner modules, platform portal and the final check

**Status: active from 27 December 2026 · 25 SP · approved by the owner on 27 December · third of three UI polish sprints (25, 26, 27)**

Goal: the last screens use the shared foundation, staff see who decided, and the whole app passes one final check.

Branch: `feature/S27-ui-screens`, from the end of Sprint 26. Rules and "closes only when" list: as in `sprint-26.md`.

## Stories
| Story | SP | Lane | Outcome |
| --- | --- | --- | --- |
| S27.1 Home, Insights, Channels | 3 | ui-builder | Skeletons, busy refresh, keyboard scroll in tables, request to add a channel never claims a result it does not have |
| S27.2 Growth, calendar, brand signals | 5 | Main, Safety | Confirm before approve or reject; a lost answer is checked, never resent; bars at 3:1 in light |
| S27.8 Show who decided, was S25.9 | 3 | Main, server, Safety | Staff see who decided a proposal and when, only within their scope |
| S27.4 Privacy requests and Demo controls | 3 | Main, server, Safety | "Review again" turns Approve back on; a repeated clock step moves the clock once |
| S27.5 Platform portal | 3 | ui-builder | No second paid run after a lost answer; tables scroll by keyboard; one failed read does not hide a page |
| S27.6 Final full check | 5 | ui-reviewer | Every screen and role: keyboard, reduced motion, 320 px, 200% zoom, axe in both themes |
| S27.7 Docs and close | 3 | Main | Handbook, manuals, evidence and release notes |

## Evidence
- Started 27 December. Starting point: the S26.7 audit in `sprint-26.md`.
- **S27.2, S25.9, S27.4 built.** Measured in Chrome at 1280 and 320 px (HQ and franchisee; Privacy requests and Demo controls for both businesses): layout shift at most 0.044, no sideways scroll, axe clean in both themes.
- **Safety review:** two must-fix findings, both fixed with tests. An erase and a reject could be open at once, and another review could be opened while a decision was unknown. The smaller findings are fixed too, except one: a demo preset and a provider card can save to the same pretend provider at once (last save wins, demo only).
- Not run yet: the new integration tests (they need the test database).
- **S27.1 and S27.5 built.** Home, Insights and Channels measured in Chrome at 1280 and 320 px (HQ of both businesses, franchisee): layout shift at most 0.007, no sideways scroll, axe clean in both themes.
- **Safety review of the scenario lab and Channels:** no path to a second paid run without a new confirmation. Three must-fix findings, all fixed: unsaved scenario text stayed after sign-out; a repeated channel request read as saved although the server keeps the first; a new scenario could overwrite a file while the list had not loaded. A new test also found that following the lab link again lost unsaved text; fixed.
- **Open, needs the owner:** the server cannot recognise a repeated paid lab run. It needs a request key, stored in the database. Not built, because it was not among the approved server changes.
- Web tests: 810 run, 809 passed; the one failure was the lost text above. The platform and Channels tests pass after the fix (110).
