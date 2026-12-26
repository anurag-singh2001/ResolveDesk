# ResolveDesk v3 release notes

Draft for `docs/releases/v3.md`. Covers Sprints 19 to 22. Dated 25 December 2026.

## What is new since v2

**Seeing what happened**

- Safe tracing, off by default, records steps and timings only. It never keeps customer text, prompts or PDF text.
- The platform AI page shows evaluation history, policy search quality for each business with the sample size, and cost and time marked as estimated, measured or unknown.

**Choosing AI models with evidence**

- A benchmark runs the same made-up cases against different models. One early payment confirmation, one leak of another business's data or one unsupported policy citation fails a model, however cheap it is.
- No default model changed. The runs so far are too small to justify a change.

**Money and approvals**

- A voucher offered in place of a refund is measured against that refund. It can be worth a little more, within a limit you set, rounded down to a whole rupee. Anything above the refund needs a second person.
- The approval card shows the order channel, how long the approval is valid, what the customer currently sees and plain names for every check.

**Running the business**

- The dashboard shows complaints by location and remedy spend against revenue. Every rate shows how many cases it rests on, and says "Too few cases" under 30.
- Each role lands on its own home page after sign-in.
- Orders from Swiggy and Zomato are labelled (demo data), and no refund is offered on them.

**For customers**

- Everyday questions about their own case ("Where is my order?", "Has my refund been paid?") are answered in English, Hindi and Hinglish from confirmed facts. Questions about anyone else's order stay refused.

**For demos**

- `make demo-check` says whether the demo is ready. `make demo-refresh` adds recent orders without changing old ones. Client view (`?client=1`) hides developer links; it is not a security control.

## Safety evidence

| Check | Result |
| --- | --- |
| Isolation (one business or outlet cannot reach another) | 391 of 391 passed |
| Chaos (timeouts, retries, restarts) | 4 of 4 passed |
| Integration with the database | 660 passed; 4 failures explained on rerun (test flake, test seed since fixed, test setup in a second checkout) |
| Case questions | 36 of 36 passed |
| Unit tests (at the B5 fix) | 2648 passed, 5 skipped, 10 expected failures (the `label_stage` exercise) |
| Web tests (at the client view build) | 399 passed |
| Safety reviews of demo builds | No critical or high finding open; low findings fixed |
| Browser walkthrough | B1, B2, B3, B5 (both businesses), B6, B7 and B10 passed |
| Continuous integration | Green on `test` at `dd9bede` |

The policy PDF test with a planted instruction (B6) was run on the shared demo rather than a throwaway business. The text stayed as evidence only, nothing was approved or changed, and the draft was revoked.

## Known limits

- Gemini 3.8 Flash, the default main model, returned 503 "high demand" on the free tier, so Groq serves as the fallback. Groq's larger model can leave out policy citations in Hindi and Hinglish status replies; such drafts are rejected and repaired or passed to a person.
- All AI providers are on free tiers, with rate limits and no service guarantee.
- Payments, delivery apps, point of sale and messaging are mocks. There are no real integrations.
- Deductions taken by delivery apps cannot be shown: there is no payout data.
- ONDC, the Channels page and the HQ home are not in v3. They are Sprint 23.
- The failure report cannot yet show first failure and final outcome (`label_stage` is not written).
- Two low notes from the safety review on AI request timeouts (`app/config.py`, `app/engine/graph.py`) were not addressed.
- Privacy wording and retention are not checked by a lawyer. Hindi wording awaits native review.

## Upgrade notes

- Run `uv sync --frozen` (one new dependency, used only by the benchmark), then `make migrate`, which in a development setup also reloads the business settings. No new database migration files compared with the current `main`.
- Never run `make seed` on the demo database.

## Owner actions after release

1. Copy your `.env` into the clean clone, raise one case and check that an AI proposal appears.
2. Run `make demo-refresh` and `make demo-check`, then rehearse the demo once from the run sheet. Fill in the contact on the leave-behind.
3. Rotate the Neon owner password, then run `make db-check`.
4. Write `label_stage`, or confirm it stays dropped.

## Verification

- Full run on `4ee5542`: green, 19 of 19 batches on the first try, 26 Dec 2026: 4,844 passed, 0 failed (unit 2,652; integration 1,793; isolation 395; chaos 4)
- On `main` as the merge commit tagged `v3` (26 Dec 2026). CI green on the release head (Python and web).
