# Policy PDF retention and recovery

Approved by the owner on 18 December 2026. This is a demo operating policy. No database settings, snapshots or deletion jobs were changed.

## Approved lifecycle

**Stop using a removed PDF immediately. Purge its extracted content after 7 days by default.** Let each tenant's HQ owner choose 1–30 whole days. One day leaves a short investigation window, seven covers a weekly review, and thirty caps how long obsolete copies accumulate. Active policies stay usable until withdrawn, superseded or expired. The app stores no original upload. The business keeps the source needed for reissue.

| Event | Expected behavior |
|---|---|
| Revoke, replace or expire | Block retrieval, new recommendations, references and cached answers immediately. Record the earliest cutoff. Never republish a revoked version. A replacement requires a new reviewed version. |
| Unpublished draft | Keep private to HQ. Retire automatically 30 days after upload if still a draft, then use the tenant purge delay. Show the deadline in the manager. |
| Purge deadline | Compute from the cutoff plus the tenant setting at retirement in elapsed 24-hour days. Expiry starts at the exclusive end date in the tenant's business timezone. Store UTC instants. Later settings affect future retirements. Use real time for deletion, independent of the demo clock. |
| Daily cleanup | Preview counts first. On an enabled run, lock and recheck tenant, PDF version, cutoff and any documented hold. Delete due content on the first run after the deadline, targeting under 24 hours of scheduling delay. Alert on overdue jobs. Retry safely. Holds prevent deletion only. |
| Data covered | Clear extracted text, headings, public excerpts and titles, internal labels, vectors, indexes, cached responses and other content-bearing derivatives. Remove raw metadata from retained records. Preserve existing case outcomes and financial audit records. No change to Markdown policies or the separate support-message retention setting. |
| Minimal record | Keep opaque tenant/document/version IDs, event, cutoff, due and completion times for reconciliation. No names, customer IDs, content, filenames or embeddings. Keep lifecycle audit events under existing audit controls. Expire the independent recovery list once all older restore points and copies have expired or been reconciled. |

For legacy records without a reliable cutoff, keep them excluded and report them for review before assigning a deadline. Never infer eligibility from file age. Missing or invalid settings must never accelerate deletion. Start with a preview and explicit activation of destructive cleanup.

## Backup choice for the demo

On 18 December, read-only Neon MCP calls showed one active branch named `production`, 21,600 seconds of configured history, zero snapshots and an empty snapshot schedule. Endpoint comparison matched the three local application URLs to `resolvedesk_s7b` and the three test URLs to `resolvedesk_test` on that branch. A separate `resolvedesk_eval` database exists there. Its contents and suitability for disposable runs are unverified.

Keep the six-hour history setting. Before a risky migration or the first purge, create one manual snapshot with an explicit **24-hour expiry** and verify the recorded expiry. Avoid creating a snapshot for each daily cleanup. This limits old copies during the demo and gives a day to catch migration mistakes. A failure discovered later can require rebuilding from fixtures and uploading policies again. Revisit recovery objectives before using irreplaceable data.

[Neon backups](https://neon.com/docs/postgres/backup-restore/backups) describes plan limits on available history. [Snapshot expiry](https://neon.com/docs/guides/backup-restore) is separate and a manual snapshot without an expiry can persist indefinitely. Tenant cleanup removes active copies. Historical copies follow their own expiry and provider controls. Never promise physical erasure from every copy at the application deadline.

## Recovery procedure for Sprint 16

1. Restore into a separate isolated branch with application traffic, model calls, workers and connectors disabled. [An in-place restore affects every database on the branch](https://neon.com/docs/postgres/backup-restore/branch-restore#changes-apply-to-all-databases), including test and demo. Avoid rolling back the shared branch to fix one database.
2. Before serving anything, reconcile revocations, supersessions, expiry and purges against a current trusted source outside the restored state. For a planned repair use the surviving source branch under a write freeze. If the source or change history is incomplete, quarantine all restored PDFs, rebuild from newly reviewed business originals and discard unreconciled copies. Never rely only on an old backup's own audit table.
3. Reapply due purges and invalidate caches, old references and pending work. Check both tenant shapes, audience permissions, RLS and case ownership. Prove that a policy revoked after the backup cannot be retrieved, cited or acted on even after resume. Reconcile external outcomes and idempotency records before enabling workers. Never replay a completed payment.
4. Recover only verified data needed for the affected database. Record recovery evidence, any unresolved gaps and expiry of temporary copies. Keep a copy inventory through cleanup. Exercise this procedure with synthetic data in an isolated environment before enabling purge.

Sources were consulted on 18 December 2026. The time limits above are approved for the synthetic demo only. At approval the drill was still pending. [Sprint 16](sprint-16.md) records the isolated rehearsal.
