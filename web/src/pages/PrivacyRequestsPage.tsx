import { useEffect, useRef, useState } from "react";
import { api } from "../api/endpoints";
import type { PrivacyDryRun, PrivacyQueueItem } from "../api/types";
import { ActionNote, busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { Section, Skeleton, SkeletonGroup, SkeletonRows, Updating } from "../components/states";
import { Alert, Badge, Button, Card, EmptyState, PageHeader, ScrollRegion, inputClass, numClass, tableClass, tdClass, thClass, useRetry } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { type ActionState, useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { useKeepFocus } from "../lib/useFocusWhenLost";
import { hashTargetClass, useHashTarget } from "../lib/useHashTarget";

const REMOVE_LABEL: Record<string, string> = {
  messages: "Message texts",
  name: "Name",
  contact_fields: "Phone and email",
  profile_fields: "Profile details",
  login: "Login",
  marketing_consents: "Marketing consents switched off",
};
const KEEP_LABEL: Record<string, string> = {
  orders: "Orders",
  refund_operations: "Refund records",
  cases: "Cases",
  tickets: "Tickets",
  proposals: "Remedy proposals",
  approvals: "Approvals",
  executions: "Executions",
  consent_history: "Consent history",
  completion_contact: "Phone or email held for the completion message (up to 7 days)",
};

function daysLeftText(item: PrivacyQueueItem): string {
  if (item.overdue) return Math.abs(item.days_left) === 1 ? "1 day late" : `${Math.abs(item.days_left)} days late`;
  return item.days_left === 1 ? "1 day left" : `${item.days_left} days left`;
}

function Counts({ title, labels, counts }: { title: string; labels: Record<string, string>; counts: Record<string, number> }) {
  return (
    <div>
      <h3 className="text-sm font-medium text-foreground">{title}</h3>
      <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
        {Object.keys(labels).map((k) => (
          <li key={k} className="flex justify-between gap-4">
            <span>{labels[k]}</span>
            <span className={`${numClass} text-foreground`}>{counts[k] ?? 0}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

const REJECT_REASONS: [string, string][] = [
  ["legal_hold", "The law requires us to keep these records"],
  ["identity_unverified", "We could not confirm it came from the customer"],
  ["duplicate", "Duplicate of another request"],
];

const NO_LONGER_OPEN =
  "This request is no longer open. We got no answer to your decision, so we can't say whether it was yours that closed it. The customer's Privacy page shows the outcome.";

interface Outcome {
  tone: "success" | "info";
  text: string;
}

/** Where the request stands, for a decision we got no answer to. Read only. Null: no longer open. */
async function readRequest(id: string): Promise<PrivacyQueueItem | null> {
  const queue = await api.privacyQueue();
  const item = queue.items.find((i) => i.id === id);
  // A list cut short may simply leave it out.
  if (!item && queue.truncated) throw new Error("the list is cut short, so a missing request may still be open");
  return item ?? null;
}

/** Refuse a request: nothing is erased and the customer sees the reason on their Privacy page. */
function RejectRequest({ itemId, onDone, blocked, onBusy }: { itemId: string; onDone: (o: Outcome) => void; blocked: boolean; onBusy: (busy: boolean) => void }) {
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const action = useAction<[string], Outcome>({
    run: async (why) => {
      await api.rejectErasure(itemId, why);
      return { tone: "success", text: "Request rejected. Nothing was erased. The customer sees the reason on their Privacy page." };
    },
    check: async () => ((await readRequest(itemId)) ? { outcome: "not_done" } : { outcome: "done", result: { tone: "info", text: NO_LONGER_OPEN } }),
    guarded: true, // a second rejection changes nothing
  });
  useSettled(action, confirming, onDone, onBusy);
  const { status } = action;
  const locked = action.busy || status === "unknown";
  const box = useRef<HTMLDivElement>(null);
  useKeepFocus(box, action.busy);

  return (
    <div className="mt-6 space-y-3 border-t border-border pt-4">
      <h3 className="text-sm font-semibold text-foreground">Reject this request</h3>
      <div>
        <label htmlFor="pq-reject-reason" className="block text-sm text-muted-foreground">
          Reason shown to the customer
        </label>
        <select id="pq-reject-reason" className={`${inputClass} mt-1`} value={reason} disabled={confirming || locked || blocked} onChange={(e) => setReason(e.target.value)}>
          <option value="">Choose a reason…</option>
          {REJECT_REASONS.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div ref={box} tabIndex={-1} className="space-y-3">
      <ActionNote action={action} />
      {confirming ? (
        <ConfirmPanel
          title="Reject this request?"
          confirmLabel="Yes, reject"
          confirmVariant="danger"
          busy={action.busy}
          busyLabel={busyWords(status)}
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            action.reset();
            void action.start(reason).then(() => setConfirming(false));
          }}
        >
          Nothing is erased. The customer sees: "{REJECT_REASONS.find(([v]) => v === reason)?.[1]}".
        </ConfirmPanel>
      ) : status === "unknown" ? (
        <Button variant="outline" onClick={() => void action.recheck()}>
          Check again
        </Button>
      ) : (
        <Button variant="outline" disabled={!reason || blocked} onClick={() => setConfirming(true)}>
          Reject…
        </Button>
      )}
      </div>
    </div>
  );
}

/** Reports the outcome once, and whether everything else must wait: from asking until the outcome is known. */
function useSettled(action: ActionState<never, Outcome>, asking: boolean, onDone: (o: Outcome) => void, onBusy: (busy: boolean) => void) {
  const { status, result } = action;
  useEffect(() => {
    onBusy(asking || status === "sending" || status === "checking" || status === "unknown");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, asking]);
  useEffect(() => {
    if (status === "succeeded" && result) onDone(result);
    // Once per answer; the callbacks are new on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);
}

function approvedOutcome(status: string | undefined, reason: string | null | undefined): Outcome {
  if (status === "completed") return { tone: "success", text: "Request approved. The listed data was erased." };
  if (status === "deferred") return { tone: "info", text: `Request approved, and still waiting: nothing is erased yet.${reason ? ` ${reason}` : ""}` };
  return { tone: "success", text: "Your approval was saved." };
}

function Review({ item, onDone, onClose, onBusy }: { item: PrivacyQueueItem; onDone: (o: Outcome) => void; onClose: () => void; onBusy: (busy: boolean) => void }) {
  const review = useApi(() => api.privacyDryRun(item.id), [item.id]);
  const [confirming, setConfirming] = useState(false);
  // An approval is bound to the review it was made from, so a refused one needs a new review.
  const [refusedReview, setRefusedReview] = useState<PrivacyDryRun | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [approving, setApproving] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);

  const approve = useAction<[PrivacyDryRun], Outcome>({
    run: async (d) => {
      const r = await api.approveErasure(item.id, d);
      return approvedOutcome(r?.status, r?.reason);
    },
    check: async (d) => {
      const now = await readRequest(item.id);
      if (!now) return { outcome: "done", result: { tone: "info", text: NO_LONGER_OPEN } };
      const waits = now.stage === "deferred" && (d.deferred !== null || item.stage !== "deferred");
      return waits ? { outcome: "done", result: { tone: "info", text: `We got no answer, so we can't say whether your approval was saved. The request is still waiting, and nothing is erased yet.${now.reason ? ` ${now.reason}` : ""}` } } : { outcome: "not_done" };
    },
  });
  useSettled(approve, confirming, onDone, setApproving);
  // The page must not swap this review for another while a decision is open.
  useEffect(() => {
    onBusy(approving || rejecting);
    return () => onBusy(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [approving, rejecting]);
  const { status } = approve;
  const box = useRef<HTMLDivElement>(null);
  useKeepFocus(box, approve.busy || review.refreshing);

  async function reviewAgain() {
    approve.reset();
    await review.reload();
  }

  return (
    <Card className="mb-6 p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 ref={heading} tabIndex={-1} className="text-lg font-medium text-foreground">
            What approving would do
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">Customer {item.customer_ref}. Counts only; no message text is shown.</p>
        </div>
        <Button variant="quiet" disabled={approving || rejecting} onClick={onClose}>
          Close
        </Button>
      </div>
      <Section state={review} what="this review" sign={false} skeleton={<ReviewSkeleton />}>
        {(data) => {
          const stale = refusedReview === data;
          return (
            <>
              <Updating active={review.refreshing} />
              <div className="mt-4 grid gap-6 sm:grid-cols-2">
                <Counts title="Will be removed" labels={REMOVE_LABEL} counts={data.remove} />
                <Counts title="Will be kept" labels={KEEP_LABEL} counts={data.keep} />
              </div>
              {data.deferred ? (
                <div className="mt-4">
                  <Alert tone="warning">
                    Cannot be erased yet: {data.deferred.reason} Approving now keeps the request waiting and re-checks it each time.
                  </Alert>
                </div>
              ) : null}
              <p className="mt-4 text-xs text-muted-foreground">
                This review is valid until {formatDateTime(data.expires_at)}. If the customer's data changes first, you will be asked to review again.
              </p>
              <div ref={box} tabIndex={-1} className="mt-3 space-y-3">
                {(stale || status !== "idle") && <ActionNote action={approve} text={status === "idle" && approve.message ? "Your approval has not gone through so far. Review again before you approve." : undefined} />}
                {stale && !confirming && !approve.message && <Alert tone="warning">These are still the old counts. Review again before you approve.</Alert>}
                {confirming ? (
                  <ConfirmPanel
                    title={data.deferred ? "Approve this request?" : "Erase this customer's data?"}
                    confirmLabel={data.deferred ? "Approve" : "Erase now"}
                    confirmVariant={data.deferred ? "solid" : "danger"}
                    busy={approve.busy}
                    busyLabel={busyWords(status)}
                    data-testid="pq-confirm"
                    onCancel={() => setConfirming(false)}
                    onConfirm={() => {
                      setRefusedReview(data); // cleared by the next review
                      approve.reset();
                      void approve.start(data).then(() => setConfirming(false));
                    }}
                  >
                    {data.deferred
                      ? "Nothing is erased while the reason above applies."
                      : "The listed items are removed and cannot be restored. The kept records stay."}
                  </ConfirmPanel>
                ) : status === "unknown" ? (
                  <Button variant="outline" onClick={() => void approve.recheck()}>
                    Check again
                  </Button>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    {stale && (
                      <Button variant="outline" loading={review.refreshing} busyLabel="Reviewing…" onClick={() => void reviewAgain()}>
                        Review again
                      </Button>
                    )}
                    <Button variant="outline" onClick={() => setConfirming(true)} disabled={stale || rejecting}>
                      {data.deferred ? "Approve and keep waiting" : "Approve erasure"}
                    </Button>
                  </div>
                )}
              </div>
              <RejectRequest itemId={item.id} onDone={onDone} blocked={approving} onBusy={setRejecting} />
            </>
          );
        }}
      </Section>
    </Card>
  );
}

/** The two lists of counts, the note and the buttons, at their real size. */
function ReviewSkeleton() {
  return (
    <SkeletonGroup label="Checking what would be erased…">
      <div className="mt-10 grid gap-6 sm:grid-cols-2">
        {[6, 9].map((rows) => (
          <div key={rows} className="space-y-2">
            {Array.from({ length: rows + 1 }, (_, i) => (
              <Skeleton key={i} className="h-5" />
            ))}
          </div>
        ))}
      </div>
      <Skeleton className="mt-4 h-4 w-3/4" />
      <Skeleton className="mt-3 h-9 w-36" />
    </SkeletonGroup>
  );
}

export function PrivacyRequestsPage() {
  const queue = useApi(() => api.privacyQueue(), []);
  const { data } = queue;
  const [open, setOpen] = useState<PrivacyQueueItem | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [deciding, setDeciding] = useState(false);
  const said = useRef<HTMLDivElement>(null);
  const [refreshing, refresh] = useRetry(queue.reload);
  const target = useHashTarget(Boolean(data && data.items.length));
  useEffect(() => {
    if (outcome) said.current?.focus();
  }, [outcome]);

  return (
    <>
      <PageHeader
        title="Privacy requests"
        subtitle="Erasure requests waiting for a decision. We aim to answer each one within"
        highlight={data ? `${data.target_days} days` : "our target"}
        actions={
          <Button type="button" variant="quiet" loading={refreshing} busyLabel="Refreshing…" onClick={refresh}>
            Refresh
          </Button>
        }
      />
      {outcome && (
        <div ref={said} tabIndex={-1} className="mb-4">
          <Alert tone={outcome.tone}>{outcome.text}</Alert>
        </div>
      )}
      {open ? (
        <Review
          key={open.id}
          item={open}
          onBusy={setDeciding}
          onClose={() => {
            document.getElementById(`request-${open.id}`)?.focus();
            setOpen(null);
          }}
          onDone={(o) => {
            setOpen(null);
            setOutcome(o);
            void queue.reload();
          }}
        />
      ) : null}
      {data?.truncated ? (
        <div className="mb-4">
          <Alert tone="warning">Showing the oldest {data.items.length} requests. More are waiting; finish these to see them.</Alert>
        </div>
      ) : null}
      <Section
        state={queue}
        what="the privacy requests"
        skeleton={<SkeletonRows rows={4} rowClassName="h-16" label="Loading privacy requests…" />}
        isEmpty={(d) => d.items.length === 0}
        empty={
          <EmptyState level={2} title="No open privacy requests">
            Requests that are withdrawn, rejected or completed leave this list.
          </EmptyState>
        }
      >
        {(d) => (
          <ScrollRegion label="Privacy requests table">
            <table className={tableClass}>
              <caption className="sr-only">Open erasure requests, oldest first</caption>
              <thead>
                <tr>
                  {["Customer", "Stage", "Received", "Target date", "Time left", "Why waiting"].map((h) => (
                    <th key={h} scope="col" className={thClass}>
                      {h}
                    </th>
                  ))}
                  <th scope="col" className={thClass}>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {d.items.map((item) => (
                  <tr key={item.id} id={`request-${item.id}`} tabIndex={-1} className={target === `request-${item.id}` ? hashTargetClass : undefined}>
                    <th scope="row" className={`${tdClass} ${numClass} text-left font-normal`}>
                      {item.customer_ref}
                    </th>
                    <td className={tdClass}>
                      <Badge tone={item.stage === "deferred" ? "warning" : "neutral"}>{item.stage === "deferred" ? "Deferred" : "Received"}</Badge>
                    </td>
                    <td className={tdClass}>{formatDateTime(item.received_at)}</td>
                    <td className={tdClass}>{formatDateTime(item.target_at)}</td>
                    <td className={tdClass}>
                      <Badge tone={item.overdue ? "danger" : "muted"}>{daysLeftText(item)}</Badge>
                    </td>
                    <td className={tdClass}>{item.reason ?? "Not waiting"}</td>
                    <td className={tdClass}>
                      <Button
                        variant="outline"
                                                disabled={deciding || open?.id === item.id}
                        onClick={() => {
                          setOutcome(null);
                          setOpen(item);
                        }}
                      >
                        Review
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        )}
      </Section>
    </>
  );
}
