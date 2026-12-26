import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import { formatDateTime, shortId } from "../lib/format";
import { useApi } from "../lib/useApi";
import { Updating } from "./states";
import { Button, Card, useRetry } from "./ui";

const actionClass = "min-h-11 min-w-6 font-medium underline underline-offset-2 hover:text-brand sm:min-h-6";

/** One line above the case list. Its height does not depend on what it loads, so the list below
 * never moves by itself; opening it, and showing requests that came in since, are the reader's own
 * clicks. */
export function QuestionReviewInbox() {
  const { data, loading, error, refreshing, refreshError, reload } = useApi(api.questionReviews);
  const [busy, refresh] = useRetry(reload);
  const [seen, setSeen] = useState<Set<string> | null>(null); // null while closed
  const id = (row: { case_id: string; requested_at: string }) => `${row.case_id} ${row.requested_at}`;
  const count = data?.length ?? 0;
  const rows = data?.filter((row) => seen?.has(id(row))) ?? [];
  const fresh = seen ? count - rows.length : 0;
  const showAll = () => setSeen(new Set(data?.map(id)));

  return (
    <Card className="mb-6 space-y-1 p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-montserrat font-semibold">Case questions for HQ</h2>
        <Button variant="quiet" className="min-h-11 shrink-0 sm:min-h-8" loading={busy} busyLabel="Refreshing…" onClick={refresh}>Refresh questions</Button>
      </div>
      <div className="flex min-h-11 flex-wrap items-center gap-x-3 sm:min-h-6">
        {loading ? <p className="text-muted-foreground">Checking requests…</p> : error ? (
          <p role="alert">Couldn’t load review requests. Try refreshing the questions.</p>
        ) : count === 0 ? <p className="text-muted-foreground">No open question reviews.</p> : (
          <>
            <p>{count} {count === 1 ? "question needs" : "questions need"} a review.</p>
            <button type="button" aria-expanded={seen !== null} className={actionClass} onClick={() => (seen ? setSeen(null) : showAll())}>
              {seen ? "Hide" : "Show"}<span className="sr-only"> case questions</span>
            </button>
            {fresh > 0 && <button type="button" className={actionClass} onClick={showAll}>{fresh} new, show {fresh === 1 ? "it" : "them"}</button>}
          </>
        )}
      </div>
      <Updating active={refreshing && !busy} error={refreshError} onRetry={reload} />
      {rows.length > 0 && (
        <ul className="divide-y divide-border">
          {rows.map(row => (
            <li key={id(row)}>
              <Link className="flex flex-wrap justify-between gap-2 py-3 hover:underline"
                to={`/cases/${encodeURIComponent(row.case_id)}?question-review=${encodeURIComponent(row.requested_at)}`}>
                <span>Review case {shortId(row.case_id)}</span>
                <time className="text-muted-foreground" dateTime={row.requested_at}>
                  {formatDateTime(row.requested_at)}
                </time>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function QuestionReview({ caseId }: { caseId: string }) {
  const [params] = useSearchParams();
  const stamp = params.get("question-review");
  if (!stamp || !Number.isFinite(Date.parse(stamp))) return null;
  return <Acknowledge key={stamp} caseId={caseId} stamp={stamp} />;
}

function Acknowledge({ caseId, stamp }: { caseId: string; stamp: string }) {
  const [state, setState] = useState<"idle" | "pending" | "done" | "stale" | "error">("idle");
  async function acknowledge() {
    setState("pending");
    try {
      const result = await api.acknowledgeQuestion(caseId, stamp);
      setState(result.ok ? "done" : "error");
    } catch (err) {
      setState(err instanceof ApiError && err.status === 409 ? "stale" : "error");
    }
  }
  return (
    <Card className="space-y-3 p-4 text-sm">
      <h2 className="font-montserrat font-semibold">HQ question review · {formatDateTime(stamp)}</h2>
      <p>Check the order, decision and applicable policy. Acknowledging this review removes the request from the inbox without sending a reply or changing the remedy.</p>
      <div aria-live="polite">
        {state === "done" ? <p>Review acknowledged.</p> : state === "stale" ? (
          <p>The request has changed. Check the inbox for the latest request.</p>
        ) : (
          <>
            {state === "error" && <p role="alert">Couldn’t confirm acknowledgment. Check the inbox before trying again.</p>}
            <Button variant="outline" loading={state === "pending"} onClick={() => void acknowledge()}>Acknowledge review</Button>
          </>
        )}
      </div>
      <Link className="inline-block underline" to="/queue">Back to HQ inbox</Link>
    </Card>
  );
}
