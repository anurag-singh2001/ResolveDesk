import { useEffect, useId, useState } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { RemedyOption } from "../api/types";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { busyWords } from "./ActionNote";
import { Alert, Button, Card, ErrorState } from "./ui";

/** Radio list of the remedies the rule allows. All text (amount, timing) comes from the server. */
export function RemedyChoice({
  options,
  value,
  onChange,
  disabled = false,
  error,
}: {
  options: RemedyOption[];
  value: string;
  onChange: (code: string) => void;
  disabled?: boolean;
  error?: string;
}) {
  const errorId = useId();
  if (options.length < 2) return null; // a single option is not a choice
  return (
    <fieldset className="space-y-2" disabled={disabled} aria-describedby={error ? errorId : undefined}>
      <legend className="text-sm font-medium text-foreground">How would you like this settled?</legend>
      {options.map((o) => (
        <label
          key={o.code}
          className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3 has-[:checked]:border-foreground"
        >
          <input
            type="radio"
            name="remedy_choice"
            value={o.code}
            checked={value === o.code}
            onChange={() => onChange(o.code)}
            className="mt-1 accent-current"
          />
          <span className="text-sm">
            <span className="block font-medium text-foreground">{o.title}</span>
            <span className="block text-foreground">{o.summary}</span>
            <span className="block text-xs text-muted-foreground">{o.timing}</span>
          </span>
        </label>
      ))}
      {error && <p id={errorId} className="text-body text-red-700 dark:text-red-400">{error}</p>}
    </fieldset>
  );
}

/** Case page, customer only: shown while the case is undecided and the rule offers a choice. */
const MOVED_ON = "We got no answer, and this case has moved on since, so your choice can't be changed now. The status on this page is current.";

const NOT_SAVED = "Your choice was not saved, and this case has moved on, so it can't be changed now.";

/** `open` is false once the case is past choosing. `onHold(true)` asks the page to keep this panel from
 * Save on, so that a refresh cannot take it away before it says whether the choice was saved. */
export function CaseRemedyChoice({ caseId, open = true, onHold }: { caseId: string; open?: boolean; onHold?: (hold: boolean) => void }) {
  const choices = useApi(() => api.caseRemedyOptions(caseId), [caseId]);
  const { reload } = choices;
  const chosen = choices.data?.chosen ?? null;
  // Nothing is preselected before a choice is saved: a filled circle would look like one.
  const [picked, setPicked] = useState<RemedyOption | null>(null);
  const value = picked?.code ?? chosen ?? "";
  const saving = useAction<[string], string>({
    run: async (code) => {
      await api.setRemedyChoice(caseId, code);
      return code;
    },
    check: async (code) => {
      const now = await api.caseRemedyOptions(caseId);
      // No options means the case moved on; the saved choice is no longer shown, so nobody can tell.
      if (!now.choice_required) return { outcome: "refused", error: new ApiError(409, MOVED_ON) };
      return now.chosen === code ? { outcome: "done", result: code } : { outcome: "not_done" };
    },
    guarded: true, // it sets one value, so sending it twice changes nothing
  });
  const { status } = saving;
  useEffect(() => {
    if (status === "succeeded" || status === "refused") void reload();
  }, [status, reload]);

  // Asking again cannot help someone who has no access (a case that is not theirs).
  if (choices.error != null && !(choices.error instanceof ApiError && choices.error.status === 404)) {
    return <ErrorState error={choices.error} title="We couldn't load your choices for this case." onRetry={reload} />;
  }
  const options = choices.data?.choice_required ? choices.data.options : [];
  const saved = options.find((o) => o.code === (status === "succeeded" ? saving.result : chosen));
  const note = status === "sending" ? null : saving.message;
  const unknown = status === "unknown";
  if (options.length < 2 || !open) {
    if (saving.busy || unknown) {
      return (
        <Card className="space-y-3 p-4">
          {note && <Alert tone="warning">{note}</Alert>}
          <Button type="button" variant="soft" loading={saving.busy} busyLabel={busyWords(status)} onClick={() => void saving.recheck()}>
            Check again
          </Button>
        </Card>
      );
    }
    if (status === "succeeded") return <Alert tone="success">Your choice was saved: {picked?.title}. The status on this page is current.</Alert>;
    if (!note) return null;
    return <Alert tone={status === "refused" ? "danger" : "warning"}>{status === "idle" ? NOT_SAVED : note}</Alert>;
  }

  return (
    <Card className="space-y-3 p-4">
      <RemedyChoice
        options={options}
        value={value}
        disabled={saving.busy || unknown}
        onChange={(code) => {
          setPicked(options.find((o) => o.code === code) ?? null);
          saving.reset();
        }}
      />
      <p role="status" className="text-sm text-muted-foreground">
        {saved ? `Your saved choice: ${saved.title}.` : "You haven't saved a choice yet."}
      </p>
      {note && <Alert tone={status === "refused" ? "danger" : "warning"}>{note}</Alert>}
      <Button type="button" variant="soft" loading={saving.busy} busyLabel={busyWords(status)} disabled={!value}
        onClick={() => {
          if (unknown) return void saving.recheck();
          saving.reset();
          onHold?.(true);
          void saving.start(value);
        }}>
        {unknown ? "Check again" : "Save my choice"}
      </Button>
    </Card>
  );
}
