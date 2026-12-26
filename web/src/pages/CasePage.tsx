import { PendingReview } from "../components/PendingReview";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { CaseHistory } from "../components/CaseHistory";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ApiError, CHANGED_EVENT, errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { AuditEvent, Case, TimelineEntry } from "../api/types";
import { useAuth } from "../auth/session";
import { StageBadge } from "../components/badges";
import { CasePolicyGuidance } from "../components/CasePolicyGuidance";
import { CaseQuestions } from "../components/CaseQuestions";
import { QuestionReview } from "../components/QuestionReviews";
import { DecideCase } from "../components/DecideCase";
import { StageStepper } from "../components/StageStepper";
import { CustomerMessages, OrderCard } from "../components/OrderCard";
import { CustomerOffer } from "../components/CustomerOffer";
import { CaseRemedyChoice } from "../components/RemedyChoice";
import { RemedyBasis, SourceLinks } from "../components/DecisionSources";
import { StaffReplyPanel } from "../components/StaffReplyPanel";
import { Alert, Button, Card, Dl, ErrorState, Loading, PageHeader, Spinner, inputClass } from "../components/ui";
import { categoryLabel, formatDateTime, humanize, shortId } from "../lib/format";
import { formatPaise } from "../lib/money";
import { isStaff } from "../lib/roles";
import { isActiveStage, stageMeta } from "../lib/stages";
import { Updating } from "../components/states";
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

function ReplyBox({ caseId, onSent }: { caseId: string; onSent: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.replyToCase(caseId, text.trim());
      setText("");
      onSent();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-4 sm:p-6">
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor="reply" className="block text-sm font-semibold text-foreground">
          Your reply
        </label>
        <textarea id="reply" rows={4} maxLength={2000} className={inputClass} value={text} onChange={(e) => setText(e.target.value)} />
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy || !text.trim()}>
          {busy ? "Sending…" : "Send reply"}
        </Button>
      </form>
    </Card>
  );
}

function RerunAi({ caseId, onStarted }: { caseId: string; onStarted: () => void }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.rerunAi(caseId);
      setDone(true);
      onStarted();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">The AI was unavailable</h2>
      <p className="mt-2 text-xs text-muted-foreground">This case came to you because the AI could not run. Run it again to get a category and a suggested remedy.</p>
      {error && <Alert>{error}</Alert>}
      {done ? (
        <p className="mt-3 text-sm text-foreground" role="status">
          The AI is running again. This page updates by itself.
        </p>
      ) : (
        <Button variant="outline" className="mt-3" onClick={() => void run()} disabled={busy}>
          {busy ? "Starting…" : "Run the AI again"}
        </Button>
      )}
    </Card>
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
                      <pre className="mt-2 max-h-60 overflow-auto rounded-md bg-muted p-2 font-mono text-xs text-foreground">{JSON.stringify(ev.payload, null, 2)}</pre>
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

  if (kase.loading) return <Loading label="Loading case…" />;
  if (kase.error || !kase.data) return <ErrorState error={kase.error} onRetry={kase.reload} />;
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

        {staff && !rechecking && c.id === caseId && c.stage === "awaiting_approval" && c.proposal_id && c.staff_review && (
          <Card className="space-y-3 p-4 sm:p-6">
            <PendingReview review={c.staff_review} action={c.action} amount={c.amount_paise} />
            <Link to={`/approvals/${c.proposal_id}`} className="inline-block text-sm font-semibold text-foreground underline underline-offset-2">
              {c.staff_review.proposed_by_me ? "View pending proposal" : "Review decision"} →
            </Link>
          </Card>
        )}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="min-w-0 space-y-6 lg:col-span-2">
            {!staff && c.stage === "awaiting_approval" && (
              <CustomerOffer key={JSON.stringify([c.proposal_id, c.message])} caseId={c.id}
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
            {!rechecking && c.id === caseId && c.policy_evidence && (
              <CasePolicyGuidance evidence={c.policy_evidence} staff={staff} language={prefs.data?.language} />
            )}
            <CustomerMessages messages={c.customer_messages ?? []} own={!staff} />
            {c.transaction_id && <OrderCard orderId={c.transaction_id} language={staff ? "en" : prefs.data?.language} />}
            {c.stage === "awaiting_info" && !staff && (
              <ReplyBox
                caseId={c.id}
                onSent={() => {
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
            {!staff && PRE_DECISION.includes(c.stage) && <CaseRemedyChoice caseId={c.id} />}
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
