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

const CONTROL = "button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])";

/** Keeps the keyboard inside `box` while an action goes through its steps. A confirm step, "Check
 * again" and the button itself replace or disable each other; when the one with focus goes, the first
 * control left in the box gets it, or the box itself. Give the box `tabIndex={-1}`; it must stay on
 * the page. Someone who clicked or tabbed elsewhere is left there. */
export function useKeepFocus(box: RefObject<HTMLElement | null>, busy: boolean) {
  const inside = useRef(false);
  useEffect(() => {
    const track = (e: Event) => {
      inside.current = Boolean(box.current?.contains(e.target as Node));
    };
    document.addEventListener("focusin", track);
    document.addEventListener("pointerdown", track);
    return () => {
      document.removeEventListener("focusin", track);
      document.removeEventListener("pointerdown", track);
    };
  }, [box]);
  // After every render on purpose: any of them may have taken the focused control away.
  useEffect(() => {
    if (busy || !inside.current || !lost()) return;
    (box.current?.querySelector<HTMLElement>(CONTROL) ?? box.current)?.focus({ preventScroll: true });
  });
}

/** The same for "Try again", which goes away when it works. */
export function useFocusAfterRetry(target: RefObject<HTMLElement | null>, error: unknown) {
  const failed = useRef(false);
  const failing = error != null;
  if (failing) failed.current = true;
  useFocusWhenLost(target, !failing && failed.current);
}
