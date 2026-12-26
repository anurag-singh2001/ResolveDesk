import { useEffect, useId, useRef } from "react";
import type { ReactNode, RefObject } from "react";
import { Button } from "./ui";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface ConfirmPanelProps {
  title: string;
  /** What will happen, exactly. May hold fields. */
  children?: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** Shown on the confirm button while `busy`. */
  busyLabel?: string;
  confirmVariant?: "solid" | "soft" | "danger";
  busy?: boolean;
  confirmDisabled?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  /** Where focus goes on closing, if the button that opened the panel is not on the page then. */
  returnFocusRef?: RefObject<HTMLElement | null>;
  "data-testid"?: string;
}

/** An in-page "are you sure?". Render it only while it is open. Focus starts on the safe choice and
 * stays inside; Escape cancels, except while busy, when it is too late to take back; closing returns
 * focus to the button that opened it. */
export function ConfirmPanel({
  title,
  children,
  confirmLabel,
  cancelLabel = "Cancel",
  busyLabel = "Sending…",
  confirmVariant = "soft",
  busy = false,
  confirmDisabled = false,
  onConfirm,
  onCancel,
  returnFocusRef,
  "data-testid": testId,
}: ConfirmPanelProps) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  // Read while rendering the first time: by the first effect, focus may have moved already.
  const opener = useRef(document.activeElement);
  const live = useRef({ busy, onCancel });
  live.current = { busy, onCancel };

  useEffect(() => {
    const from = opener.current;
    return () => {
      // The panel is gone, so its focus fell to the body. Anything else means the caller moved it.
      if (document.activeElement && document.activeElement !== document.body) return;
      if (from instanceof HTMLElement && from !== document.body && from.isConnected) from.focus();
      else returnFocusRef?.current?.focus();
    };
  }, [returnFocusRef]);

  // Both buttons are disabled while busy and would drop focus, so the panel itself holds it.
  useEffect(() => {
    if (busy) panel.current?.focus();
    else cancel.current?.focus();
  }, [busy]);

  // On the document, so the keys still work after a click elsewhere on the page.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const root = panel.current;
      if (!root || e.defaultPrevented) return;
      if (e.key === "Escape") {
        if (live.current.busy) return;
        e.preventDefault();
        live.current.onCancel();
        return;
      }
      if (e.key !== "Tab") return;
      const stops = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const at = document.activeElement;
      const first = stops[0] ?? root;
      const last = stops[stops.length - 1] ?? root;
      const outside = !root.contains(at);
      if (e.shiftKey ? outside || at === first || at === root : outside || at === last || stops.length === 0) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div
      ref={panel}
      role="alertdialog"
      tabIndex={-1}
      aria-labelledby={`${id}-title`}
      aria-describedby={children ? `${id}-body` : undefined}
      aria-busy={busy || undefined}
      data-testid={testId}
      className="fade-in rounded-md border border-border p-card"
    >
      <p id={`${id}-title`} className="text-body font-semibold text-foreground">
        {title}
      </p>
      {children && (
        <div id={`${id}-body`} className="mt-1 text-body text-muted-foreground">
          {children}
        </div>
      )}
      <div className="mt-row flex flex-wrap gap-control">
        <Button ref={cancel} variant="outline" disabled={busy} onClick={onCancel}>
          {cancelLabel}
        </Button>
        <Button variant={confirmVariant} loading={busy} busyLabel={busyLabel} disabled={confirmDisabled} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
      <span role="status" className="sr-only">
        {busy ? busyLabel : ""}
      </span>
    </div>
  );
}
