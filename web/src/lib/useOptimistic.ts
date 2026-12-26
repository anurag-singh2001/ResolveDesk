import { useCallback, useEffect, useRef, useState } from "react";
import { UnknownOutcomeError } from "../api/client";

export interface OptimisticState<T> {
  /** What to show: the newest choice, or the saved value once a refused choice is undone. */
  value: T;
  /** Shows `next` at once and saves it. */
  update: (next: T) => void;
  saving: boolean;
  /** Why the last choice was undone; pass it to errorMessage(). Stays until dismissed or until
   * the next update. */
  error: unknown;
  dismiss: () => void;
}

/** For low-risk choices only: marking a notice read, saved view choices. Money, approvals,
 * campaigns, policy, consent, privacy and case status use useAction instead, because those may
 * never show a result the server has not confirmed.
 *
 * `saved` is the value the server last gave; use a primitive or a stable reference. `save` must
 * set the value outright, so that sending the same one twice changes nothing. `read` returns what
 * the server has now: a save that got no answer may have worked, so it is asked before undoing. */
export function useOptimistic<T>(saved: T, save: (next: T) => Promise<unknown>, read: () => Promise<T>): OptimisticState<T> {
  // The last value known to be saved. A newer `saved` from the caller replaces it.
  const base = useRef({ saved, value: saved });
  if (!Object.is(base.current.saved, saved)) base.current = { saved, value: saved };

  const [choice, setChoice] = useState<{ value: T } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const newest = useRef(0);
  // One save at a time, so the server also receives the choices in the order they were made.
  const queue = useRef<Promise<void>>(Promise.resolve());
  const saveRef = useRef(save);
  saveRef.current = save;
  const readRef = useRef(read);
  readRef.current = read;
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const update = useCallback((next: T) => {
    const mine = ++newest.current;
    setChoice({ value: next });
    setError(null);
    const send = saveRef.current;
    queue.current = queue.current.then(async () => {
      let failure: { err: unknown } | null = null;
      try {
        await send(next);
        base.current = { ...base.current, value: next };
      } catch (err) {
        failure = { err };
        if (err instanceof UnknownOutcomeError) {
          try {
            const now = await readRef.current();
            base.current = { ...base.current, value: now };
            if (Object.is(now, next)) failure = null;
          } catch {
            // Still not known: show the last value that is, and say the choice may have been saved.
          }
        }
      }
      // A newer choice is already on screen; only its own answer may change what shows.
      if (mine !== newest.current || !mounted.current) return;
      setChoice(null);
      if (failure) setError(failure.err);
    });
  }, []);

  const dismiss = useCallback(() => setError(null), []);

  return { value: choice ? choice.value : base.current.value, update, saving: choice !== null, error, dismiss };
}
