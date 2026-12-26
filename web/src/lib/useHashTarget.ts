import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { focusQuietly } from "./headerClearance";

/** Deep links from the HQ home (S23): `/growth#signal-<id>` or `/privacy-requests#request-<id>`
 * open the list with that record scrolled into view, focused and marked. The list loads after
 * the route, so the browser's own jump to the anchor would miss it; this runs once the data is
 * in. Returns the target element id ("" when the URL has no hash), for the row's highlight. */
export function useHashTarget(ready: boolean): string {
  const { hash } = useLocation();
  const target = hashId(hash);
  useEffect(() => {
    if (!ready || !target) return;
    const el = document.getElementById(target);
    if (!el) return;
    el.scrollIntoView?.({ block: "center" });
    focusQuietly(el);
  }, [ready, target]);
  return target;
}

/** The element id a URL hash names; "" when there is none or it is not valid percent-encoding
 * (a hand-edited "#%E0%A4" must not crash the page). */
export function hashId(hash: string): string {
  if (!hash.startsWith("#")) return "";
  try {
    return decodeURIComponent(hash.slice(1));
  } catch {
    return "";
  }
}

/** The ring that marks the record a deep link opened. Outline only, so it reads in light and
 * dark themes alike. */
export const hashTargetClass = "rounded-md outline outline-2 outline-offset-2 outline-ring";
