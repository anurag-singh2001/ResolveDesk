import { useState } from "react";
import type { PdfDeadline, PdfHold, PdfRetention } from "../api/types";
import { Alert, Badge, Button, Card, Loading } from "../components/ui";

type PanelProps = {
  preview?: PdfRetention;
  loading: boolean;
  disabled: boolean;
  onReload: () => void;
  onSave: (days: number) => void;
};

export function PolicyPdfRetention({ preview, loading, disabled, onReload, onSave }: PanelProps) {
  return (
    <section aria-labelledby="pdf-retention-title">
      <Card className="space-y-4 p-4 text-sm sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="pdf-retention-title" className="font-montserrat text-base font-semibold text-foreground">PDF retention</h3>
          <Button variant="soft" disabled={disabled || loading} onClick={onReload}>Refresh preview</Button>
        </div>
        {loading ? <Loading label="Checking PDF deadlines…" /> : !preview ? (
          <Alert>PDF deadlines are unavailable. Refresh the preview before making changes.</Alert>
        ) : (
          <>
            <p className="text-muted-foreground">
              Withdrawn PDFs stop being used immediately. Unpublished drafts retire after 30 days.
              This business keeps extracted data for {preview.days} {preview.days === 1 ? "day" : "days"} after retirement.
            </p>
            <RetentionForm key={preview.days} days={preview.days} disabled={disabled} onSave={onSave} />
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-medium text-foreground">Cleanup preview</h4>
              <Badge tone={preview.enabled ? "live" : "muted"}>{preview.enabled ? "Cleanup enabled" : "Cleanup disabled"}</Badge>
            </div>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {Object.entries({
                "Due": preview.due, "Overdue": preview.overdue, "On hold": preview.held,
                "Needs review": preview.needs_review, "Purged": preview.purged,
              }).map(([label, count]) => (
                <div className="rounded-md border border-border px-3 py-2" key={label}>
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="mt-1 text-lg font-semibold tabular-nums text-foreground">{count}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-muted-foreground">Previewing never deletes data. A hold pauses deletion only. Deadlines use real time, independent of the demo clock.</p>
            {preview.overdue > 0 && <Alert tone="warning">Cleanup is overdue. Ask an operator to check the cleanup schedule and failures.</Alert>}
            {preview.needs_review > 0 && <Alert tone="warning">Some deadlines cannot be verified. Ask an operator to review these records before cleanup.</Alert>}
          </>
        )}
      </Card>
    </section>
  );
}

function RetentionForm({ days, disabled, onSave }: Pick<PanelProps, "disabled" | "onSave"> & { days: number }) {
  const [value, setValue] = useState(String(days));
  const valid = Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= 30;
  return (
    <form className="space-y-2" onSubmit={(event) => {
      event.preventDefault();
      if (!disabled && valid && days !== Number(value)) onSave(Number(value));
    }}>
      <div className="flex flex-wrap items-end gap-3">
        <label className="font-medium text-foreground">
          Retention days
          <input type="number" required min={1} max={30} step={1} value={value}
            aria-describedby="retention-days-help" disabled={disabled}
            onChange={(event) => setValue(event.target.value)}
            className="mt-1 block h-10 w-32 rounded-md border border-border bg-background px-3" />
        </label>
        <Button type="submit" disabled={disabled || !valid || Number(value) === days}>Save retention</Button>
      </div>
      <p id="retention-days-help" className="text-xs text-muted-foreground">Choose 1–30 whole days. Changes apply only to future retirements.</p>
    </form>
  );
}

function utc(value: string) {
  return <time dateTime={value}>{new Date(value).toISOString().slice(0, 19).replace("T", " ")} UTC</time>;
}

export function isRetired(item: PdfDeadline, asOf: string) {
  return !!item.purged_at || item.reason === "quarantined"
    || (!!item.cutoff && Date.parse(item.cutoff) <= Date.parse(asOf));
}

export function PdfDeadlines({ item, asOf, disabled, onSave }: {
  item: PdfDeadline;
  asOf: string;
  disabled: boolean;
  onSave: (hold: PdfHold) => void;
}) {
  const [hold, setHold] = useState(item.hold);
  return (
    <div className="mt-3 space-y-2 border-t border-border pt-3 text-xs text-muted-foreground">
      {item.cutoff ? <p>{isRetired(item, asOf) ? "Retired" : item.draft_expires_at ? "Draft retires" : "Retires"} {utc(item.cutoff)}</p> :
        item.reason ? <p>Retirement deadline needs review.</p> :
        item.draft_expires_at && <p>Draft retires {utc(item.draft_expires_at)}</p>}
      {item.due_at && <p>Cleanup due {utc(item.due_at)}</p>}
      {item.hold && <Badge tone="warning">{item.hold === "legal" ? "Legal hold" : "Investigation hold"}</Badge>}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex flex-wrap items-center gap-2 font-medium text-foreground">
          Deletion hold
          <select value={hold ?? ""} disabled={disabled}
            onChange={(event) => setHold((event.target.value || null) as PdfHold)}
            className="h-10 rounded-md border border-border bg-background px-2 text-sm font-normal">
            <option value="">No hold</option>
            <option value="investigation">Investigation</option>
            <option value="legal">Legal</option>
          </select>
        </label>
        <Button variant="soft" disabled={disabled || item.hold === hold} onClick={() => onSave(hold)}>
          {item.hold && !hold ? "Release hold" : "Save hold"}
        </Button>
      </div>
      {item.hold && !hold && <p>Once released, a due document can be purged on the next enabled run.</p>}
    </div>
  );
}
