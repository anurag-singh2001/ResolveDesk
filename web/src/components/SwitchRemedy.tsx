import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import type { SwitchAlternative, SwitchResponse } from "../api/types";
import { useAuth } from "../auth/session";
import { conflictKind, readStanding } from "../lib/approvals";
import type { Standing } from "../lib/approvals";
import { humanize } from "../lib/format";
import { formatPaise, parseRupeesToPaise } from "../lib/money";
import type { CheckResult } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { RULES_LOADING, SETTLED, useFocusAfter, useProposalAction } from "../lib/useProposalAction";
import type { ProposalPart } from "../lib/useProposalAction";
import { ConfirmPanel } from "./ConfirmPanel";
import { ActionMessage, CheckingNote, StandingNotice } from "./ProposalOutcome";
import { Skeleton, SkeletonGroup } from "./states";
import { Alert, Button, ErrorState, Field, inputClass, useInvalidFocus } from "./ui";

interface SwitchBody {
  action: string;
  amount_paise: number;
  approve: boolean;
  note: string;
  self_approve_reason?: string;
}

/** From the server's answer, or from a later read when that answer was lost. */
type Outcome = { how: "answer"; response: SwitchResponse } | { how: "read"; standing: Exclude<Standing, { state: "pending" }> };

type Problem = { field: "remedy" | "amount" | "note"; text: string };

/**
 * An approver switches a pending proposal to another remedy the rules allow (S7.10). The
 * server owns the ranges and re-checks everything; what is typed here is only a request.
 * Opens lazily, so the page costs nothing until someone asks.
 */
export function SwitchRemedy(props: ProposalPart) {
  const [open, setOpen] = useState(false);
  return open ? (
    <SwitchForm {...props} onClose={() => setOpen(false)} />
  ) : (
    <Button variant="outline" className="min-h-11 sm:min-h-9" onClick={() => setOpen(true)}>
      Switch remedy
    </Button>
  );
}

function SwitchForm({ proposal, version, blocked, onEngage, onSettled, onStale, onClose }: ProposalPart & { onClose: () => void }) {
  const id = proposal.proposal_id;
  const options = useApi(() => api.alternatives(id), []);
  const alts = options.data;
  // Old ranges are not shown as current: a failed re-read counts as a failed read.
  const loadError = options.error ?? options.refreshError;
  const off = blocked ?? (options.refreshing ? RULES_LOADING : null);
  const [picked, setPicked] = useState("");
  const [amountText, setAmountText] = useState("");
  const [note, setNote] = useState("");
  const [approve, setApprove] = useState(false);
  const [ownReason, setOwnReason] = useState("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const { formRef, focusInvalid } = useInvalidFocus<HTMLElement>();
  const review = useRef<HTMLButtonElement>(null);
  const { me } = useAuth();
  const isOwner = me?.role === "hq_owner";

  const step = useProposalAction<SwitchBody, Outcome>({
    version,
    blocked: off,
    onEngage,
    onSettled,
    onStale: () => {
      onStale();
      void options.reload();
    },
    onDone: onSettled,
    run: async (body) => ({ how: "answer", response: await api.switchRemedy(id, body) }),
    check: async (body): Promise<CheckResult<Outcome>> => {
      const standing = await readStanding(proposal);
      if (standing.state === "pending") return { outcome: "not_done" };
      if (standing.state === "replaced") {
        const { by } = standing;
        // Written by this person, and exactly what was sent: this is the switch, not a guess.
        if (by.staff_review?.proposed_by_me && !by.staff_review.customer_chose && by.action === body.action && by.amount_paise === body.amount_paise) {
          const response: SwitchResponse = {
            old_proposal_id: id,
            proposal_id: by.proposal_id,
            action: by.action,
            amount_paise: by.amount_paise,
            decision: null,
            // As the server words it: above an outlet's limit, unless this person is HQ already.
            waiting_for: by.checks?.needs_hq === true && !isOwner ? "hq_owner" : "second_person",
            expires_at: null,
            execution: "none",
          };
          return { outcome: "done", result: { how: "answer", response } };
        }
      }
      return { outcome: "done", result: { how: "read", standing } };
    },
  });

  const action = picked || alts?.alternatives[0]?.action || "";
  const choice: SwitchAlternative | undefined = alts?.alternatives.find((a) => a.action === action);
  const amount = parseRupeesToPaise(amountText);
  const overYourLimit = !!choice && amount !== null && amount > choice.you_can_approve_up_to_paise;

  function findProblem(): Problem | null {
    if (!choice) return { field: "remedy", text: "Choose a remedy." };
    if (amount === null || amount <= 0) return { field: "amount", text: "Enter an amount in rupees, for example 180.50." };
    if (amount < choice.min_paise || amount > choice.max_paise)
      return { field: "amount", text: `The amount must be between ${formatPaise(choice.min_paise)} and ${formatPaise(choice.max_paise)}.` };
    if ((amount - choice.min_paise) % choice.step_paise !== 0) return { field: "amount", text: `The amount must be in steps of ${formatPaise(choice.step_paise)}.` };
    if (alts && choice.action === alts.current_action && amount === alts.current_amount_paise)
      return { field: "amount", text: "That is already the proposed remedy." };
    if (!note.trim()) return { field: "note", text: "Say why you are switching. It is saved in the audit trail." };
    return null;
  }

  function openConfirm() {
    const p = findProblem();
    setProblem(p);
    if (p || !choice || amount === null) return focusInvalid();
    step.ask({
      action: choice.action,
      amount_paise: amount,
      approve: approve && !overYourLimit,
      note: note.trim(),
      ...(isOwner && approve && ownReason.trim() ? { self_approve_reason: ownReason.trim() } : {}),
    });
  }

  /** The confirm step names what is sent, so changing a field closes it. */
  function edit(change: () => void) {
    change();
    setProblem(null);
    step.cancel();
  }

  const box = useFocusAfter(step);
  if (step.result?.how === "read") {
    return (
      <div ref={box} tabIndex={-1}>
        <StandingNotice standing={step.result.standing} caseId={proposal.case_id} />
      </div>
    );
  }
  if (step.result) {
    const result = step.result.response;
    return (
      <div ref={box} tabIndex={-1}>
        <Alert tone="success">
          <p className="font-medium">Remedy switched.</p>
          <p className="mt-1">
            {humanize(result.action)} of {formatPaise(result.amount_paise)} replaces the old proposal.{" "}
            {result.decision === "approved"
              ? result.self_approved === "owner_override"
                ? "It is approved on your override, and the override is recorded."
                : "It is approved."
              : result.waiting_for === "hq_owner"
                ? "It is above what you can approve, so it waits for a senior approver."
                : result.waiting_for === "second_person"
                  ? "You made this proposal, so a different approver has to approve it."
                  : "It now waits for a decision."}
            {result.decision === "approved" && result.execution === "queued" && " It is queued: nothing is confirmed until the case shows it."}
          </p>
          {result.decision === "approved" ? (
            // Decided, so it is no longer in the list the approval page reads.
            <Link to={`/cases/${proposal.case_id}`} className="mt-2 inline-flex min-h-6 items-center font-medium underline">
              Open the case
            </Link>
          ) : (
            <Link to={`/approvals/${result.proposal_id}`} className="mt-2 inline-flex min-h-6 items-center font-medium underline">
              Open the new proposal
            </Link>
          )}
        </Alert>
      </div>
    );
  }

  const none = alts !== undefined && alts.alternatives.length === 0;
  const locked = step.settled || step.status === "unknown";
  const usable = alts && loadError == null && !none && !step.settled;

  return (
    <div ref={box} tabIndex={-1}>
      <section ref={formRef} aria-label="Switch remedy" className="space-y-3 rounded-lg border border-border p-3">
        <h3 className="font-montserrat text-sm font-semibold text-foreground">Switch remedy</h3>
        {options.loading && (
          <SkeletonGroup label="Loading the remedies you can switch to…" className="space-y-3">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
            <Skeleton className="h-16" />
            <Skeleton className="h-24" />
            <Skeleton className="h-9 w-40" />
          </SkeletonGroup>
        )}
        {loadError != null &&
          (conflictKind(loadError) === "settled" ? (
            <Alert tone="warning">{SETTLED}</Alert>
          ) : (
            <ErrorState title="We couldn't load the other remedies." error={loadError} onRetry={options.reload} />
          ))}
        {none && loadError == null && <p className="text-sm text-muted-foreground">No other remedy is allowed for this case.</p>}
        {usable && (
          <fieldset disabled={step.busy || locked} className="min-w-0 space-y-3">
            <fieldset>
              <legend className="text-sm font-medium text-foreground">Remedy</legend>
              <div className="mt-1.5 space-y-1.5">
                {alts.alternatives.map((a) => (
                  <label key={a.action} className="flex min-h-11 items-start gap-2 text-sm text-foreground">
                    <input
                      type="radio"
                      name="switch-action"
                      className="mt-0.5 h-4 w-4 shrink-0 accent-current"
                      checked={action === a.action}
                      onChange={() => edit(() => setPicked(a.action))}
                    />
                    <span>
                      {humanize(a.action)}
                      <span className="block text-xs text-muted-foreground">
                        Between {formatPaise(a.min_paise)} and {formatPaise(a.max_paise)}
                        {a.needs_hq_above_paise !== null && `; above ${formatPaise(a.needs_hq_above_paise)} needs HQ`}
                      </span>
                      {a.replaces_refund_paise != null && (
                        <span className="block text-xs text-muted-foreground">
                          {a.max_paise > a.replaces_refund_paise
                            ? `In place of a refund of ${formatPaise(a.replaces_refund_paise)}, so it can be worth up to ${formatPaise(a.max_paise)}. Above ${formatPaise(a.replaces_refund_paise)}, a different approver decides.`
                            : `In place of a refund of ${formatPaise(a.replaces_refund_paise)}, so it cannot be worth more than that refund.`}
                        </span>
                      )}
                    </span>
                  </label>
                ))}
              </div>
              {problem?.field === "remedy" && <p role="alert" className="mt-1.5 text-body text-red-700 dark:text-red-400">{problem.text}</p>}
            </fieldset>
            <Field label="Amount (₹)" htmlFor="switch-amount" error={problem?.field === "amount" ? problem.text : null}>
              <input
                id="switch-amount"
                inputMode="decimal"
                className={inputClass}
                value={amountText}
                onChange={(e) => edit(() => setAmountText(e.target.value))}
              />
            </Field>
            <Field label="Why are you switching?" htmlFor="switch-note" hint="Saved with the change in the audit trail." error={problem?.field === "note" ? problem.text : null}>
              <textarea id="switch-note" rows={2} maxLength={500} className={inputClass} value={note} onChange={(e) => edit(() => setNote(e.target.value))} />
            </Field>
            <label className="flex min-h-11 items-center gap-2 text-sm text-foreground sm:min-h-6">
              <input type="checkbox" className="h-4 w-4 shrink-0 accent-current" checked={approve} onChange={(e) => edit(() => setApprove(e.target.checked))} />
              <span>Approve it now as well</span>
            </label>
            {approve && (
              <p className="text-xs text-muted-foreground">
                You are the author of the new proposal, so you can approve it yourself only when it is a smaller amount or a
                voucher in place of a refund. Otherwise a different approver decides.
              </p>
            )}
            {approve && isOwner && (
              <Field
                label="Reason for approving it yourself"
                htmlFor="switch-own-reason"
                hint="Only if there is nobody else to approve, and only up to a small limit. It is recorded and reviewed."
              >
                <textarea id="switch-own-reason" rows={2} maxLength={500} className={inputClass} value={ownReason} onChange={(e) => edit(() => setOwnReason(e.target.value))} />
              </Field>
            )}
            {approve && overYourLimit && (
              <Alert tone="warning">That amount is over your approval limit, so it will be created and wait for a senior approver.</Alert>
            )}
          </fieldset>
        )}
        <ActionMessage action={step} caseId={proposal.case_id} />
        {step.asking && alts ? (
          <ConfirmPanel
            title={`Replace ${humanize(alts.current_action).toLowerCase()} of ${formatPaise(alts.current_amount_paise)} with ${humanize(step.asking.action).toLowerCase()} of ${formatPaise(step.asking.amount_paise)}${step.asking.approve ? " and approve it" : ""}?`}
            confirmLabel="Yes, switch"
            busy={step.busy}
            onConfirm={step.send}
            onCancel={step.cancel}
            returnFocusRef={review}
          >
            The old proposal can no longer be approved.
            <CheckingNote status={step.status} />
          </ConfirmPanel>
        ) : (
          !locked && (
            <>
              {usable && off && <p className="text-sm text-muted-foreground">{off}</p>}
              <div className="flex flex-wrap items-center gap-2">
                {usable && (
                  <Button ref={review} variant="outline" className="min-h-11 sm:min-h-9" disabled={off !== null} onClick={openConfirm}>
                    Review switch
                  </Button>
                )}
                <Button variant="quiet" className="min-h-11 sm:min-h-8" onClick={onClose}>
                  {usable ? "Cancel" : "Close"}
                </Button>
              </div>
            </>
          )
        )}
      </section>
    </div>
  );
}
