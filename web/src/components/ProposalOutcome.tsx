import { decidedText } from "../lib/decided";
import { Link } from "react-router-dom";
import type { ProposalActionState } from "../lib/useProposalAction";
import type { Standing } from "../lib/approvals";
import { CHECKING } from "../lib/useAction";
import { Alert, Button, useRetry } from "./ui";

const linkClass = "mt-2 inline-flex min-h-6 items-center font-medium underline underline-offset-2 hover:text-brand";

/** What is known after a request got no answer and the proposal is not waiting any more. The reads
 * do not say whose request was saved, so neither does this. */
export function StandingNotice({ standing, caseId }: { standing: Exclude<Standing, { state: "pending" }>; caseId: string }) {
  const by = standing.state === "decided" ? standing.by : undefined;
  return (
    <Alert tone="info">
      <p className="font-medium">
        {standing.state === "decided"
          ? by ? decidedText(by) : "This proposal has been decided."
          : standing.state === "replaced"
            ? "This proposal is no longer waiting. Another one for the same case is."
            : "This proposal is no longer waiting."}
      </p>
      <p className="mt-1">
        {by
          ? "We got no answer to your request. This is the decision that was saved. The case shows what happens next."
          : "We got no answer to your request, so we can't tell whether it was the one that was saved. The case shows what happens next."}
      </p>
      {standing.state === "replaced" && (
        <Link to={`/approvals/${standing.by.proposal_id}`} className={`${linkClass} mr-4`}>
          Review current proposal →
        </Link>
      )}
      <Link to={`/cases/${caseId}`} className={linkClass}>
        Open the case
      </Link>
    </Alert>
  );
}

/** The refusal or the open question left by an action, outside its confirm step. */
export function ActionMessage({ action, caseId }: { action: Pick<ProposalActionState<never, unknown>, "message" | "status" | "settled" | "recheck">; caseId: string }) {
  const [checking, check] = useRetry(action.recheck);
  if (!action.message) return null;
  return (
    <Alert tone={action.message.tone}>
      <p>{action.message.text}</p>
      {action.status === "unknown" && (
        <Button variant="outline" className="mt-2" loading={checking} onClick={check}>
          Check again
        </Button>
      )}
      {(action.status === "unknown" || action.settled) && (
        <p>
          <Link to={`/cases/${caseId}`} className={linkClass}>
            Open the case
          </Link>
        </p>
      )}
    </Alert>
  );
}

/** Shown inside a confirm step while the outcome is being read. */
export function CheckingNote({ status }: { status: string }) {
  return status === "checking" ? <p className="mt-2 text-foreground">{CHECKING}</p> : null;
}
