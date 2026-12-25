import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** Deep links from the HQ home (S23): `/growth#signal-<id>` or `/privacy-requests#request-<id>`
 * open the list with that record scrolled into view, focused and marked. The list loads after
 * the route, so the browser's own jump to the anchor would miss it; this runs once the data is
 * in. Returns the target element id ("" when the URL has no hash), for the row's highlight. */
export function useHashTarget(ready: boolean): string {
  const { hash } = useLocation();
  const target = hash.startsWith("#") ? decodeURIComponent(hash.slice(1)) : "";
  useEffect(() => {
    if (!ready || !target) return;
    const el = document.getElementById(target);
    if (!el) return;
    el.scrollIntoView?.({ block: "center" });
    el.focus?.({ preventScroll: true });
  }, [ready, target]);
  return target;
}

/** The ring that marks the record a deep link opened. Outline only, so it reads in light and
 * dark themes alike. */
export const hashTargetClass = "rounded-md outline outline-2 outline-offset-2 outline-ring";
