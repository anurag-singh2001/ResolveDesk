import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { PendingApproval } from "../api/types";
import { conflictKind, readStanding } from "../lib/approvals";
import type { Standing } from "../lib/approvals";
import { formatDateTime, humanize } from "../lib/format";
import { formatPaise, parseRupeesToPaise } from "../lib/money";
import type { CheckResult } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { RULES_LOADING, SETTLED, useFocusAfter, useProposalAction } from "../lib/useProposalAction";
import type { ProposalPart } from "../lib/useProposalAction";
import { ConfirmPanel } from "./ConfirmPanel";
import { ActionMessage, CheckingNote, StandingNotice } from "./ProposalOutcome";
import { Skeleton, SkeletonGroup } from "./states";
import { Alert, Button, ErrorState, Field, inputClass, useInvalidFocus } from "./ui";

export const WAITING_FOR_CUSTOMER = "Waiting for the customer";

/** True while the customer is being asked: the proposal can't be approved until they answer. */
export function isWaitingForCustomer(p: Pick<PendingApproval, "offer">): boolean {
  return p.offer?.state === "open";
}

type AskBody = { action: string; amount_paise: number }[];
/** `as` is "sent" when the question the customer has is the one this person sent. */
type Outcome = { how: "asked"; as: "sent" | "different" } | { how: "read"; standing: Exclude<Standing, { state: "pending" }> };

/** The saved question names a kind where the request names an action. */
function sameQuestion(sent: AskBody, saved: NonNullable<PendingApproval["offer"]>): boolean {
  const key = (kind: string, paise: number) => `${kind} ${paise}`;
  const mine = sent.map((o) => key(o.action === "refund" ? "refund" : "voucher", o.amount_paise)).sort();
  const theirs = saved.options.map((o) => key(o.kind, o.amount_paise)).sort();
  return mine.length === theirs.length && mine.every((k, i) => k === theirs[i]);
}

export const DIFFERENT_QUESTION =
  "A question is already with the customer, but its options are not the ones you sent. We got no answer to your request, so check the options before you do anything else.";

/**
 * An approver puts two options to the customer, then reviews the answer (S8.10). The server
 * owns which options and amounts the rules allow and re-checks everything; the rupee fields
 * only ask for an amount at or below the maximum shown. Nothing is paid by asking.
 */
export function AskCustomer({ onAsked, ...part }: ProposalPart & { onAsked: () => void }) {
  const [different, setDifferent] = useState(false);
  const notice = useRef<HTMLDivElement>(null);
  // The form this came from is about to go, and focus with it.
  useEffect(() => {
    if (different) notice.current?.focus();
  }, [different]);
  return (
    <>
      {different && (
        <div ref={notice} tabIndex={-1} className="mb-3">
          <Alert tone="info">{DIFFERENT_QUESTION}</Alert>
        </div>
      )}
      <Question
        {...part}
        onAsked={(as) => {
          setDifferent(as === "different");
          onAsked();
        }}
      />
    </>
  );
}

function Question({ onAsked, ...part }: ProposalPart & { onAsked: (as: "sent" | "different") => void }) {
  const { proposal } = part;
  const [open, setOpen] = useState(false);

  if (proposal.offer?.state === "open") {
    return (
      <section aria-label="Waiting for the customer" className="space-y-2 rounded-lg border border-border p-3">
        <h3 className="font-montserrat text-sm font-semibold text-foreground">{WAITING_FOR_CUSTOMER}</h3>
        <p className="text-sm text-foreground">
          The customer was asked to choose between {proposal.offer.options.map((o) => `${humanize(o.kind).toLowerCase()} of ${formatPaise(o.amount_paise)}`).join(" and ")}.
          This proposal can't be approved until they answer or the time runs out ({formatDateTime(proposal.offer.expires_at)}).
        </p>
        <p className="text-xs text-muted-foreground">Nothing has been paid. You can still reject the proposal.</p>
      </section>
    );
  }
  if (proposal.offer?.state === "expired") {
    return (
      <Alert tone="info">
        <p className="font-medium">The customer did not answer.</p>
        <p className="mt-1">The question ran out of time, so this proposal is yours to decide.</p>
      </Alert>
    );
  }
  return open ? (
    <AskForm {...part} onAsked={onAsked} onClose={() => setOpen(false)} />
  ) : (
    <Button variant="outline" className="min-h-11 sm:min-h-9" onClick={() => setOpen(true)}>
      Ask the customer
    </Button>
  );
}

function AskForm({ proposal, version, blocked, onEngage, onSettled, onStale, onAsked, onClose }: ProposalPart & { onAsked: (as: "sent" | "different") => void; onClose: () => void }) {
  const id = proposal.proposal_id;
  const suggestion = useApi(() => api.askSuggestion(id), []);
  const sug = suggestion.data;
  // Old options are not shown as current: a failed re-read counts as a failed read.
  const loadError = suggestion.error ?? suggestion.refreshError;
  const off = blocked ?? (suggestion.refreshing ? RULES_LOADING : null);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<{ code: string; text: string } | null>(null);
  const { formRef, focusInvalid } = useInvalidFocus<HTMLElement>();
  const review = useRef<HTMLButtonElement>(null);

  const step = useProposalAction<AskBody, Outcome>({
    version,
    blocked: off,
    onEngage,
    onSettled,
    onStale: () => {
      onStale();
      void suggestion.reload();
    },
    onDone: (result) => (result.how === "asked" ? onAsked(result.as) : onSettled()),
    run: async (body) => {
      await api.askCustomer(id, body);
      return { how: "asked", as: "sent" };
    },
    check: async (body): Promise<CheckResult<Outcome>> => {
      const standing = await readStanding(proposal);
      if (standing.state !== "pending") return { outcome: "done", result: { how: "read", standing } };
      // A proposal gets at most one question, so any question means there is nothing left to send.
      const { offer } = standing.proposal;
      return offer ? { outcome: "done", result: { how: "asked", as: sameQuestion(body, offer) ? "sent" : "different" } } : { outcome: "not_done" };
    },
    // Apart from the two known conflicts, the server answers in a sentence written for staff.
    describe: (err) => (conflictKind(err) === "other" && err instanceof ApiError && typeof err.detail === "string" ? err.detail : undefined),
  });

  const box = useFocusAfter(step);
  if (step.result?.how === "read") {
    return (
      <div ref={box} tabIndex={-1}>
        <StandingNotice standing={step.result.standing} caseId={proposal.case_id} />
      </div>
    );
  }
  if (step.result?.as === "different") {
    return <div ref={box} tabIndex={-1} />; // AskCustomer says it, above the question itself
  }
  if (step.result) {
    return (
      <div ref={box} tabIndex={-1}>
        <Alert tone="success">
          <p className="font-medium">{WAITING_FOR_CUSTOMER}.</p>
          <p className="mt-1">The customer can see the two options. Nothing is paid. Another authorized team member must approve their choice.</p>
        </Alert>
      </div>
    );
  }

  const textOf = (o: { code: string; amount_paise: number }) => texts[o.code] ?? (o.amount_paise / 100).toFixed(2).replace(/\.00$/, "");

  function openConfirm() {
    if (!sug) return;
    const body: AskBody = [];
    for (const o of sug.options) {
      const amount = parseRupeesToPaise(textOf(o));
      if (amount === null || amount <= 0 || amount > o.amount_paise) {
        const text =
          amount === null || amount <= 0
            ? "Enter each amount in rupees, for example 180.50."
            : `The most you can offer as ${humanize(o.action).toLowerCase()} is ${formatPaise(o.amount_paise)}.`;
        setProblem({ code: o.code, text });
        return focusInvalid();
      }
      body.push({ action: o.action, amount_paise: amount });
    }
    setProblem(null);
    step.ask(body);
  }

  const notAllowed = sug !== undefined && loadError == null && !sug.can_ask;
  const locked = step.settled || step.status === "unknown";
  const usable = sug && loadError == null && !notAllowed && !step.settled;

  return (
    <div ref={box} tabIndex={-1}>
      <section ref={formRef} aria-label="Ask the customer" className="space-y-3 rounded-lg border border-border p-3">
        <h3 className="font-montserrat text-sm font-semibold text-foreground">Ask the customer</h3>
        <p className="text-xs text-muted-foreground">
          Check the policy above first. The customer can choose either option. You can review their choice, but another authorized team member must approve it.
          Asking pays nothing and the customer is not promised anything.
        </p>
        {suggestion.loading && (
          <SkeletonGroup label="Working out what the rules allow…" className="space-y-3">
            <Skeleton className="h-20" />
            <Skeleton className="h-20" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-9 w-40" />
          </SkeletonGroup>
        )}
        {loadError != null &&
          (conflictKind(loadError) === "settled" ? (
            <Alert tone="warning">{SETTLED}</Alert>
          ) : (
            <ErrorState title="We couldn't load the options." error={loadError} onRetry={suggestion.reload} />
          ))}
        {notAllowed && <Alert tone="warning">{sug.blocked_reason}</Alert>}
        {usable && (
          <fieldset disabled={step.busy || locked} className="min-w-0 space-y-3">
            {sug.options.map((o, i) => (
              <Field
                key={o.code}
                label={`${humanize(o.action)} (₹)`}
                htmlFor={`ask-amount-${i}`}
                hint={`Up to ${formatPaise(o.amount_paise)} (the most the rules allow).`}
                error={problem?.code === o.code ? problem.text : null}
              >
                <input
                  id={`ask-amount-${i}`}
                  inputMode="decimal"
                  className={inputClass}
                  value={textOf(o)}
                  onChange={(e) => {
                    setTexts({ ...texts, [o.code]: e.target.value });
                    setProblem(null);
                    step.cancel();
                  }}
                />
              </Field>
            ))}
            <p className="text-xs text-muted-foreground">The customer has {sug.answer_days} days to answer.</p>
          </fieldset>
        )}
        <ActionMessage action={step} caseId={proposal.case_id} />
        {step.asking && sug ? (
          <ConfirmPanel
            title={`Ask the customer to choose between ${step.asking.map((o) => `${humanize(o.action).toLowerCase()} of ${formatPaise(o.amount_paise)}`).join(" and ")}?`}
            confirmLabel="Yes, ask the customer"
            busy={step.busy}
            onConfirm={step.send}
            onCancel={step.cancel}
            returnFocusRef={review}
          >
            The proposal can't be approved until they answer or {sug.answer_days} days pass.
            <CheckingNote status={step.status} />
          </ConfirmPanel>
        ) : (
          !locked && (
            <>
              {usable && off && <p className="text-sm text-muted-foreground">{off}</p>}
              <div className="flex flex-wrap items-center gap-2">
                {usable && (
                  <Button ref={review} variant="outline" className="min-h-11 sm:min-h-9" disabled={off !== null} onClick={openConfirm}>
                    Review question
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
