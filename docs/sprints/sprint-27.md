# Sprint 27 · UI polish: owner modules, platform portal and the final check

**Status: closed 29 December 2026 · started 27 December · 27 SP with S27.9 · approved by the owner on 27 December · third of three UI polish sprints (25, 26, 27)**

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
| S27.9 One paid lab run per request | 2 | Main, server, Safety | A repeated request, also after a restart, starts no second run |
| S27.6 Final full check | 5 | ui-reviewer | Every screen and role: keyboard, reduced motion, 320 px, 200% zoom, axe in both themes |
| S27.7 Docs and close | 3 | Main | Handbook, manuals, evidence and release notes |

## Evidence
- Started 27 December. Starting point: the S26.7 audit in `sprint-26.md`.
- **S27.2, S25.9, S27.4 built.** Measured in Chrome at 1280 and 320 px (HQ and franchisee; Privacy requests and Demo controls for both businesses): layout shift at most 0.044, no sideways scroll, axe clean in both themes.
- **Safety review:** two must-fix findings, both fixed with tests. An erase and a reject could be open at once, and another review could be opened while a decision was unknown. The smaller findings are fixed too, except one: a demo preset and a provider card can save to the same pretend provider at once (last save wins, demo only).
- **S27.1 and S27.5 built.** Home, Insights and Channels measured in Chrome at 1280 and 320 px (HQ of both businesses, franchisee): layout shift at most 0.007, no sideways scroll, axe clean in both themes.
- **Safety review of the scenario lab and Channels:** no path to a second paid run without a new confirmation. Three must-fix findings, all fixed: unsaved scenario text stayed after sign-out; a repeated channel request read as saved although the server keeps the first; a new scenario could overwrite a file while the list had not loaded. A new test also found that following the lab link again lost unsaved text; fixed.
- **S27.9, approved by the owner on 27 December.** The server now recognises a repeated paid lab run by a stored request key (migration 0044). A repeat starts nothing, also after a restart. Two copies at once start one run. Safety review: five findings (a used key could be refused as "not started", and the page could forget a key), then one on the recheck; all fixed with tests. Database results: see 28 December below.
- Web tests: 810 run, 809 passed; the one failure was the lost text above. The platform and Channels tests pass after the fix (110).
- **S27.6 final check, 27 December.** The ui-reviewer checked every screen in the main demo roles of both businesses, and the platform portal with a fake session. First result: fail, with four must-fix findings and no false claim or automatic resend. Fixed and rechecked in Chrome with every write answered inside the page:
  - Customer header scrolled sideways at 640 to 650 px. The recheck also found 405 px. No overflow now at the widths measured from 320 to 1024 px.
  - Focus was lost in Privacy requests, "Run the AI again" and Demo controls. One shared hook (`useKeepFocus`) now keeps it on the next control after Cancel, a lost answer, a check or a refusal.
  - Demo controls dropped typed values after a lost answer. They stay until the save is confirmed.
- The smaller findings are fixed too: heading on a missing case or order, linked errors in the spend form, a failed "who decided" read, link heights, sign-in landmark and wording.
- Web tests after the fixes: 812 passed. Type check clean.
- **Not checked:** a screen reader, a real phone, Hindi text, printing, a real platform sign-in, and Growth with a real signal (the demo data has none).
- **Migration 0044 on the test database, 28 December:** upgrade, rollback, upgrade. The rollback removes only the table and its function. Only the platform role may run the function, and no application role has a right on the table.
- **Sprint 27 database tests, 28 December:** 154 passed, 2 skipped (no other remedy to switch to).
- **Web tests, 29 December:** 818 passed, type check clean.
- **Full server suite at ce59381, finished 29 December:** 23 of 23 batches, 5,271 passed, 0 failed, both businesses. The run was stopped twice when the computer was short of memory and resumed; a batch that was cut off ran again from its start.
- **Open notes:** a repeated channel request does not say that it already existed; platform alerts and logs show at most 200 and 500 rows; the PDF publish answer is not read back; the "did it arrive?" lookup needs an `EXPLAIN` before volumes grow; a second report added while the AI waits for information is not picked up if the process stops.
