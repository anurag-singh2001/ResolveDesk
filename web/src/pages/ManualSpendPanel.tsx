import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { ManualSpend } from "../api/types";
import { Alert, Button, Card, ErrorState, Field, inputClass, useInvalidFocus } from "../components/ui";
import { formatPaise, parseRupeesToPaise } from "../lib/money";
import { Updating } from "../components/states";
import { newKey } from "../lib/newKey";
import { useAction, type CheckResult } from "../lib/useAction";
import { useApi } from "../lib/useApi";

type Entry = Parameters<typeof api.enterSpend>[0];

const OTHER_DETAILS =
  "An entry from this form was already saved with other details. Check the list below. Save again only if this is a separate entry.";

/** The saved entry with this key, if the server has it. Read only. An earlier send of the same form
 * may have landed with other details: that is a conflict, as the server would say, not "saved". */
async function findSaved(entry: Entry): Promise<CheckResult<ManualSpend>> {
  const mix = await api.channelMix();
  const row = mix.manual_spend.find((r) => r.idempotency_key === entry.idempotency_key);
  if (!row) return { outcome: "not_done" };
  const same =
    row.amount_paise === entry.amount_paise &&
    row.channel === entry.channel.toLowerCase() && // the server stores it in lowercase
    row.period_start === entry.period_start &&
    row.period_end === entry.period_end;
  return same ? { outcome: "done", result: row } : { outcome: "refused", error: new ApiError(409, OTHER_DETAILS) };
}

/** S12.7: HQ enters offline spend (e.g. aggregator ads) in rupees. The amount is turned into
 * integer paise with digit maths here and checked again by POST /growth/spend. */
export function ManualSpendPanel() {
  const { data, error: loadError, refreshing, refreshError, reload } = useApi(() => api.channelMix(), []);
  const [channel, setChannel] = useState("aggregator_ads");
  const [rupees, setRupees] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [errors, setErrors] = useState<{ amount?: string; start?: string; end?: string }>({});
  const { formRef, focusInvalid } = useInvalidFocus();
  // One key until this form is saved, even if it is edited after a lost answer: the first send may
  // still land, and entries cannot be deleted. The server then refuses the edited one (409).
  const key = useRef(newKey());
  const saving = useAction<[Entry], ManualSpend>({ run: api.enterSpend, check: findSaved, guarded: true });
  const { status } = saving;
  const conflict = status === "refused" && saving.error instanceof ApiError && saving.error.status === 409;
  const unknown = status === "unknown";
  const locked = saving.busy || unknown;

  useEffect(() => {
    if (status !== "succeeded" && !conflict) return;
    key.current = newKey();
    if (status === "succeeded") setRupees("");
    reload();
  }, [status, conflict, reload]);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (saving.busy) return;
    if (unknown) {
      void saving.recheck();
      return;
    }
    saving.reset();
    const paise = parseRupeesToPaise(rupees);
    if (paise === null || paise <= 0) {
      setErrors({ amount: "Enter an amount in rupees above zero, with at most two decimals, for example 1500 or 1500.50." });
      return focusInvalid();
    }
    if (!start || !end) {
      const missing = "Choose the first and last day the spend covers.";
      setErrors(start ? { end: missing } : { start: missing });
      return focusInvalid();
    }
    if (end < start) {
      setErrors({ end: "The last day cannot be before the first day." });
      return focusInvalid();
    }
    setErrors({});
    void saving.start({ channel: channel.trim(), amount_paise: paise, period_start: start, period_end: end, idempotency_key: key.current });
  }

  const rows = data?.manual_spend ?? [];
  const wrong = Object.keys(errors).length > 0;
  const problem = wrong || status === "sending" ? null : conflict ? OTHER_DETAILS : saving.message;
  return (
    <Card className="mt-6 p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">Add spend by hand</h2>
      <p className="mt-0.5 text-sm text-muted-foreground">
        For spend that happens outside the app, such as aggregator ads. It is kept as you type it and is not verified.
      </p>
      <form ref={formRef} className="mt-3 grid gap-3 sm:grid-cols-2" onSubmit={submit} noValidate>
        <Field label="Channel" htmlFor="spend-channel" hint="A short lowercase name, for example aggregator_ads.">
          <input id="spend-channel" className={inputClass} value={channel} readOnly={locked} onChange={(e) => setChannel(e.target.value)} />
        </Field>
        <Field label="Amount (₹)" htmlFor="spend-amount" error={errors.amount}>
          <input id="spend-amount" className={inputClass} inputMode="decimal" value={rupees} readOnly={locked} onChange={(e) => setRupees(e.target.value)} />
        </Field>
        <Field label="From" htmlFor="spend-start" error={errors.start}>
          <input id="spend-start" type="date" className={inputClass} value={start} readOnly={locked} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="To" htmlFor="spend-end" error={errors.end}>
          <input id="spend-end" type="date" className={inputClass} value={end} readOnly={locked} onChange={(e) => setEnd(e.target.value)} />
        </Field>
        <div className="sm:col-span-2">
          <Button type="submit" variant="soft" loading={saving.busy}>
            {/* The same button, so focus stays put when the outcome is unknown. */}
            {unknown ? "Check again" : "Save spend"}
          </Button>
        </div>
      </form>
      {problem && (
        <div className="mt-3">
          <Alert tone={status === "refused" ? "danger" : "warning"}>{problem}</Alert>
        </div>
      )}
      {status === "succeeded" && !wrong && (
        <div className="mt-3">
          <Alert tone="info">Saved. It now counts in the channel totals.</Alert>
        </div>
      )}
      {loadError != null && (
        <div className="mt-3">
          <ErrorState title="We couldn't load the saved spend." error={loadError} onRetry={reload} />
        </div>
      )}
      {data && <Updating active={refreshing} error={refreshError} onRetry={reload} />}
      {rows.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-muted-foreground" data-testid="manual-spend-list">
          {rows.map((r) => (
            <li key={r.id}>
              {formatPaise(r.amount_paise)} on {r.channel}, {r.period_start} to {r.period_end} (entered by hand, not verified)
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
