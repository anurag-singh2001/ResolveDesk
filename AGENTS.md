# ResolveDesk contributor rules

Read `CLAUDE.md` for the project rules and working style. Start with `docs/EPICS.md` and the current file under `docs/sprints/`. Follow `docs/developer/maintenance.md` for every implementation.

- Update the affected developer guides and user manuals in the same change. Document design choices in `docs/DECISIONS.md`.
- Add a dated entry in `docs/developer/work-log.md` with the story, change, rationale, verification, gaps and next step. Exclude secrets, private tenant data and raw logs.
- Regenerate changed API and ORM references with `make docs`. Run `make docs-check`, relevant tests and browser checks. Verify the local web `/docs` pages and progress display before closing a story.
- Follow the test-runner, safety-reviewer and scrum-master responsibilities in `CLAUDE.md`. Keep status in `docs/EPICS.md` and evidence in the sprint record. Mark work verified only after its acceptance checks pass.
