import { PendingReview } from "../components/PendingReview";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { CaseHistory } from "../components/CaseHistory";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError, CHANGED_EVENT } from "../api/client";
import { api } from "../api/endpoints";
import type { AuditEvent, Case, TimelineEntry } from "../api/types";
import { useAuth } from "../auth/session";
import { StageBadge } from "../components/badges";
import { CasePolicyGuidance } from "../components/CasePolicyGuidance";
import { CaseQuestions } from "../components/CaseQuestions";
import { QuestionReview } from "../components/QuestionReviews";
import { ActionNote, busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { DecideCase, MOVED_ON } from "../components/DecideCase";
import { StageStepper } from "../components/StageStepper";
import { CustomerMessages, OrderCard } from "../components/OrderCard";
import { CustomerOffer } from "../components/CustomerOffer";
import { CaseRemedyChoice } from "../components/RemedyChoice";
import { RemedyBasis, SourceLinks } from "../components/DecisionSources";
import { StaffReplyPanel } from "../components/StaffReplyPanel";
import { Button, Card, Dl, ErrorState, PageError, Loading, PageHeader, ScrollRegion, Spinner, cx, inputClass } from "../components/ui";
import { categoryLabel, formatDateTime, humanize, shortId } from "../lib/format";
import { formatPaise } from "../lib/money";
import { isStaff } from "../lib/roles";
import { isActiveStage, stageMeta } from "../lib/stages";
import { Skeleton, SkeletonCard, SkeletonGroup, Updating, useDelayed } from "../components/states";
import { arrived } from "../lib/arrived";
import { newKey } from "../lib/newKey";
import { useAction } from "../lib/useAction";
import type { CheckResult } from "../lib/useAction";
import { decidedText } from "../lib/decided";
import { useKeepFocus, useFocusWhenLost } from "../lib/useFocusWhenLost";
import { useApi } from "../lib/useApi";
import { usePolling } from "../lib/usePolling";

/** Timeline is NEW in the contract: a 404/405 means "not available yet", not an error. */
async function loadTimeline(id: string): Promise<TimelineEntry[] | null> {
  try {
    return await api.timeline(id);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 405)) return null;
    throw err;
  }
}

// The choice (and its "you can ask" wording) is shown only before a decision; after that the
// case status speaks, so a request is never presented as done.
const PRE_DECISION: string[] = ["received", "investigating", "awaiting_info"];

function remedyHeading(stage: string): string {
  if (stage === "confirmed") return "Confirmed remedy";
  if (stage === "processing") return "Approved remedy";
  if (stage === "declined") return "Proposed remedy (not approved)";
  return "Proposed remedy";
}

function Remedy({ c, staff }: { c: Case; staff: boolean }) {
  if (!c.action) return null;
  return (
    <Card className="p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">{remedyHeading(c.stage)}</h2>
      <div className="mt-3 flex items-baseline justify-between gap-3">
        <span className="text-sm text-foreground">{humanize(c.action)}</span>
        {c.amount_paise != null && <span className="font-mono text-xl font-semibold tabular-nums text-foreground">{formatPaise(c.amount_paise)}</span>}
      </div>
      {staff && c.decided && <p className="mt-2 text-sm text-foreground">{decidedText(c.decided)}</p>}
      <RemedyBasis lines={c.basis} />
      {c.sources && c.sources.length > 0 && (
        <div className="mt-3 border-t border-border pt-3">
          <h3 className="text-xs font-medium text-muted-foreground">Based on our policy</h3>
          <SourceLinks sources={c.sources} showVersion={staff} />
        </div>
      )}
      {c.stage === "awaiting_approval" && (
        <p className="mt-2 text-xs text-muted-foreground">A person reviews this before anything is paid. Nothing is final until it's confirmed.</p>
      )}
    </Card>
  );
}

/** `open` is false once the case stopped waiting for a reply. `onHold(true)` asks the page to keep the box
 * from Send until the reply is in, because a refresh can close the case under it: the customer must
 * still learn what happened to their words. */
function ReplyBox({ caseId, open, onHold, onRead }: { caseId: string; open: boolean; onHold: (hold: boolean) => void; onRead: () => void }) {
  const [text, setText] = useState("");
  // Kept until the server has answered, even if the words change: the first send may still land.
  const key = useRef(newKey());
  const sending = useAction<[string], unknown>({
    run: (message) => api.replyToCase(caseId, message, key.current),
    check: () => arrived(api.customerSent(key.current)),
    guarded: true,
  });
  const { status } = sending;
  const unknown = status === "unknown";
  const clash = status === "refused" && sending.error instanceof ApiError && sending.error.status === 409;
  const tell = useRef({ onHold, onRead });
  tell.current = { onHold, onRead };
  useEffect(() => {
    if (status === "succeeded") {
      key.current = newKey();
      setText("");
      tell.current.onHold(false);
      tell.current.onRead();
    } else if (clash) {
      key.current = newKey();
      tell.current.onRead(); // the case moved on, or an earlier reply from this box landed
    }
  }, [status, clash]);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (sending.busy) return;
    if (unknown) return void sending.recheck();
    if (!text.trim()) return;
    sending.reset();
    onHold(true);
    void sending.start(text.trim());
  }

  const shut = !open && !sending.busy && !unknown && sending.message
    ? `${clash ? sending.message : "Your reply has not gone through, and this case is no longer waiting for one."} Your words are still here to copy.`
    : null;

  return (
    <Card className="p-4 sm:p-6">
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor="reply" className="block text-sm font-semibold text-foreground">
          Your reply
        </label>
        <textarea id="reply" rows={4} maxLength={2000} className={inputClass} value={text} readOnly={!open || sending.busy || unknown}
          onChange={(e) => setText(e.target.value)} />
        <ActionNote action={sending} text={shut} />
        {(open || unknown || sending.busy) && (
          <Button type="submit" loading={sending.busy} busyLabel={busyWords(status)} disabled={!text.trim()}>
            {unknown ? "Check again" : "Send reply"}
          </Button>
        )}
      </form>
    </Card>
  );
}

const RAN_OR_NOT = "We got no answer. The AI is not running on this case now, so you can run it again.";

async function findRun(caseId: string): Promise<CheckResult<unknown>> {
  const c = await api.caseStatus(caseId);
  if (c.stage === "investigating") return { outcome: "done", result: c };
  // Not "it did not start": a run may have started and ended before this read.
  return { outcome: "refused", error: new ApiError(409, c.can_rerun_ai ? RAN_OR_NOT : MOVED_ON) };
}

function RerunAi({ caseId, onStarted }: { caseId: string; onStarted: () => void }) {
  const rerun = useAction<[], unknown>({
    run: () => api.rerunAi(caseId),
    check: () => findRun(caseId),
    guarded: true, // the server starts one run at a time
  });
  const { status } = rerun;
  const [asking, setAsking] = useState(false);
  const started = useRef<HTMLParagraphElement>(null);
  useFocusWhenLost(started, status === "succeeded");
  const box = useRef<HTMLDivElement>(null);
  useKeepFocus(box, rerun.busy);
  useEffect(() => {
    if (status === "succeeded" || status === "refused") onStarted();
    // Once per answer; `onStarted` is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  return (
    <Card className="p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">The AI was unavailable</h2>
      <p className="mt-2 text-xs text-muted-foreground">This case came to you because the AI could not run. Run it again to get a category and a suggested remedy.</p>
      {status === "succeeded" ? (
        <p ref={started} tabIndex={-1} className="mt-3 text-sm text-foreground" role="status">
          The AI is running again. This page updates by itself.
        </p>
      ) : (
        <div ref={box} tabIndex={-1} className="mt-3 space-y-3">
          <ActionNote action={rerun} />
          {asking && (
            <ConfirmPanel
              title="Run the AI on this case again?"
              confirmLabel="Yes, run the AI"
              onCancel={() => setAsking(false)}
              onConfirm={() => {
                setAsking(false);
                rerun.reset();
                void rerun.start();
              }}
              returnFocusRef={started}
            >
              It may suggest a remedy. A refund always waits for a person, but a small voucher can be approved automatically if your rules allow it.
            </ConfirmPanel>
          )}
          <Button variant="outline" disabled={asking} loading={rerun.busy} busyLabel={status === "checking" ? "Checking…" : "Starting…"} onClick={() => (status === "unknown" ? void rerun.recheck() : setAsking(true))}>
            {status === "unknown" ? "Check again" : "Run the AI again"}
          </Button>
        </div>
      )}
    </Card>
  );
}

/** Staff only: the case in the shape and size it will have. */
function CaseSkeleton({ conversation }: { conversation: boolean }) {
  return (
    <SkeletonGroup label="Loading case…">
      <Skeleton className="mb-4 h-5 w-24" />
      <div className="mb-6 space-y-2">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-6 w-80" />
      </div>
      <div className="h-6" />
      {conversation ? (
        <div className="mt-5 space-y-5">
          <SkeletonCard lines={2} className="h-32" />
          <SkeletonCard lines={6} className="h-96" />
        </div>
      ) : (
        <div className="space-y-6">
          <SkeletonCard lines={4} className="h-80 sm:h-48" />
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="space-y-6 lg:col-span-2">
              <SkeletonCard lines={5} className="h-64" />
              <SkeletonCard lines={2} className="h-32" />
              <SkeletonCard lines={6} className="h-96" />
            </div>
            <div className="space-y-6">
              <SkeletonCard lines={3} className="h-40" />
              <SkeletonCard lines={3} className="h-72" />
            </div>
          </div>
        </div>
      )}
    </SkeletonGroup>
  );
}

function AuditTrail({ caseId }: { caseId: string }) {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState<unknown>(null);

  async function load() {
    setError(null);
    try {
      setEvents(await api.events(caseId));
    } catch (err) {
      setError(err);
    }
  }

  return (
    <Card className="overflow-hidden">
      <details
        onToggle={(e) => {
          const isOpen = (e.currentTarget as HTMLDetailsElement).open;
          setOpen(isOpen);
          if (isOpen && events === null) void load();
        }}
      >
        <summary className="cursor-pointer select-none px-4 py-3 text-sm font-semibold text-foreground hover:bg-muted">
          Audit trail <span className="font-normal text-muted-foreground">(staff only, raw events)</span>
        </summary>
        {open && (
          <div className="border-t border-border px-4 py-3">
            {error ? (
              <ErrorState error={error} onRetry={load} />
            ) : events === null ? (
              <div className="flex items-center gap-2 py-2 text-sm text-muted-foreground">
                <Spinner className="h-4 w-4" /> Loading events…
              </div>
            ) : events.length === 0 ? (
              <p className="text-sm text-muted-foreground">No events recorded.</p>
            ) : (
              <ol className="space-y-3">
                {events.map((ev, i) => (
                  <li key={i} className="rounded-lg border border-border p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-foreground">{ev.event}</span>
                      <span className="text-xs text-muted-foreground">
                        {humanize(ev.actor_type)} · {formatDateTime(ev.occurred_at)}
                      </span>
                    </div>
                    {ev.payload && Object.keys(ev.payload).length > 0 && (
                      <ScrollRegion label={`Details of ${ev.event}`} className="mt-2 max-h-60 overflow-y-auto">
                        <pre className="w-max min-w-full bg-muted p-2 font-mono text-xs text-foreground">{JSON.stringify(ev.payload, null, 2)}</pre>
                      </ScrollRegion>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
      </details>
    </Card>
  );
}

export function CasePage() {
  const { caseId = "" } = useParams();
  const { me } = useAuth();
  // Remount before rendering a different case or audience, even with a pending request.
  const context = [caseId, me?.user_id, me?.tenant?.slug, me?.role, me?.location_ids, me?.brand_ids];
  return <CaseDetail key={JSON.stringify(context)} caseId={caseId} />;
}

function CaseDetail({ caseId }: { caseId: string }) {
  const { me } = useAuth();
  const staff = isStaff(me?.role);
  const kase = useApi(() => api.case(caseId), [caseId]);
  // Set from Send until the outcome is on screen: a refresh may move the case on meanwhile.
  const [holdReply, setHoldReply] = useState(false);
  const [holdChoice, setHoldChoice] = useState(false);
  const [holdOffer, setHoldOffer] = useState(false);
  const timeline = useApi(() => loadTimeline(caseId), [caseId]);
  const prefs = useApi(() => (staff ? Promise.resolve(null) : api.preferences()), [staff]);

  const [params] = useSearchParams();
  const conversation = staff && params.get("view") === "conversation";
  const stage = kase.data?.stage ?? "";
  const timedOut = usePolling(isActiveStage(stage), () => {
    void kase.reload();
    void timeline.reload();
  });

  // A published passage can be withdrawn even after a case settles. useApi keeps
  // its last response during reload, so hide that passage until a fresh read wins.
  // Staff see its place kept empty meanwhile, so nothing below jumps while they type.
  const [asked, setRechecking] = useState(false);
  const rechecking = asked || kase.refreshError != null;
  const reloadCase = kase.reload;
  const reloadTimeline = timeline.reload;
  const [hasAnswer, setHasAnswer] = useState(false);
  const monitor = (!!kase.data?.policy_evidence || hasAnswer) && (timedOut || !isActiveStage(stage));
  useEffect(() => { setRechecking(false); }, [kase.data]);
  useEffect(() => {
    function refresh() {
      setRechecking(true);
      if (!document.hidden) { void reloadCase(); void reloadTimeline(); }
    }
    window.addEventListener("focus", refresh);
    window.addEventListener(CHANGED_EVENT, refresh);
    document.addEventListener("visibilitychange", refresh);
    const interval = monitor ? window.setInterval(refresh, 30_000) : undefined;
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener(CHANGED_EVENT, refresh);
      document.removeEventListener("visibilitychange", refresh);
      window.clearInterval(interval);
    };
  }, [reloadCase, reloadTimeline, monitor]);

  // The first load only. The history comes at the same time, so staff see both arrive at once.
  const historyLate = useDelayed(staff && !kase.loading && timeline.loading, 2000);
  if (staff && (kase.loading || (kase.data && timeline.loading && !historyLate))) return <CaseSkeleton conversation={conversation} />;
  if (kase.loading) return <Loading label="Loading case…" />;
  if (kase.error || !kase.data) return <PageError error={kase.error} what="this case" onRetry={kase.reload} />;
  const c = kase.data;
  // No "Updating" sign: this page re-reads every few seconds. Only a failure is worth a word.
  const refreshError = kase.refreshError ?? timeline.refreshError;
  const freshness = (
    <div aria-live="polite" className="min-h-6">
      {refreshError != null && (
        <Updating active={false} error={refreshError} onRetry={() => Promise.all([kase.reload(), timeline.reload()])} />
      )}
    </div>
  );

  if (conversation) {
    return (
      <div className="space-y-5">
        <Link className="text-sm underline" to={`/cases/${caseId}`}>← Case history</Link>
        <PageHeader title="Conversation" subtitle={`Order ${c.order_ref ?? shortId(c.transaction_id)} · ${categoryLabel(c.category)}`} />
        {c.stage === "awaiting_approval" && c.proposal_id && (
          <Link className="inline-block text-sm font-semibold underline" to={`/approvals/${c.proposal_id}`}>Return to proposal →</Link>
        )}
        {freshness}
        <CustomerMessages messages={c.customer_messages ?? []} own={false} />
        <StaffReplyPanel kase={c} onChanged={() => { void kase.reload(); void timeline.reload(); }} />
      </div>
    );
  }

  return (
    <>
      <Link to="/cases" className="mb-4 inline-flex text-sm text-muted-foreground hover:text-foreground">
        ← {staff ? "Cases" : "My cases"}
      </Link>
      <PageHeader
        title={categoryLabel(c.category)}
        subtitle={
          <>
            Order <span className="font-mono">{c.order_ref ?? shortId(c.transaction_id)}</span>
            {c.created_at && <> · reported {formatDateTime(c.created_at)}</>}
          </>
        }
        actions={<StageBadge stage={c.stage} />}
      />
      {freshness}

      <div className="space-y-6">
        <Card className="p-4 sm:p-6">
          <StageStepper stage={c.stage} />
          <div className="mt-6 rounded-lg border border-border px-4 py-3" aria-live="polite">
            <p className="text-sm text-foreground">{c.message}</p>
            {isActiveStage(c.stage) && !timedOut && (
              <p className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
                <Spinner className="h-3.5 w-3.5" /> Updating automatically…
              </p>
            )}
            {isActiveStage(c.stage) && timedOut && (
              <div className="mt-2 flex items-center gap-3 text-xs text-muted-foreground">
                This is taking longer than usual.
                <Button variant="outline" className="!h-7 !px-2 text-xs" onClick={() => { void kase.reload(); void timeline.reload(); }}>
                  Refresh
                </Button>
              </div>
            )}
          </div>
        </Card>

        {staff && kase.refreshError == null && c.id === caseId && c.stage === "awaiting_approval" && c.proposal_id && c.staff_review && (
          <div className={cx(asked && "invisible")}>
            <Card className="space-y-3 p-4 sm:p-6">
              <PendingReview review={c.staff_review} action={c.action} amount={c.amount_paise} />
              <Link to={`/approvals/${c.proposal_id}`} className="inline-block text-sm font-semibold text-foreground underline underline-offset-2">
                {c.staff_review.proposed_by_me ? "View pending proposal" : "Review decision"} →
              </Link>
            </Card>
          </div>
        )}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="min-w-0 space-y-6 lg:col-span-2">
            {!staff && (c.stage === "awaiting_approval" || holdOffer) && (
              <CustomerOffer caseId={c.id} version={JSON.stringify([c.stage, c.proposal_id, c.message])} onHold={setHoldOffer}
                onChanged={() => { void kase.reload(); void timeline.reload(); }} />
            )}
            <CaseHistory timeline={timeline} />
            {me?.role === "hq_owner" && c.id === caseId && <QuestionReview caseId={caseId} />}
            {c.id === caseId && c.transaction_id && !prefs.loading && (
              <CaseQuestions
                key={JSON.stringify([c.stage, c.action, c.message, c.proposal_id, c.policy_evidence, prefs.data?.language])}
                caseId={caseId} staff={staff} language={prefs.data?.language ?? "en"} rechecking={rechecking}
                onAnswer={setHasAnswer} evidence={c.policy_evidence}
              />
            )}
            {(staff ? kase.refreshError == null : !rechecking) && c.id === caseId && c.policy_evidence && (
              <div className={cx(asked && "invisible")}>
                <CasePolicyGuidance evidence={c.policy_evidence} staff={staff} language={prefs.data?.language} />
              </div>
            )}
            <CustomerMessages messages={c.customer_messages ?? []} own={!staff} />
            {c.transaction_id && <OrderCard orderId={c.transaction_id} language={staff ? "en" : prefs.data?.language} />}
            {(c.stage === "awaiting_info" || holdReply) && !staff && (
              <ReplyBox
                caseId={c.id}
                open={c.stage === "awaiting_info"}
                onHold={setHoldReply}
                onRead={() => {
                  void kase.reload();
                  void timeline.reload();
                }}
              />
            )}
            {staff && (
              <StaffReplyPanel
                kase={c}
                onChanged={() => {
                  void kase.reload();
                  void timeline.reload();
                }}
              />
            )}
            {staff && <AuditTrail caseId={c.id} />}
          </div>
          <div className="min-w-0 space-y-6">
            {staff && c.customer && (
              <Card className="p-4">
                <h2 className="mb-4 font-montserrat text-sm font-semibold text-foreground">Customer</h2>
                <Dl
                  items={[
                    ["Name", c.customer.name],
                    ["Phone", c.customer.phone ?? "Not given"],
                    ["Email", c.customer.email ?? "Not given"],
                    ["Customer ref", <span key="ref" className="font-mono">{c.customer.ref}</span>],
                  ]}
                />
              </Card>
            )}
            <Remedy c={c} staff={staff} />
            {!staff && (PRE_DECISION.includes(c.stage) || holdChoice) && (
              <CaseRemedyChoice caseId={c.id} open={PRE_DECISION.includes(c.stage)} onHold={setHoldChoice} />
            )}
            {staff && (<DecideCase caseId={c.id} stage={c.stage} onChanged={() => { void kase.reload(); void timeline.reload(); }} />)}
            {staff && c.can_rerun_ai && (
              <RerunAi
                caseId={c.id}
                onStarted={() => {
                  void kase.reload();
                  void timeline.reload();
                }}
              />
            )}
            <Card className="p-4">
              <h2 className="mb-4 font-montserrat text-sm font-semibold text-foreground">Case details</h2>
              <Dl
                items={[
                  ["Case", <span key="id" className="font-mono">{shortId(c.id)}</span>],
                  ["Stage", stageMeta(c.stage).label],
                  ["Category", categoryLabel(c.category)],
                ]}
              />
            </Card>
          </div>
        </div>
      </div>
    </>
  );
}
