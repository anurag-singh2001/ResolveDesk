import { useEffect, useRef, useState } from "react";
import { ApiError, TIME_LIMIT_MS, UnknownOutcomeError } from "../api/client";
import { ActionNote, busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { CheckingNote } from "../components/ProposalOutcome";
import { Section as Loaded, Skeleton, SkeletonGroup } from "../components/states";
import { Alert, Badge, Button, ErrorState, Field, inputClass, tdClass, useRetry } from "../components/ui";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { useFocusWhenLost } from "../lib/useFocusWhenLost";
import { usePolling } from "../lib/usePolling";
import { problemsOf, readSent, whatHappened, writeSent } from "./labState";
import type { RunRequest, SentRun } from "./labState";
import { DataTable, Section, Th } from "./parts";
import { usePlatform } from "./session";
import type { LabComparison, LabRun } from "./types";

export const NOT_SEEN =
  "We got no answer, and the server shows no new run so far. It may still start. Check again before you run it: a second run would cost money again.";
export const UNCLEAR =
  "We got no answer, and the server no longer shows whether your run started. It may have run and cost money. Nothing was sent again.";
export const NOT_READ = "We got no answer to your last run request, and the latest run can't be read right now. It may have started.";
export const ALREADY_RUNNING = "A run is already in progress, so yours was not started.";
export const EARLIER_STARTED = "A run matching your earlier request has started, so nothing more was sent.";
export const NO_SCRATCH = "The server has no usable scratch database for the lab, so this run did not start.";

/** Why the server refused to start it. A refusal is definite: nothing started. */
function refusal(err: unknown): string {
  if (err instanceof ApiError && err.status === 409) return err.detail === NO_SCRATCH ? NO_SCRATCH : ALREADY_RUNNING;
  return `Your run was not started: ${problemsOf(err).join("; ")}`;
}

const unclearError = new ApiError(409, UNCLEAR);
const CURRENT = "/lab/runs/current";
const POLL_MS = 3000;

const CHANGE_TONE: Record<string, "success" | "danger" | "neutral"> = { improved: "success", regressed: "danger", same: "neutral", unknown: "neutral" };

const scenarios = (n: number) => `${n} scenario${n === 1 ? "" : "s"}`;

function Comparison({ c }: { c: LabComparison }) {
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">
        {c.last_report ? `Compared with the last full report: ${c.last_report.name}.` : "There is no earlier full report to compare with."}
      </p>
      <DataTable
        caption="This run compared with the last full report"
        head={["Scenario", "Pipeline", "Last report", "This run", "Change"].map((h) => (
          <Th key={h}>{h}</Th>
        ))}
      >
        {c.scenarios.map((r) => (
          <tr key={`${r.id}/${r.pipeline}`}>
            <td className={tdClass}>{r.id}</td>
            <td className={tdClass}>{r.pipeline}</td>
            <td className={tdClass}>{r.before}</td>
            <td className={tdClass}>{r.now}</td>
            <td className={tdClass}><Badge tone={CHANGE_TONE[r.change] ?? "neutral"}>{r.change}</Badge></td>
          </tr>
        ))}
      </DataTable>
      {c.new_rows.map((n) => {
        const was = c.last_rows.find((l) => l.tenant === n.tenant && l.pipeline === n.pipeline);
        return (
          <p key={`${n.tenant}/${n.pipeline}`} className="mt-3 text-sm text-foreground">
            {n.pipeline}: pass {n.metrics["pass"] ?? "-"} on {n.metrics["cases"] ?? "-"} scenarios
            {was ? `; last report ${was.metrics["pass"] ?? "-"} on ${was.metrics["cases"] ?? "-"}` : ""}
          </p>
        );
      })}
    </>
  );
}

/** Starts a paid run and follows it. The server refuses a second run only while one is running, so
 * a repeat after that would cost money again: this never sends twice by itself, and never says a
 * second send is safe. */
export function LabRunPanel({ tenant, ids, scratch }: { tenant: string; ids: string[]; /** Undefined while nobody could say. */ scratch: boolean | undefined }) {
  const { get, send } = usePlatform();
  const [pipeline, setPipeline] = useState("agents");
  const [asking, setAsking] = useState<RunRequest | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [notSent, setNotSent] = useState<unknown>(null);
  /** Why a confirmed run was not sent after all. */
  const [blocked, setBlocked] = useState<string | null>(null);
  const [sent, setSent] = useState<SentRun | null>(readSent);
  /** A newer answer than `current`: read just before a start, or the answer to it. Until the next read. */
  const [posted, setPosted] = useState<LabRun | null>(null);
  const runButton = useRef<HTMLButtonElement>(null);
  const outcome = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const current = useApi(async () => {
    const now = await get<LabRun>(CURRENT);
    setPosted(null);
    return now;
  }, [get]);
  const { reload } = current;
  const run = posted ?? current.data;
  const running = run?.status === "running";
  // One read at a time: a newer read would throw a slow one's answer away.
  usePolling(running, () => (current.refreshing ? undefined : reload()), POLL_MS, Infinity);

  const keep = (value: SentRun | null) => {
    writeSent(value);
    setSent(value);
  };

  const starting = useAction<[SentRun], LabRun>({
    run: async ({ tenant: t, ids: chosen, pipeline: p }) => {
      try {
        return await send<LabRun>("POST", "/lab/runs", { tenant: t, ids: chosen, pipeline: p }, { timeoutMs: TIME_LIMIT_MS.slow });
      } catch (err) {
        // The server checks this before it starts anything, so this 503 is a definite "no".
        if (err instanceof UnknownOutcomeError && err.status === 503 && String(err.serverDetail).includes("scratch database")) throw new ApiError(409, NO_SCRATCH);
        // Refused for certain: nothing to remember, even if the person has left this page.
        if (err instanceof ApiError && !(err instanceof UnknownOutcomeError) && err.status >= 400 && err.status < 500) writeSent(null);
        throw err;
      }
    },
    check: async (request) => {
      const now = await get<LabRun>(CURRENT);
      const found = whatHappened(now, request);
      if (found === "started") return { outcome: "done", result: now };
      return found === "not_seen" ? { outcome: "not_done" } : { outcome: "refused", error: unclearError };
    },
  });
  const { status, result, error } = starting;
  const unclear = error === unclearError;
  const unknown = status === "unknown";

  useEffect(() => {
    if (status === "succeeded" && result) setPosted(result);
    if (status === "succeeded" || (status === "refused" && error !== unclearError)) keep(null);
    // After a success the answer itself is on screen, and polling follows it.
    if (status === "refused" || (status === "idle" && starting.message)) void reload();
  }, [status, result, error, starting.message, reload]);
  // "Run" is off while a run is going, so it cannot take the focus back from the confirm step.
  useFocusWhenLost(outcome, asking === null);
  useFocusWhenLost(outcome, status === "succeeded"); // "Check again" found it

  // What a later read says about a request that is still unanswered, also after coming back here.
  const waiting = sent !== null && !preparing && (status === "idle" || unclear);
  const seen = waiting && run ? whatHappened(run, sent) : null;
  const startedLate = seen === "started";
  const { reset } = starting;
  useEffect(() => {
    if (!startedLate) return;
    keep(null);
    reset();
  }, [startedLate, reset]);
  const lost = startedLate ? null : unclear ? "unclear" : (seen ?? (waiting && current.error != null ? "not_read" : null));
  const [rereading, reread] = useRetry(reload);

  async function confirm(request: RunRequest) {
    if (preparing || starting.busy) return;
    setPreparing(true);
    setNotSent(null);
    setBlocked(null);
    let now: LabRun;
    try {
      // Read first: a lost answer can only be judged against what was there before.
      now = await get<LabRun>(CURRENT);
    } catch (err) {
      if (!alive.current) return;
      setNotSent(err);
      setPreparing(false);
      setAsking(null);
      return;
    }
    // Someone who left the page did not see it start, so it does not.
    if (!alive.current) return;
    setPreparing(false);
    setPosted(now);
    const earlier = sent !== null && whatHappened(now, sent) === "started";
    if (earlier || now.status === "running") {
      setBlocked(earlier ? EARLIER_STARTED : ALREADY_RUNNING);
      setAsking(null);
      return;
    }
    const next = { ...request, before: now.run_id };
    keep(next);
    starting.reset();
    await starting.start(next);
    setAsking(null);
  }

  const busy = preparing || starting.busy;
  const label = running ? "Running…" : `Run ${scenarios(ids.length)}`;
  return (
    <Section title="Run" note="Runs the chosen scenarios on the lab's scratch database. It can take several minutes; this page keeps checking.">
      {scratch === false && (
        <Alert tone="warning">No scratch database is set up for the lab, so nothing can be run. You can still edit scenarios.</Alert>
      )}
      <div className="my-3 flex flex-wrap items-end gap-3">
        <div className="w-48">
          <Field label="Pipeline" htmlFor="lab-pipeline">
            <select id="lab-pipeline" className={inputClass} value={pipeline} disabled={asking !== null} onChange={(e) => setPipeline(e.target.value)}>
              <option value="agents">agents</option>
              <option value="baseline">baseline</option>
              <option value="both">both</option>
            </select>
          </Field>
        </div>
        {unknown || (starting.busy && !asking) ? (
          <Button variant="outline" loading={starting.busy} busyLabel={busyWords(status)} onClick={() => void starting.recheck()}>
            Check again
          </Button>
        ) : (
          <Button
            ref={runButton}
            disabled={!scratch || running || ids.length === 0 || asking !== null}
            onClick={() => {
              setNotSent(null);
              setBlocked(null);
              setAsking({ tenant, ids, pipeline });
            }}
          >
            {label}
          </Button>
        )}
        {scratch && !running && ids.length === 0 && !unknown && !busy && <p className="pb-2 text-sm text-muted-foreground">Choose at least one scenario above.</p>}
      </div>
      <div ref={outcome} tabIndex={-1} className="space-y-3">
        {asking && (
          <ConfirmPanel
            title={`Run ${scenarios(asking.ids.length)} for ${asking.tenant}?`}
            confirmLabel="Yes, start the run"
            busyLabel={preparing ? "Checking…" : busyWords(status)}
            busy={busy}
            onConfirm={() => void confirm(asking)}
            onCancel={() => setAsking(null)}
            returnFocusRef={outcome}
            data-testid="run-confirm"
          >
            <p>
              It uses the real models with the {asking.pipeline === "both" ? "agents and baseline pipelines" : `${asking.pipeline} pipeline`}, which can cost money. You can't stop it from
              this page.
            </p>
            {sent && !starting.busy && (
              <p className="mt-2 text-foreground">An earlier run request got no answer. If it started too, this would be a second run and could cost money again.</p>
            )}
            <CheckingNote status={status} />
          </ConfirmPanel>
        )}
        {notSent != null && (
          <ErrorState error={notSent} title="We couldn't read the latest run, so nothing was started." />
        )}
        {blocked && <Alert tone="warning">{blocked}</Alert>}
        {unknown && <ActionNote action={starting} />}
        {status === "refused" && !unclear && <Alert>{refusal(error)}</Alert>}
        {lost === "not_read" && !asking && <Alert tone="warning">{NOT_READ}</Alert>}
        {lost === "not_seen" && !asking && (
          <>
            <Alert tone="warning">{NOT_SEEN}</Alert>
            <Button variant="outline" loading={rereading} busyLabel="Checking…" onClick={reread}>Check again</Button>
          </>
        )}
        {lost === "unclear" && !asking && (
          <>
            <Alert tone="warning">{UNCLEAR}</Alert>
            <Button
              variant="outline"
              onClick={() => {
                keep(null);
                starting.reset();
                runButton.current?.focus();
              }}
            >
              Hide this message
            </Button>
          </>
        )}
        <Loaded
          // The page re-reads every few seconds while a run is going; only a failure is worth saying.
          state={{
            ...current,
            data: run,
            refreshing: false,
            loading: current.loading && !posted,
            error: posted ? null : current.error,
            refreshError: current.refreshError ?? (posted ? current.error : null),
          }}
          sign={false}
          what="the latest run"
          isEmpty={(r) => r.status === "idle"}
          empty={<p className="text-sm text-muted-foreground">No run is recorded since the server last started.</p>}
          skeleton={
            <SkeletonGroup label="Loading the latest run…">
              <Skeleton className="h-5 w-72" />
            </SkeletonGroup>
          }
        >
          {(r) => (
            <>
              <p className="mb-3 text-sm text-foreground" role="status">
                Run {r.run_id}: {r.status}
                {r.message ? `. ${r.message}` : ""} ({scenarios(r.ids.length)}, {r.pipeline})
              </p>
              {r.status === "succeeded" && !r.comparison && <Alert tone="warning">The results of this run can't be read, so none are shown.</Alert>}
              {r.comparison && <Comparison c={r.comparison} />}
            </>
          )}
        </Loaded>
      </div>
    </Section>
  );
}
