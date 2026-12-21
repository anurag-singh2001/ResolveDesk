# Documentation rules

Every implementation includes an explanation and a verification record in the same change. The implementer owns the update. The reviewer checks it before the story closes.

## Before starting a story

Read `CLAUDE.md`, `docs/EPICS.md`, the current sprint file and relevant decisions. Identify the user, tenant scope, expected outcome and tests. Find the affected handbook pages under `docs/developer/`.

| Change | Update |
| --- | --- |
| Processes, dependencies, tenancy, routing | `architecture.md` |
| Orders, models, approvals, actions, customer communication | `workflows.md` |
| Policy parsing, authorization, retrieval, embedding or evaluation | `rag.md` |
| Models, roles, migrations, connection handling | `database.md` |
| Setup, configuration, retention, diagnostics or release | `operations.md` |
| User-facing behavior | Affected role guides under `docs/manual/` as well |
| Design choice | Date, trade-off and rationale in `docs/DECISIONS.md` |

## Record the work

Prepend a unique level-two heading to `docs/developer/work-log.md` below its introduction. Use a date, story ID and short title. Include the following information in each entry.

- **Change** — Describe the behavior, affected roles and implementation locations.
- **Why** — Explain the problem or decision and its implications.
- **Verification** — Record commands, outcomes, browser checks and limitations. Distinguish planned checks from completed ones. Link to the sprint record or CI if useful.
- **Next** — Record remaining work, risks or a handoff. Add a follow-up entry if later evidence changes the conclusion.

Use synthetic examples. Omit credentials, connection values, real orders, private filenames, prompts, PDF bodies and raw traces. The log records engineering work. Runtime diagnostics and tenant audit history stay in their existing systems.

The Git panel reads the last 25 commits reachable from the local checkout. Refresh it after a commit. It shows dates, commit IDs and categories derived from paths. It cannot describe uncommitted work, the reason behind a change or test results. The written log works without Git.

## Keep progress accurate

`docs/EPICS.md` is the source of truth. Use the scrum-master workflow to update the sprint summary and story boxes, and keep the evidence in `docs/sprints/sprint-N.md`. Keep one active row during implementation and use unique story IDs.

```text
| 17 | Active from YYYY-MM-DD · 5 SP | Short sprint goal |
- [ ] S17.1 Short outcome (5 SP, builder) — acceptance criteria
```

The tracker recognizes numbered stories with integer SP estimates, including letter suffixes. Open boxes earn zero, `[~]` indicates work in progress, and `[x]` counts the full estimate only after the done-when checks pass. History includes sprints without estimates. Older checklists with size labels do not contribute to the selector. Keep carried work visible in its original sprint and assign a new ID for a new commitment.

## Audit role handoffs

For changes to a multi-role workflow, trace a single order through each account involved. Check the visible choice, amount, assignment, permitted actions and next destination. Reopen an old tab after the handoff. Test one denied viewer and one eligible viewer. Follow links in both directions and flag self-links, stale buttons and empty states that hide the next action. Record the results and leave owner-controlled decisions untouched.

## Verify before promotion

1. Run `make docs` after API or ORM changes. This regenerates `api.md` and `schema.md` from application definitions in test mode. Review the diff. Document database-only features and authorization separately.
2. Run `make docs-check` or `uv run python -m scripts.developer_docs --check`. For committed changes, add `--base <full-commit-sha>` to the Python command to compare the work log against the chosen base.
3. Run relevant tests and inspect the changed page, navigation and search in the browser. Check mobile layouts for UI work. Use the test runner and appropriate safety review. Record gaps explicitly.
4. Push to `test` first. Verify CI, required integration checks and browser behavior before promotion to `main`. Update sprint evidence and the work log. Never infer completion from a commit alone.

CI compares generated files and checks for an accompanying work-log change on implementation pushes and pull requests with a comparison base. The first push of a new branch has no previous commit to compare. Tests alone are exempt. Reviewers check whether the explanation is accurate and sufficient.

## Run or extend the handbook

Run `npm --prefix web run dev` from the repository root and open `/docs` on the printed localhost web address. Keep Vite private on loopback. The guide needs neither an API login nor a database. Swagger UI remains on the API server's `/docs`. Production web assets omit the handbook.

Add a Markdown file with one level-one title, a short introduction and unique level-two headings. Register its raw import and navigation entry in `web/src/developer/handbook.ts`. Headings become searchable links. Keep section titles plain and stable so saved links survive edits. Check the page at both desktop and phone widths.
