import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage } from "../api/client";
import type { PendingApproval } from "../api/types";
import { conflictKind } from "./approvals";
import { useAction } from "./useAction";
import type { CheckResult } from "./useAction";

export const SETTLED = "This proposal has already been decided or replaced.";
export const RULES_LOADING = "Loading what the rules allow now…";
export const STILL_WAITING = "Waiting for the customer. This can't be approved until the customer answers or the time runs out.";
export const UNEXPECTED_CONFLICT =
  "The server didn't accept this, because of where the proposal stands now. Check the latest details before you try again.";

/** What one part of the page (decide, switch, ask) is in the middle of. */
export type Engaged = "idle" | "confirming" | "sending";

export interface ProposalPart {
  proposal: PendingApproval;
  /** Goes up when a re-read changed something that matters to a decision. */
  version: number;
  /** Why nothing may be sent right now (offline, or details known to be old); null when it may. */
  blocked: string | null;
  onEngage: (state: Engaged) => void;
  /** The proposal can no longer be acted on. */
  onSettled: () => void;
  /** The server refused, so what is on screen may be old: read it again. */
  onStale: () => void;
}

interface Options<Body, T> extends Omit<ProposalPart, "proposal"> {
  run: (body: Body) => Promise<T>;
  check: (body: Body) => Promise<CheckResult<T>>;
  onDone: (result: T) => void;
  /** Better words for a refusal than the general ones. */
  describe?: (err: unknown) => string | undefined;
}

export interface ProposalActionState<Body, T> {
  status: ReturnType<typeof useAction<[Body], T>>["status"];
  result: T | undefined;
  busy: boolean;
  /** What the confirm step is about; null when it is closed. While sending: what was sent. */
  asking: Body | null;
  ask: (body: Body) => void;
  cancel: () => void;
  send: () => void;
  recheck: () => Promise<void>;
  /** What to say outside the confirm step, if anything. */
  message: { tone: "warning" | "danger"; text: string } | null;
  settled: boolean;
}

/** useAction with a confirm step, for one proposal. The step belongs to the version it was opened
 * on, so it is gone in the very render that shows something different. */
export function useProposalAction<Body, T>(options: Options<Body, T>): ProposalActionState<Body, T> {
  const { version, describe } = options;
  const action = useAction<[Body], T>({
    run: options.run,
    check: options.check,
    guarded: true, // one decision, one replacement and one question per proposal
  });
  const { status, start, error, busy } = action;
  const [step, setStep] = useState<{ body: Body; version: number } | null>(null);
  const [sent, setSent] = useState<Body | null>(null);
  const [refusedAt, setRefusedAt] = useState(version);
  const live = useRef(options);
  live.current = options;

  // Not merely hidden: it must not come back by itself when the block ends.
  if (options.blocked && step) setStep(null);
  const open = !options.blocked && step !== null && step.version === version ? step.body : null;
  const asking = busy ? sent : open;

  const send = () => {
    if (open === null) return;
    setSent(open);
    setStep(null);
    void start(open);
  };

  const engaged: Engaged = busy || status === "unknown" ? "sending" : asking !== null ? "confirming" : "idle";
  useEffect(() => {
    live.current.onEngage(engaged);
  }, [engaged]);
  useEffect(() => () => live.current.onEngage("idle"), []);

  const kind = status === "refused" ? conflictKind(error) : null;
  const { result } = action;
  useEffect(() => {
    if (status === "succeeded") live.current.onDone(result as T);
  }, [status, result]);
  useEffect(() => {
    if (status !== "refused") return;
    setRefusedAt(live.current.version);
    if (conflictKind(error) === "settled") live.current.onSettled();
    else live.current.onStale();
  }, [status, error]);

  let message: ProposalActionState<Body, T>["message"] = null;
  if (asking !== null) message = null;
  else if (kind === "settled") message = { tone: "warning", text: SETTLED };
  else if (kind === "waiting") {
    // Once the re-read shows the open question, the page itself says this.
    if (refusedAt === version) message = { tone: "warning", text: STILL_WAITING };
  } else if (status === "refused") {
    message = { tone: kind ? "warning" : "danger", text: describe?.(error) ?? (kind ? UNEXPECTED_CONFLICT : errorMessage(error)) };
  } else if (action.message) message = { tone: "warning", text: action.message };

  return {
    status,
    result,
    busy,
    asking,
    ask: useCallback((body: Body) => setStep({ body, version: live.current.version }), []),
    cancel: useCallback(() => setStep(null), []),
    send,
    recheck: action.recheck,
    message,
    settled: kind === "settled",
  };
}

/** Focus for a part whose confirm step can go away by itself, or be replaced by its result. Put
 * the ref on a wrapper that stays (tabIndex -1). */
export function useFocusAfter(step: { asking: unknown }) {
  const box = useRef<HTMLDivElement>(null);
  const isOpen = step.asking !== null;
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !isOpen && (!document.activeElement || document.activeElement === document.body)) box.current?.focus();
    wasOpen.current = isOpen;
  }, [isOpen]);
  return box;
}
