import { useLayoutEffect } from "react";
import type { RefObject } from "react";

/** Room between the header and what scrolls to just under it, for the focus ring. */
const GAP_PX = 8;

let quiet = false;

/** For code that places the page itself (Back, section links): this focus must not scroll. */
export function focusQuietly(el: HTMLElement) {
  quiet = true;
  try {
    el.focus({ preventScroll: true });
  } finally {
    quiet = false;
  }
}

/** Where content starts to be visible: the bottom of the header while it is stuck, else 0. */
function clearFrom(header: HTMLElement): number {
  if (getComputedStyle(header).position !== "sticky") return 0;
  const { height } = header.getBoundingClientRect();
  return height > 0 ? Math.ceil(height) + GAP_PX : 0;
}

/** Keeps a sticky header from covering what matters. Its real height, which changes with the width,
 * the zoom and the language, becomes the page's scroll padding: section links and browser focus
 * scrolling stop below it. A browser does not scroll for an item it already counts as in view, so
 * focus that lands under the header is moved clear here. Never on a mouse press (the page would move
 * under the pointer) and never for `focusQuietly`. */
export function useHeaderClearance(ref: RefObject<HTMLElement>) {
  useLayoutEffect(() => {
    const header = ref.current;
    if (!header) return;
    const root = document.documentElement;
    const measure = () => root.style.setProperty("--header-clearance", `${clearFrom(header)}px`);
    measure();
    const sizes = new ResizeObserver(measure);
    sizes.observe(header);

    let pressing = false;
    let frame = 0;
    const press = () => {
      pressing = true;
    };
    const release = () => {
      pressing = false;
    };
    const onFocus = (e: FocusEvent) => {
      const el = e.target;
      if (quiet || pressing || !(el instanceof HTMLElement) || header.contains(el)) return;
      cancelAnimationFrame(frame);
      // After the browser's own scrolling, and still before the next paint.
      frame = requestAnimationFrame(() => {
        if (document.activeElement !== el) return;
        const clear = clearFrom(header);
        if (!clear) return;
        // The question matters as much as its focused button, if both fit.
        const dialog = el.closest<HTMLElement>('[role="alertdialog"]');
        const fits = dialog && dialog.getBoundingClientRect().height <= window.innerHeight - clear;
        const { top, height } = (fits ? dialog : el).getBoundingClientRect();
        if (height > 0 && top < clear) window.scrollBy(0, top - clear);
      });
    };
    window.addEventListener("resize", measure);
    document.addEventListener("mousedown", press, true);
    document.addEventListener("mouseup", release, true);
    document.addEventListener("keydown", release, true);
    document.addEventListener("focusin", onFocus);
    return () => {
      cancelAnimationFrame(frame);
      sizes.disconnect();
      window.removeEventListener("resize", measure);
      document.removeEventListener("mousedown", press, true);
      document.removeEventListener("mouseup", release, true);
      document.removeEventListener("keydown", release, true);
      document.removeEventListener("focusin", onFocus);
      root.style.removeProperty("--header-clearance");
    };
  }, [ref]);
}
