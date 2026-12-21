import type { TimelineEntry } from "../api/types";
import { formatDateTime } from "../lib/format";
import { stageMeta } from "../lib/stages";
import { Card, cx, ErrorState, Loading } from "./ui";
import type { AsyncState } from "../lib/useApi";

export function CaseHistory({ timeline }: { timeline: AsyncState<TimelineEntry[] | null> }) {
  if (timeline.data === null && !timeline.error) return null;
  return (
    <Card className="min-w-0 p-4 sm:p-5">
      <h2 className="mb-4 font-montserrat text-base font-semibold text-foreground">Case history</h2>
      {timeline.loading ? <Loading label="Loading history…" /> : timeline.error ? (
        <ErrorState error={timeline.error} onRetry={timeline.reload} />
      ) : <Timeline entries={timeline.data ?? []} />}
    </Card>
  );
}

function Timeline({ entries }: { entries: TimelineEntry[] }) {
  if (entries.length === 0) return <p className="text-sm text-muted-foreground">No updates yet.</p>;
  return (
    <ol className="relative space-y-5 border-l border-border pl-5">
      {entries.map((e, i) => {
        const tone = stageMeta(e.stage).tone;
        return (
          <li key={`${e.at}-${i}`} className="relative">
            <span
              aria-hidden="true"
              className={cx(
                "absolute -left-[1.6rem] top-1 h-2.5 w-2.5 rounded-full border bg-background ring-4 ring-background",
                tone === "success"
                  ? "border-green-600 dark:border-green-400"
                  : tone === "danger"
                    ? "border-red-600 dark:border-red-400"
                    : tone === "warning" || tone === "info"
                      ? "border-yellow-600 dark:border-yellow-400"
                      : "border-muted-foreground",
              )}
            />
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <h3 className="text-sm font-medium text-foreground">{e.title}</h3>
              <time dateTime={e.at} className="text-xs text-muted-foreground">
                {formatDateTime(e.at)}
              </time>
            </div>
            {e.text && <p className="mt-0.5 text-sm text-muted-foreground">{e.text}</p>}
          </li>
        );
      })}
    </ol>
  );
}
