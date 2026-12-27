import { useEffect, useRef, type RefObject } from "react";

/** No control holds the keyboard: the one that did is gone, or was just disabled. */
function lost(): boolean {
  const at = document.activeElement;
  return !at || at === document.body || at.matches(":disabled");
}

/** When `now` becomes true, focus `target` if the control that had focus went away. Give the target
 * `tabIndex={-1}`. Someone who moved on to another control is left where they are. */
export function useFocusWhenLost(target: RefObject<HTMLElement | null>, now: boolean) {
  const before = useRef(now);
  useEffect(() => {
    if (now && !before.current && lost()) target.current?.focus({ preventScroll: true });
    before.current = now;
  }, [now, target]);
}

/** The same for "Try again", which goes away when it works. */
export function useFocusAfterRetry(target: RefObject<HTMLElement | null>, error: unknown) {
  const failed = useRef(false);
  const failing = error != null;
  if (failing) failed.current = true;
  useFocusWhenLost(target, !failing && failed.current);
}
