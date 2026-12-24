# Browser scenarios

These are the visible checks run on the real web app (`make web`, port 5173, API on the isolated test target) at every sprint close and before each release. They complement automated tests. They do not replace them.

## How to run

- Use Claude in Chrome in a fresh tab. Record a GIF for each scenario. Name it `S<sprint>-B<id>-<role>.gif`.
- Run each scenario against both business shapes: the multi-brand single kitchen and the multi-outlet franchise. Use synthetic seeded accounts only.
- Never approve or modify the completed demo order `DEMO-BELL-01`. It is read-only replay.
- Record the result table below in the sprint file: revision, date, pass or fail per scenario, GIF names and notes. If a check fails, raise a story or a fix before promotion.

## Scenarios

| ID | Roles | Steps | Pass when |
| --- | --- | --- | --- |
| B1 | Customer | Sign in, open My orders, report a late or wrong order | Case opens with the customer's own order. Status shows a proposal awaiting approval. No message claims money moved. |
| B2 | Location manager, then customer | Manager approves the proposal. Customer refreshes the case, bell and My orders | Customer sees confirmation only after verification. Bell and history show the same amount in rupees. |
| B3 | Approver | Reject one proposal. On another, switch the remedy between voucher and refund | Rejection message is plain and honest. The switched remedy needs its own approval. The earlier approval does not carry over. |
| B4 | Customer, with the developer panel | Inject a payment timeout, then reconcile | Status shows processing or unknown, never success. After reconciliation, exactly one refund exists. |
| B5 | Customer | Ask a status question, a policy question and an unrelated question on the case | Status comes from case facts. Policy answer is cited. Unrelated question is declined politely. |
| B6 | HQ | Upload a policy PDF that contains an instruction-like line | Text is treated as evidence. No action, approval or access change results. |
| B7 | Customer of another business, other customer | Open another customer's case or order link | Not found. No details or existence leak. |
| B8 | Platform owner | Open the AI page: evaluation history and diagnostics (Sprints 19–20) | Empty, unknown and low-sample states are explicit. No customer text, prompt or PDF text appears. |
| B9 | Platform owner | Open the benchmark comparison (Sprint 21) | Sample size, measured and estimated cost and safety gate results are shown separately. |
| B10 | Staff, phone width | Queue, case page and approval at about 400px | Every control usable, no horizontal scroll, text readable in light and dark. |

Scenarios B8 and B9 apply once their sprint ships. Earlier sprints mark them N/A.

## Result template

| Revision | Date | Scenario | Shape | Result | GIF | Notes |
| --- | --- | --- | --- | --- | --- | --- |
