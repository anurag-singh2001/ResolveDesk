import { useRef } from "react";
import type { ReactNode } from "react";
import { Button } from "./ui";

/** A row of filters with "Clear filters" once one of them is on. Pair it with useFilters. */
export function FilterBar({
  label,
  active,
  onClear,
  children,
}: {
  /** Names the group for screen readers, e.g. "Filter cases to handle". */
  label: string;
  active: boolean;
  onClear: () => void;
  children: ReactNode;
}) {
  const bar = useRef<HTMLDivElement>(null);

  function clear() {
    onClear();
    // The button goes away with the filters. Without this, focus would fall to the page's start.
    bar.current?.querySelector<HTMLElement>("select:not(:disabled), input:not(:disabled), button:not(:disabled)")?.focus();
  }

  return (
    <div ref={bar} role="group" aria-label={label} className="mb-4 flex flex-wrap items-center gap-3">
      {children}
      {active && (
        <Button variant="quiet" onClick={clear}>
          Clear filters
        </Button>
      )}
    </div>
  );
}
