import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import { formatDateTime, shortId } from "../lib/format";
import { useApi } from "../lib/useApi";
import { Button, Card } from "./ui";

export function QuestionReviewInbox() {
  const { data, loading, error, reload } = useApi(api.questionReviews);
  return (
    <Card className="mb-6 space-y-2 p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-montserrat font-semibold">Case questions for HQ</h2>
        <Button variant="quiet" onClick={() => void reload()}>Refresh questions</Button>
      </div>
      {loading ? <p>Checking requests…</p> : error ? (
        <p role="alert">Couldn’t load review requests. Try refreshing the questions.</p>
      ) : data?.length ? (
        <ul className="divide-y divide-border">
          {data.map(row => (
            <li key={row.case_id}>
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
      ) : <p className="text-muted-foreground">No open question reviews.</p>}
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
