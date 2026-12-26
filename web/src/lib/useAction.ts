import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, CHANGED_EVENT, UnknownOutcomeError, errorMessage } from "../api/client";

/** What the server's current state says about an action we got no answer for.
 * - `done`: it went through; `result` is what the screen shows.
 * - `not_done`: it did not go through, so it may be offered again.
 * - `refused`: it can no longer go through, e.g. someone else decided first; `error` says why. */
export type CheckResult<T> =
  | { outcome: "done"; result: T }
  | { outcome: "not_done" }
  | { outcome: "refused"; error: unknown };

export type ActionStatus = "idle" | "sending" | "checking" | "unknown" | "succeeded" | "refused";

export const SENDING = "Sending…";
export const CHECKING = "We're checking what happened.";
export const STILL_UNKNOWN = "We couldn't confirm what happened. It may have gone through. Check again before you do anything else.";
// "So far": a request that timed out may still be on its way (see `run`).
export const NOT_DONE = "This has not gone through so far. Check the latest status before you send it again.";
export const NOT_DONE_GUARDED = "This has not gone through so far. You can send it again; it will count only once.";

export interface ActionOptions<A extends unknown[], T> {
  /** The write, sent once per `start`. The server must guard against a duplicate (one decision
   * per proposal, or the same idempotency key every time): a request that timed out can still
   * land after `check` has said "not_done". */
  run: (...args: A) => Promise<T>;
  /** Reads the current state, with the arguments `start` was given. It must never write. Throw
   * when the answer is not clear: the action then stays unknown. */
  check: (...args: A) => Promise<CheckResult<T>>;
  /** Set only where the server itself makes a second send harmless, so the person may be told so. */
  guarded?: boolean;
}

export interface ActionState<A extends unknown[], T> {
  status: ActionStatus;
  /** Set while `succeeded`. */
  result: T | undefined;
  /** The refusal, or the lost answer behind `unknown`. A 409 keeps the server's own detail. */
  error: unknown;
  /** The plain sentence for this state, for a live region; null when there is nothing to say. */
  message: string | null;
  /** Sending or checking: show the button as busy. */
  busy: boolean;
  /** Does nothing while busy, while the outcome is unknown, or once it succeeded. */
  start: (...args: A) => Promise<void>;
  /** Reads the state again while `unknown`. Never sends. */
  recheck: () => Promise<void>;
  /** Back to idle after `succeeded` or `refused`. An open or unknown action cannot be reset. */
  reset: () => void;
}

interface State<T> {
  status: ActionStatus;
  result?: T;
  error?: unknown;
  message: string | null;
}

/** A 4xx is a definite answer: the server refused. Anything else we threw or lost is not. */
function isRefusal(err: unknown): boolean {
  return err instanceof ApiError && !(err instanceof UnknownOutcomeError) && err.status >= 400 && err.status < 500;
}

/** One action whose result only the server can confirm: approvals, money, campaigns, policy,
 * consent, privacy requests, case status. Nothing shows as done before the server says so.
 * Give the component a `key` per record, so one record's state never shows on another. */
export function useAction<A extends unknown[], T>(options: ActionOptions<A, T>): ActionState<A, T> {
  const [state, setState] = useState<State<T>>({ status: "idle", message: null });
  // The guard against a second click has to be synchronous; React state is a render late.
  const status = useRef<ActionStatus>("idle");
  const latest = useRef(options);
  latest.current = options;
  const pendingCheck = useRef<(() => Promise<CheckResult<T>>) | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const move = useCallback((next: State<T>) => {
    status.current = next.status;
    if (mounted.current) setState(next);
  }, []);

  const readBack = useCallback(
    async (lost: unknown) => {
      const check = pendingCheck.current;
      if (!check || !mounted.current) return;
      move({ status: "checking", error: lost, message: CHECKING });
      try {
        const found = await check();
        if (found.outcome === "done") {
          move({ status: "succeeded", result: found.result, message: null });
          // The client announces only writes it saw succeed; this one it did not.
          window.dispatchEvent(new Event(CHANGED_EVENT));
        } else if (found.outcome === "refused") {
          move({ status: "refused", error: found.error, message: errorMessage(found.error) });
        } else {
          move({ status: "idle", error: null, message: latest.current.guarded ? NOT_DONE_GUARDED : NOT_DONE });
        }
      } catch {
        // The check failing says nothing about the action, so it is still unknown.
        move({ status: "unknown", error: lost, message: STILL_UNKNOWN });
      }
    },
    [move],
  );

  const start = useCallback(
    async (...args: A) => {
      if (status.current !== "idle" && status.current !== "refused") return;
      const { run, check } = latest.current;
      pendingCheck.current = () => check(...args);
      move({ status: "sending", message: SENDING });
      try {
        move({ status: "succeeded", result: await run(...args), message: null });
      } catch (err) {
        if (isRefusal(err)) move({ status: "refused", error: err, message: errorMessage(err) });
        else await readBack(err);
      }
    },
    [move, readBack],
  );

  const lost = state.error;
  const recheck = useCallback(async () => {
    if (status.current === "unknown") await readBack(lost);
  }, [readBack, lost]);

  const reset = useCallback(() => {
    if (status.current === "succeeded" || status.current === "refused") move({ status: "idle", message: null });
  }, [move]);

  return {
    status: state.status,
    result: state.result,
    error: state.error ?? null,
    message: state.message,
    busy: state.status === "sending" || state.status === "checking",
    start,
    recheck,
    reset,
  };
}
