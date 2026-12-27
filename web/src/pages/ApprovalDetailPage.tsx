import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { DecisionResponse, PendingApproval } from "../api/types";
import { useAuth } from "../auth/session";
import { AskCustomer, isWaitingForCustomer } from "../components/AskCustomer";
import { RiskBadge } from "../components/badges";
import { CaseHistory } from "../components/CaseHistory";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { RemedyBasis, SourceLinks } from "../components/DecisionSources";
import { PendingReview } from "../components/PendingReview";
import { ActionMessage, CheckingNote, StandingNotice } from "../components/ProposalOutcome";
import { Skeleton, SkeletonCard, SkeletonGroup, Updating, useOnline } from "../components/states";
import { SwitchRemedy } from "../components/SwitchRemedy";
import { Alert, Badge, Button, Card, Dl, EmptyState, ErrorState, Field, PageHeader, inputClass, useRetry } from "../components/ui";
import { EXPIRED_TEXT, checkLabel, durationLabel, isExpired, isPassFailCheck, orderSourceLabel } from "../lib/approvalLabels";
import { decidedText } from "../lib/decided";
import { LIST_LIMIT, describeChanges, differs, readStanding, voucherAboveOrder } from "../lib/approvals";
import type { Standing } from "../lib/approvals";
import { age, categoryLabel, formatDateTime, humanize } from "../lib/format";
import { formatPaise } from "../lib/money";
import type { CheckResult } from "../lib/useAction";
import { useHeadingAfterRetry } from "../lib/usePageArrival";
import { useApi } from "../lib/useApi";
import { STILL_WAITING, useFocusAfter, useProposalAction } from "../lib/useProposalAction";
import type { Engaged, ProposalPart } from "../lib/useProposalAction";

export const NEEDS_SENIOR = "This is over your approval limit or outside your outlets, so it needs a senior approver.";
export const OWN_PROPOSAL = "You proposed this remedy, so someone else must approve it.";
export const OFFLINE = "You're offline, so nothing can be sent. Your note is kept.";
export const STALE =
  "We couldn't get the latest details, so these may be out of date. Deciding is off until they load again. Your note is kept.";

const linkClass = "font-medium text-foreground underline underline-offset-2 transition-colors duration-base hover:text-brand";

type Decision = "approved" | "rejected";
interface DecideBody {
  decision: Decision;
  note: string | null;
  /** What was on screen when the confirm step opened. */
  of: PendingApproval;
}
/** From the server's answer, or from a later read when that answer was lost. */
type DecideOutcome = { how: "answer"; response: DecisionResponse } | { how: "read"; standing: Exclude<Standing, { state: "pending" }> };

/** Stored reasons from the rule path start with "deterministic rule: "; people don't need that. */
export function plainReason(reason: string | null | undefined): string {
  const text = (reason ?? "").replace(/^deterministic rule:\s*/i, "").trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "-";
}

/** What an approval has set in motion. Queued is not paid: only the provider's answer is. */
function approvedText(action: string, execution: string): string {
  if (execution !== "queued") return "The decision is saved. The case page shows what happens next.";
  return action === "refund"
    ? "The refund is approved and queued. Nothing is confirmed yet: the case shows it as confirmed only once the provider confirms it."
    : `The ${humanize(action).toLowerCase()} is approved and queued. Nothing is confirmed yet: the case page shows its progress.`;
}

/** For a proposal that is not waiting: who decided it, if someone has and this person may see it. */
function WhoDecided({ proposalId }: { proposalId: string }) {
  const { data, loading, error, reload } = useApi(() => api.decision(proposalId), [proposalId]);
  const [retrying, retry] = useRetry(reload);
  if (loading || retrying) return <>Checking who decided…</>;
  if (error && !(error instanceof ApiError && error.status === 404)) {
    return (
      <>
        We couldn't check who decided.{" "}
        <button type="button" onClick={retry} className={linkClass}>
          Try again
        </button>
      </>
    );
  }
  if (!data) return <>It may already have been decided, or it's outside your outlets.</>;
  return (
    <>
      {decidedText(data)}{" "}
      <Link to={`/cases/${data.case_id}`} className={linkClass}>
        Open the case
      </Link>
    </>
  );
}

function DecisionPanel({ proposal, version, blocked, onRetry, onEngage, onSettled, onStale }: ProposalPart & { onRetry?: () => unknown }) {
  const [note, setNote] = useState("");
  const [retrying, retry] = useRetry(onRetry);
  const { me } = useAuth();
  // The button that opened the confirm step goes away with it, so point at its replacement.
  const opener = useRef<HTMLButtonElement>(null);
  const [last, setLast] = useState<Decision>("approved");

  const step = useProposalAction<DecideBody, DecideOutcome>({
    version,
    blocked,
    onEngage,
    onSettled,
    onStale,
    onDone: onSettled,
    run: async (body) => ({ how: "answer", response: await api.decide(proposal.proposal_id, body.decision, body.note) }),
    check: async (): Promise<CheckResult<DecideOutcome>> => {
      const standing = await readStanding(proposal);
      return standing.state === "pending" ? { outcome: "not_done" } : { outcome: "done", result: { how: "read", standing } };
    },
    describe: (err) =>
      err instanceof ApiError && err.status === 403 ? (/you proposed/i.test(err.message) ? OWN_PROPOSAL : NEEDS_SENIOR) : undefined,
  });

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
    const approved = result.decision === "approved";
    return (
      <div ref={box} tabIndex={-1}>
        <Alert tone={approved ? "success" : "info"}>
          <p className="font-medium">{approved ? "Approved." : "Rejected."}</p>
          <p className="mt-1">{approved ? approvedText(proposal.action, result.execution) : "The customer's case will show that no remedy was approved."}</p>
          {approved && <ApprovalExpiry expiresAt={result.expires_at} />}
          <Link to={`/cases/${proposal.case_id}`} className="mr-4 mt-2 inline-flex min-h-6 items-center font-medium underline underline-offset-2 hover:text-brand">
            Open the case
          </Link>
          <Link to="/queue" className="mt-2 inline-flex min-h-6 items-center font-medium underline underline-offset-2 hover:text-brand">
            Back to approvals
          </Link>
        </Alert>
      </div>
    );
  }

  const waiting = isWaitingForCustomer(proposal);
  const hqOnly = proposal.checks?.needs_hq === true && me?.role !== "hq_owner";
  const own = proposal.staff_review?.proposed_by_me === true;
  const cannotApprove = !proposal.eligible || own || hqOnly || waiting;
  const locked = step.settled || step.status === "unknown";

  function open(decision: Decision) {
    setLast(decision);
    step.ask({ decision, note: note.trim() || null, of: proposal });
  }

  const asking = step.asking;
  return (
    <div ref={box} tabIndex={-1} className="space-y-4">
      <ActionMessage action={step} caseId={proposal.case_id} />
      {!locked && (
        <>
          {waiting && <Alert tone="info">{STILL_WAITING}</Alert>}
          {hqOnly && <Alert tone="warning">This amount requires HQ approval.</Alert>}
          {own && <Alert tone="info">{OWN_PROPOSAL}</Alert>}
          {!proposal.eligible && <Alert tone="warning">The checks did not pass, so this can't be approved. You can still reject it.</Alert>}
          <Field label="Note (optional)" htmlFor="decision-note" hint="Saved with your decision in the audit trail.">
            <textarea
              id="decision-note"
              rows={2}
              maxLength={500}
              className={inputClass}
              value={note}
              readOnly={step.busy}
              onChange={(e) => {
                setNote(e.target.value);
                step.cancel(); // the confirm step holds the note as it was
              }}
            />
          </Field>
          {asking ? (
            <ConfirmPanel
              title={
                asking.decision === "approved"
                  ? `Approve ${humanize(asking.of.action).toLowerCase()} of ${formatPaise(asking.of.amount_paise)} for order ${asking.of.order_ref ?? ""}?`
                  : `Reject this ${humanize(asking.of.action).toLowerCase()}?`
              }
              confirmLabel={asking.decision === "approved" ? "Yes, approve" : "Yes, reject"}
              confirmVariant={asking.decision === "approved" ? "solid" : "danger"}
              busy={step.busy}
              onConfirm={step.send}
              onCancel={step.cancel}
              returnFocusRef={opener}
            >
              {step.status === "checking" ? <CheckingNote status={step.status} /> : null}
            </ConfirmPanel>
          ) : (
            <div className="space-y-2">
              {blocked && (
                <div role="status" className="text-sm text-yellow-700 dark:text-yellow-400">
                  <p>{blocked}</p>
                  {onRetry && (
                    <Button variant="outline" className="mt-2 min-h-11 sm:min-h-9" loading={retrying} busyLabel="Trying again…" onClick={retry}>
                      Try again
                    </Button>
                  )}
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button ref={last === "approved" ? opener : undefined} variant="solid" className="min-h-11 sm:min-h-9" onClick={() => open("approved")} disabled={cannotApprove || blocked !== null}>
                  Approve
                </Button>
                <Button ref={last === "rejected" ? opener : undefined} variant="outline" className="min-h-11 sm:min-h-9" onClick={() => open("rejected")} disabled={blocked !== null}>
                  Reject
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** The approval's expiry exactly as the server stamped it. Past it, the approval can't be used. */
export function ApprovalExpiry({ expiresAt }: { expiresAt: string | null | undefined }) {
  if (!expiresAt) return null;
  return isExpired(expiresAt) ? (
    <p className="mt-1 font-medium" data-testid="approval-expiry">{EXPIRED_TEXT}.</p>
  ) : (
    <p className="mt-1" data-testid="approval-expiry">Approval valid until {formatDateTime(expiresAt)}.</p>
  );
}

/** What the customer is shown on their case right now (the customer-safe status text from
 *  GET /cases/{id}), so the approver knows what has been said before deciding. */
function CustomerToldSoFar({ caseId }: { caseId: string }) {
  const c = useApi(() => api.caseStatus(caseId), [caseId]);
  const hidden = c.error instanceof ApiError && c.error.status === 404;
  return (
    <Card className="p-4 sm:p-5">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">What the customer has been told</h2>
      {c.loading ? (
        <SkeletonGroup className="mt-2 space-y-1">
          <Skeleton className="h-4" />
          <Skeleton className="h-4 w-3/5" />
        </SkeletonGroup>
      ) : c.error != null && !hidden ? (
        <div className="mt-2">
          <ErrorState title="We couldn't load what the customer was told." error={c.error} onRetry={c.reload} />
        </div>
      ) : c.data?.message ? (
        <p className="mt-2 whitespace-pre-wrap text-sm text-foreground" data-testid="customer-told">{c.data.message}</p>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">Not available.</p>
      )}
      <p className="mt-2 text-xs text-muted-foreground">The status text on the customer's case page, in their language.</p>
    </Card>
  );
}

function ReviewHistory({ caseId }: { caseId: string }) {
  const history = useApi(() => api.timeline(caseId), [caseId]);
  return <CaseHistory timeline={history} />;
}

function BackLink() {
  return (
    <Link to="/queue" className="mb-4 inline-flex min-h-6 items-center text-sm text-muted-foreground transition-colors duration-base hover:text-foreground">
      ← Cases to handle
    </Link>
  );
}

/** For the states with no proposal to name: the page still needs its heading. */
function Without({ children }: { children: ReactNode }) {
  return (
    <>
      <BackLink />
      <PageHeader title="Approval" />
      {children}
    </>
  );
}

/** The page's own shape, so that nothing jumps when the proposal arrives. */
function ApprovalSkeleton() {
  return (
    <>
      <BackLink />
      <SkeletonGroup label="Loading proposal…">
        <div className="mb-6 space-y-3">
          <Skeleton className="h-9 w-64" />
          <Skeleton className="h-6 w-96" />
        </div>
        <div className="mb-2 h-6" />
        <SkeletonCard lines={2} className="mb-4 h-28" />
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <SkeletonCard lines={2} className="h-36" />
            <SkeletonCard lines={2} className="h-32" />
            <SkeletonCard lines={5} className="h-60" />
            <SkeletonCard lines={4} className="h-56" />
            <SkeletonCard lines={6} className="h-72" />
          </div>
          <div className="space-y-6">
            <SkeletonCard lines={6} className="h-72" />
            <SkeletonCard lines={6} className="h-96" />
          </div>
        </div>
      </SkeletonGroup>
    </>
  );
}

/** Counts the re-reads that changed something an approver relies on, and says what. Worked out while
 * rendering, so the new details never show without it. */
function useChanges(p: PendingApproval | undefined): { version: number; changes: string[] } {
  const [state, setState] = useState({ seen: p, version: 0, changes: [] as string[] });
  if (p && p !== state.seen) {
    const changed = state.seen !== undefined && differs(state.seen, p);
    setState({
      seen: p,
      version: changed ? state.version + 1 : state.version,
      changes: changed ? describeChanges(state.seen!, p) : state.changes,
    });
  }
  return state;
}

export function ApprovalDetailPage() {
  const { proposalId = "" } = useParams();
  // Keyed: nothing typed, sent or remembered for one proposal may carry over to another.
  return <Approval key={proposalId} proposalId={proposalId} />;
}

type Part = "decide" | "ask" | "switch";

function Approval({ proposalId }: { proposalId: string }) {
  // There is no single-proposal endpoint in the contract, so read the queue and pick ours.
  const { data, error, loading, refreshing, refreshError, reload } = useApi(() => api.approvals(LIST_LIMIT), []);
  useHeadingAfterRetry({ loading, error });
  const online = useOnline();
  // The part that ended it. Once decided (or found already decided) the other parts are gone.
  const [settled, setSettled] = useState<Part | null>(null);
  const [engaged, setEngaged] = useState<{ part: Part; state: Engaged } | null>(null);
  // The list as it was when the customer was asked: until a newer one arrives, it is behind.
  const [askedOn, setAskedOn] = useState<typeof data>();

  const listed = data?.find((x) => x.proposal_id === proposalId);
  const [previous, setPrevious] = useState<PendingApproval>();
  if (listed && listed !== previous) setPrevious(listed);
  // A decision takes the proposal off the list, maybe before its answer reaches us. Whoever is
  // sending it keeps the page they are on.
  const held = settled !== null || engaged?.state === "sending";
  const p = listed ?? (held ? previous : undefined);
  const { version, changes } = useChanges(listed);

  const polling = p !== undefined && isWaitingForCustomer(p);
  useEffect(() => {
    if (held) return;
    const refresh = () => void reload();
    window.addEventListener("focus", refresh);
    window.addEventListener("online", refresh);
    const timer = polling ? window.setInterval(refresh, 15000) : undefined;
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("online", refresh);
      window.clearInterval(timer);
    };
  }, [reload, held, polling]);

  if (loading) return <ApprovalSkeleton />;
  if (error != null) return <Without><ErrorState title="We couldn't load this proposal." error={error} onRetry={reload} /></Without>;
  if (!p) {
    // An old list says nothing about now.
    if (refreshError != null) return <Without><ErrorState title="We couldn't check this proposal." error={refreshError} onRetry={reload} /></Without>;
    const replacement = previous ? data?.find((x) => x.case_id === previous.case_id) : undefined;
    if (replacement) return (
      <Without>
        <EmptyState level={2} title="This proposal was replaced" action={
          <Link className="inline-flex min-h-6 items-center underline" to={`/approvals/${replacement.proposal_id}`}>Review current proposal →</Link>
        }>
          {replacement.queue_reason === "customer_chose" ? "Customer chose" : "New proposal"} · {humanize(replacement.action)} {formatPaise(replacement.amount_paise)}
        </EmptyState>
      </Without>
    );
    const back = <Link to="/queue" className={`inline-flex min-h-6 items-center text-sm ${linkClass}`}>Back to approvals</Link>;
    return (
      <Without>
        {(data?.length ?? 0) >= LIST_LIMIT ? (
          <EmptyState level={2} title="We couldn't find this proposal" action={back}>
            Only the {LIST_LIMIT} proposals that have waited longest can be opened here, and this isn't one of them. It may still be waiting.
          </EmptyState>
        ) : (
          <EmptyState level={2} title={previous ? "This proposal is no longer waiting" : "This proposal isn't waiting for a decision"} action={back}>
            <WhoDecided proposalId={proposalId} />
          </EmptyState>
        )}
      </Without>
    );
  }

  const asked = askedOn !== undefined && askedOn === data;
  const stale = refreshError != null;
  const blocked = !online ? OFFLINE : stale ? STALE : asked ? "Loading the latest details…" : null;
  const part = (name: Part): ProposalPart => ({
    proposal: p,
    version,
    blocked,
    onEngage: (state) => setEngaged((now) => (state === "idle" ? (now?.part === name ? null : now) : { part: name, state })),
    onSettled: () => setSettled(name),
    onStale: () => void reload(),
  });
  /** One thing at a time: while one part asks or sends, the others cannot start. */
  const others = (name: Part) => engaged !== null && engaged.part !== name;
  const show = (name: Part) => settled === null || settled === name;

  // `checks` mixes pass/fail booleans with values (amounts, counts) and flags (needs_*):
  // only real checks get a tick or a cross; the rest are facts shown as values.
  const entries = Object.entries(p.checks ?? {});
  const checks = entries.filter(([k, v]) => isPassFailCheck(k, v));
  const facts = entries.filter(([k, v]) => !isPassFailCheck(k, v));
  const factValue = (k: string, v: unknown): string =>
    typeof v === "boolean" ? (v ? "Yes" : "No")
    : typeof v === "number" && k.endsWith("_paise") ? formatPaise(v)
    : String(v);

  const fairUseText = (c: PendingApproval["checks"]): string => {
    const n = c?.fair_use_grants_30d;
    const m = c?.fair_use_max_grants_30d;
    const counts = typeof n === "number" && typeof m === "number" ? `: ${n} grants in 30 days (limit ${m}).` : ".";
    return `Repeat claimant${counts} A person must decide.`;
  };

  return (
    <>
      <BackLink />
      <PageHeader
        title={`${humanize(p.action)} · ${formatPaise(p.amount_paise)}`}
        subtitle={
          <>
            {categoryLabel(p.category)} · order <span className="font-mono">{p.order_ref ?? "-"}</span>
            {p.location_name && <> · {p.location_name}</>}
            {orderSourceLabel(p.order_source) && <> · via {orderSourceLabel(p.order_source)}</>}
            {p.created_at && <> · waiting {age(p.created_at)}</>}
          </>
        }
        actions={<RiskBadge risk={p.risk} />}
      />
      <div className="mb-2">
        <Updating active={refreshing} error={settled ? null : refreshError} onRetry={reload} />
      </div>
      {p.staff_review && !settled && !isWaitingForCustomer(p) && (
        <Card className="mb-4 p-4">
          <PendingReview review={p.staff_review} action={p.action} amount={p.amount_paise} />
        </Card>
      )}
      {voucherAboveOrder(p) && !settled && (
        <div className="mb-4">
          <Alert tone="warning">
            <span data-testid="over-total-warning">
              This voucher ({formatPaise(p.amount_paise)}) is more than the order total ({formatPaise(p.order_total_paise)}), so it can't be approved. Reject it, or switch to a smaller remedy.
            </span>
          </Alert>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card className="p-4 sm:p-5">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Customer's message</h2>
            {p.customer_message ? (
              <blockquote className="mt-2 whitespace-pre-wrap border-l border-card-edge pl-3 text-sm text-foreground">{p.customer_message}</blockquote>
            ) : (
              <p className="mt-2 text-sm text-muted-foreground">Not available.</p>
            )}
            <Link to={`/cases/${p.case_id}?view=conversation`} className={`mt-4 inline-flex min-h-6 items-center text-sm ${linkClass}`}>
              View conversation →
            </Link>
          </Card>

          <CustomerToldSoFar key={`told-${settled}`} caseId={p.case_id} />

          <ReviewHistory key={JSON.stringify([p.queue_reason, settled])} caseId={p.case_id} />

          <Card className="p-4 sm:p-5">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Why this was proposed</h2>
            {/* The plain basis lines say it; the stored reason is engineer wording ("deterministic rule: ...") and shows only when there is no basis. */}
            {p.basis && p.basis.length > 0 ? (
              <RemedyBasis lines={p.basis} />
            ) : (
              <p className="mt-2 whitespace-pre-wrap text-sm text-foreground">{plainReason(p.reason)}</p>
            )}
            {p.sources && p.sources.length > 0 ? (
              <div className="mt-4">
                <h3 className="text-xs font-medium text-muted-foreground">Policy cited</h3>
                <SourceLinks sources={p.sources} showVersion />
                <p className="mt-2 text-xs text-muted-foreground">Policy text is reference only; the amount comes from the business rules, not from the text.</p>
              </div>
            ) : (
              p.citations && p.citations.length > 0 && (
              <div className="mt-4">
                <h3 className="text-xs font-medium text-muted-foreground">Policy cited</h3>
                <ul className="mt-2 flex flex-wrap gap-2" aria-label="Policy citations">
                  {p.citations.map((ct) => (
                    <li key={`${ct.doc_key}-${ct.section_ref}-${ct.version}`}>
                      <Badge tone="neutral" className="font-mono">
                        {ct.section_ref} · v{ct.version}
                      </Badge>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-xs text-muted-foreground">Policy text is reference only; the amount comes from the business rules, not from the text.</p>
              </div>
              )
            )}
          </Card>

          <Card className="p-4 sm:p-5">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Checks</h2>
            {checks.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">No checks reported.</p>
            ) : (
              <ul className="mt-3 grid gap-2 sm:grid-cols-2" aria-label="Checks">
                {checks.map(([name, ok]) =>
                  name === "fair_use_ok" && !ok ? (
                    // Fair use is a "needs a person" signal, not an invalid proposal (yellow, not red).
                    <li key={name} className="flex items-start gap-2 rounded-md border border-yellow-600/40 px-3 py-2 text-sm text-yellow-700 sm:col-span-2 dark:border-yellow-400/40 dark:text-yellow-400" data-testid="fair-use-warning">
                      <span aria-hidden="true" className="font-semibold">!</span>
                      <span>{fairUseText(p.checks)}</span>
                    </li>
                  ) : (
                    <li key={name} className="flex items-center gap-2 text-sm">
                      <span
                        aria-hidden="true"
                        className={ok ? "flex h-5 w-5 items-center justify-center rounded-full border border-green-600/40 text-xs text-green-700 dark:border-green-400/40 dark:text-green-400" : "flex h-5 w-5 items-center justify-center rounded-full border border-red-600/40 text-xs text-red-700 dark:border-red-400/40 dark:text-red-400"}
                      >
                        {ok ? "✓" : "✗"}
                      </span>
                      <span className="text-foreground">{checkLabel(name)}</span>
                      <span className="sr-only">{ok ? "passed" : "failed"}</span>
                    </li>
                  ),
                )}
              </ul>
            )}
            {facts.length > 0 && (
              <dl className="mt-4 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2" aria-label="Details">
                {facts.map(([name, value]) => (
                  <div key={name} className="flex justify-between gap-2 border-b border-border py-1">
                    <dt className="text-muted-foreground">{checkLabel(name)}</dt>
                    <dd className="font-mono font-medium tabular-nums text-foreground">{factValue(name, value)}</dd>
                  </div>
                ))}
              </dl>
            )}
            {p.errors.length > 0 && (
              <div className="mt-4">
                <Alert tone="warning">
                  <ul className="list-inside list-disc space-y-1">
                    {p.errors.map((e) => (
                      <li key={e}>{e}</li>
                    ))}
                  </ul>
                </Alert>
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card className="p-4 sm:p-5">
            <h2 className="mb-4 font-montserrat text-sm font-semibold text-foreground">{p.queue_reason === "customer_chose" ? "Customer’s selection" : "Proposal"}</h2>
            <Dl
              items={[
                ["Action", humanize(p.action)],
                ["Amount", <span key="a" className="font-semibold font-mono tabular-nums">{formatPaise(p.amount_paise)}</span>],
                ["Order total", <span key="t" className="font-mono tabular-nums">{formatPaise(p.order_total_paise)}</span>],
                ["Proposed", formatDateTime(p.created_at)],
                ...(orderSourceLabel(p.order_source) ? [["Order channel", orderSourceLabel(p.order_source)] as [string, string]] : []),
                ...(settled === null && typeof p.approval_valid_minutes === "number" // once decided, the result says it
                  ? [["Approval expiry", `No expiry yet: an approval is valid for ${durationLabel(p.approval_valid_minutes)} once given`] as [string, string]]
                  : []),
              ]}
            />

          </Card>
          <Card className="p-4 sm:p-5">
            <h2 className="mb-4 font-montserrat text-sm font-semibold text-foreground">Your decision</h2>
            {changes.length > 0 && settled === null && engaged === null && (
              <div className="mb-4">
                <Alert tone="warning">This proposal changed while it was open: {changes.join(", ")}. Read it again before you decide.</Alert>
              </div>
            )}
            {show("decide") && (
              <fieldset disabled={others("decide")} className="min-w-0">
                <DecisionPanel {...part("decide")} onRetry={online && stale ? reload : undefined} />
              </fieldset>
            )}
            {engaged && settled === null && <p className="mt-3 text-xs text-muted-foreground">One change at a time: finish or cancel this one to use the other actions.</p>}
            {show("ask") && p.queue_reason !== "customer_chose" && (
              <fieldset disabled={others("ask")} className="mt-4 min-w-0 border-t border-border pt-4">
                <AskCustomer
                  {...part("ask")}
                  onAsked={() => {
                    setAskedOn(data);
                    void reload();
                  }}
                />
              </fieldset>
            )}
            {show("switch") && !isWaitingForCustomer(p) && (
              <fieldset disabled={others("switch")} className="mt-4 min-w-0 border-t border-border pt-4">
                <SwitchRemedy {...part("switch")} />
              </fieldset>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
