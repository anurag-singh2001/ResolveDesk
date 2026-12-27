import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { ProposedRemedy, StaffRemedyOptions } from "../api/types";
import { categoryLabel, humanize } from "../lib/format";
import { formatPaise, parseRupeesToPaise } from "../lib/money";
import { useAction } from "../lib/useAction";
import type { CheckResult } from "../lib/useAction";
import { useApi, useReloadWhen } from "../lib/useApi";
import { ActionNote, busyWords } from "./ActionNote";
import { ConfirmPanel } from "./ConfirmPanel";
import { CheckingNote } from "./ProposalOutcome";
import { SkeletonCard, Updating } from "./states";
import { Alert, Button, Card, ErrorState, Field, inputClass, useInvalidFocus } from "./ui";

export const MOVED_ON =
  "We got no answer, and this case has changed since. Check its current status on this page before you do anything else.";

interface Remedy {
  action: string;
  amount_paise: number;
  /** The case's stage when it was sent. */
  stage: string;
}
/** `needs_hq` is null when the case was read back: the case does not say. */
type Sent = Pick<ProposedRemedy, "action" | "amount_paise" | "status"> & { needs_hq: boolean | null };

/** Null when nobody has to decide this case (409), or this person may not. */
async function loadOptions(caseId: string): Promise<StaffRemedyOptions | null> {
  try {
    return await api.staffRemedyOptions(caseId);
  } catch (err) {
    if (err instanceof ApiError && [403, 404, 409].includes(err.status)) return null;
    throw err;
  }
}

async function findCategory(caseId: string, category: string): Promise<CheckResult<StaffRemedyOptions>> {
  const now = await loadOptions(caseId);
  if (!now) return { outcome: "refused", error: new ApiError(409, MOVED_ON) };
  return now.category === category ? { outcome: "done", result: now } : { outcome: "not_done" };
}

async function findProposal(caseId: string, sent: Remedy): Promise<CheckResult<Sent>> {
  const c = await api.caseStatus(caseId);
  if (c.stage === "awaiting_approval" && c.staff_review?.proposed_by_me && c.action === sent.action && c.amount_paise === sent.amount_paise) {
    return { outcome: "done", result: { action: sent.action, amount_paise: sent.amount_paise, status: "awaiting_approval", needs_hq: null } };
  }
  return c.stage === sent.stage ? { outcome: "not_done" } : { outcome: "refused", error: new ApiError(409, MOVED_ON) };
}

/** "Decide this case": for staff, on a case that needs a person. It only offers what the server
 *  says is allowed (GET remedy-options); the server checks every value again. When the case
 *  does not need a person nothing is shown. */
export function DecideCase({ caseId, stage, onChanged }: { caseId: string; stage: string; onChanged: () => void }) {
  const loaded = useApi(() => loadOptions(caseId), [caseId]);
  useReloadWhen(stage, loaded.reload);
  // What saving a category answered, until the next read replaces it.
  const [answer, setAnswer] = useState<{ over: StaffRemedyOptions | null | undefined; options: StaffRemedyOptions } | null>(null);
  const opts = answer && answer.over === loaded.data ? answer.options : loaded.data;
  const [draft, setDraft] = useState<string | null>(null);
  const [action, setAction] = useState("");
  const [amount, setAmount] = useState("");
  const [amountError, setAmountError] = useState<string | null>(null);
  // Belongs to the options it was opened on, so it is gone as soon as they change.
  const [step, setStep] = useState<{ remedy: Remedy; on: StaffRemedyOptions } | null>(null);
  const { formRef, focusInvalid } = useInvalidFocus();
  const select = useRef<HTMLSelectElement>(null);
  const proposeButton = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);

  const saving = useAction<[string], StaffRemedyOptions>({
    run: (category) => api.categorise(caseId, category),
    check: (category) => findCategory(caseId, category),
    guarded: true, // saving the same category again changes nothing
  });
  const proposing = useAction<[Remedy], Sent>({
    run: (r) => api.proposeRemedy(caseId, r.action, r.amount_paise),
    check: (r) => findProposal(caseId, r),
    guarded: true, // the server returns the same proposal for the same remedy
  });

  const { status: saveStatus, result: savedOptions } = saving;
  useEffect(() => {
    if (saveStatus === "refused") {
      void loaded.reload();
      onChanged();
    }
    if (saveStatus !== "succeeded" || !savedOptions) return;
    setAnswer({ over: loaded.data, options: savedOptions });
    setDraft(null);
    setAction("");
    setAmount("");
    setAmountError(null);
    select.current?.focus(); // the button is disabled now that nothing is left to save
    onChanged();
    // Once per answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saveStatus, savedOptions]);

  const { status: proposeStatus } = proposing;
  useEffect(() => {
    if (proposeStatus !== "succeeded" && proposeStatus !== "refused") return;
    if (proposeStatus === "succeeded") box.current?.focus();
    else void loaded.reload();
    onChanged();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [proposeStatus]);

  // "Is awaiting approval" was true when the server said it. Once the case leaves that stage it is not.
  const lastStage = useRef(stage);
  useEffect(() => {
    if (lastStage.current === "awaiting_approval" && stage !== "awaiting_approval" && proposeStatus === "succeeded") proposing.reset();
    lastStage.current = stage;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage]);

  const heading = <h2 className="mb-3 text-sm font-semibold text-foreground">Decide this case</h2>;
  const sent = proposeStatus === "succeeded" ? proposing.result : undefined;
  if (sent) {
    return (
      <div ref={box} tabIndex={-1}>
        <Card className="p-4">
          {heading}
          <p className="text-sm text-foreground" role="status">
            {humanize(sent.action)} of {formatPaise(sent.amount_paise)}{" "}
            {sent.status === "awaiting_approval" ? "is awaiting approval by someone else." : `is already ${sent.status}.`}
          </p>
          {sent.needs_hq && <p className="mt-2 text-xs text-muted-foreground">This amount needs an HQ owner to approve it.</p>}
        </Card>
      </div>
    );
  }
  // An escalated case is the one that has this card, so only there is room kept for it.
  if (loaded.loading) return stage === "escalated" ? <SkeletonCard lines={3} label="Loading what you can decide…" className="h-72" /> : null;
  if (loaded.error != null) {
    return (
      <Card className="p-4">
        {heading}
        <ErrorState error={loaded.error} title="We couldn't load what you can decide." onRetry={loaded.reload} />
      </Card>
    );
  }
  const saveUnknown = saveStatus === "unknown";
  const proposeUnknown = proposeStatus === "unknown";
  const locked = saving.busy || saveUnknown || proposing.busy || proposeUnknown;
  if (!opts && !locked && saveStatus !== "refused" && proposeStatus !== "refused") return null;

  const chosen = opts?.options.find((o) => o.action === action) ?? opts?.options[0];
  const changed = opts != null && draft !== null && draft !== (opts.category ?? "");
  const open = proposing.busy ? step : step && step.on === opts && !changed ? step : null;

  function ask(e: FormEvent) {
    e.preventDefault();
    if (proposing.busy) return;
    if (proposeUnknown) {
      void proposing.recheck();
      return;
    }
    if (!chosen || !opts || locked) return;
    proposing.reset();
    const paise = parseRupeesToPaise(amount);
    if (paise === null) {
      setAmountError("Enter the amount in rupees, for example 120 or 120.50.");
      focusInvalid();
      return;
    }
    setAmountError(null);
    setStep({ remedy: { action: chosen.action, amount_paise: paise, stage }, on: opts });
  }

  function saveCategory() {
    if (saveUnknown) void saving.recheck();
    else if (draft) {
      saving.reset();
      void saving.start(draft);
    }
  }

  return (
    <Card className="p-4">
      {heading}
      <div className="space-y-3">
        {loaded.refreshError != null && <Updating active={false} error={loaded.refreshError} onRetry={loaded.reload} />}
        {opts && (
          <Field label="Category" htmlFor="decide-category" hint="Nothing changes until you press Save category.">
            <select ref={select} id="decide-category" className={inputClass} value={draft ?? opts.category ?? ""} disabled={locked || open !== null} onChange={(e) => setDraft(e.target.value)}>
              {!opts.category && <option value="">Choose a category</option>}
              {opts.categories.map((c) => (
                <option key={c} value={c}>
                  {categoryLabel(c)}
                </option>
              ))}
            </select>
          </Field>
        )}
        <ActionNote action={saving} />
        {saveStatus === "succeeded" && !changed && <Alert tone="info">Category saved: {categoryLabel(opts?.category)}.</Alert>}
        {(opts || saving.busy || saveUnknown) && (
          <Button variant="outline" loading={saving.busy} busyLabel={saveStatus === "checking" ? "Checking…" : "Saving…"} disabled={!saveUnknown && (!changed || !draft || locked)} onClick={saveCategory}>
            {saveUnknown ? "Check again" : "Save category"}
          </Button>
        )}
        {changed && <p className="text-xs text-muted-foreground">Save this category to see the remedies for it.</p>}
        {opts && !changed && opts.options.length === 0 && opts.note && <p className="text-xs text-muted-foreground">{opts.note}</p>}
        {((chosen && !changed) || proposing.busy || proposeUnknown) && (
          <form ref={formRef} onSubmit={ask} className="space-y-3" noValidate>
            {chosen && (
              <>
                <Field label="Remedy" htmlFor="decide-action">
                  <select id="decide-action" className={inputClass} value={chosen.action} disabled={locked || open !== null} onChange={(e) => setAction(e.target.value)}>
                    {opts?.options.map((o) => (
                      <option key={o.action} value={o.action}>
                        {humanize(o.action)}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Amount (₹)" htmlFor="decide-amount" hint={`Allowed: ${formatPaise(chosen.min_paise)} to ${formatPaise(chosen.max_paise)}`} error={amountError}>
                  <input id="decide-amount" inputMode="decimal" className={inputClass} value={amount} readOnly={locked || open !== null} onChange={(e) => setAmount(e.target.value)} />
                </Field>
              </>
            )}
            {!open && (
              <>
                <ActionNote action={proposing} />
                <Button ref={proposeButton} type="submit" variant="soft" loading={proposing.busy} busyLabel={busyWords(proposeStatus)} disabled={!proposeUnknown && (locked || !amount.trim())}>
                  {proposeUnknown ? "Check again" : "Propose for approval"}
                </Button>
              </>
            )}
          </form>
        )}
        {open && (
          <ConfirmPanel
            title={`Propose ${humanize(open.remedy.action).toLowerCase()} of ${formatPaise(open.remedy.amount_paise)}?`}
            confirmLabel="Yes, propose it"
            busy={proposing.busy}
            busyLabel={busyWords(proposeStatus)}
            onConfirm={() => void proposing.start(open.remedy).then(() => setStep(null))}
            onCancel={() => setStep(null)}
            returnFocusRef={proposeButton}
          >
            Someone else must approve it. Nothing is paid before that.
            <CheckingNote status={proposeStatus} />
          </ConfirmPanel>
        )}
        {!chosen && proposeStatus === "refused" && <ActionNote action={proposing} />}
      </div>
    </Card>
  );
}
