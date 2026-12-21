# ResolveDesk contributor rules

Use the existing Neon `DATABASE_URL` as the single source of demo orders, cases and seed data for manual walkthroughs. Never start local PostgreSQL or Docker for this project. Check for existing records first and add only missing demo fixtures. Do not replace history or point destructive test suites at the shared demo. Keep any automated checks that require isolation on a separate Neon test target.

Read `CLAUDE.md` for the project rules and working style. Start with `docs/EPICS.md` and the current file under `docs/sprints/`. Follow `docs/developer/maintenance.md` for every implementation.

- Update the affected developer guides and user manuals in the same change. Document design choices in `docs/DECISIONS.md`.
- Add a dated entry in `docs/developer/work-log.md` with the story, change, rationale, verification, gaps and next step. Exclude secrets, private tenant data and raw logs.
- Regenerate changed API and ORM references with `make docs`. Run `make docs-check`, relevant tests and browser checks. Verify the local web `/docs` pages and progress display before closing a story.
- Follow the test-runner, safety-reviewer and scrum-master responsibilities in `CLAUDE.md`. Keep status in `docs/EPICS.md` and evidence in the sprint record. Mark work verified only after its acceptance checks pass.
- Run browser walkthroughs visibly in the Codex browser beside the chat so the owner can follow and verify each step. If that panel is unavailable, tell the owner before using a fallback. For case workflows, follow the same order from customer report through scoped staff review and customer follow-up. Record the synthetic order reference, demo roles and whether the scenario is still available for replay.
