import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { ActionNote, busyWords } from "../components/ActionNote";
import { Alert, Button, Field, inputClass, useInvalidFocus, useRetry } from "../components/ui";
import { useAction } from "../lib/useAction";
import { problemsOf } from "./labState";
import type { Draft } from "./labState";
import { Section } from "./parts";
import { usePlatform } from "./session";

export const NOT_SAVED = "This has not been saved so far. Your text is still here, and you can save it again.";
export const CHECK_FAILED = "We couldn't check this. Nothing was saved. Try again.";

const PROBLEMS_ID = "lab-problems";

/** The server ends every file with a line break. */
const asStored = (text: string) => (text.endsWith("\n") ? text : `${text}\n`);

/** One open scenario. Give it a `key` per opening, so nothing of one scenario shows on another. */
export function LabEditor({ open, readOnly, restored, taken, onDraft, onSaved, onClose }: {
  open: Draft;
  /** A held-out scenario is shown but never saved. */
  readOnly: boolean;
  /** Brought back after leaving the page. */
  restored: boolean;
  /** The names already in use. */
  /** Names in use; null while the list can't be read. Saving under a used name would overwrite that file. */
  taken: string[] | null;
  /** The unsaved work after every change; null when there is none. */
  onDraft: (draft: Draft | null) => void;
  onSaved: () => void;
  onClose: () => void;
}) {
  const { get, send } = usePlatform();
  const [id, setId] = useState(open.id);
  const [name, setName] = useState(open.name);
  const [text, setText] = useState(open.text);
  const [saved, setSaved] = useState(open.saved);
  const [nameError, setNameError] = useState<string | null>(null);
  const [checked, setChecked] = useState<{ problems: string[]; failed?: boolean } | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const { formRef, focusInvalid } = useInvalidFocus<HTMLDivElement>();
  const path = (n: string) => `/lab/scenarios/${encodeURIComponent(open.tenant)}/${encodeURIComponent(n)}`;

  const saving = useAction<[string, string], { name: string; text: string }>({
    run: async (n, body) => {
      await send("PUT", path(n), { yaml: body });
      return { name: n, text: body };
    },
    // The file holds this text or it does not.
    check: async (n, body) => {
      try {
        const now = await get<{ yaml: string }>(path(n));
        return asStored(now.yaml) === asStored(body) ? { outcome: "done", result: { name: n, text: body } } : { outcome: "not_done" };
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return { outcome: "not_done" };
        throw err;
      }
    },
  });
  const { status, result } = saving;
  const unknown = status === "unknown";

  // Read only: the server stores nothing, so a lost answer is just a failed check.
  const [checking, check] = useRetry(async () => {
    setChecked(null);
    try {
      const out = await send<{ ok: boolean; problems: string[] }>("POST", `/lab/validate/${encodeURIComponent(open.tenant)}`, { yaml: text });
      setChecked({ problems: out.ok ? [] : out.problems });
      if (!out.ok) focusInvalid();
    } catch (err) {
      const refused = err instanceof ApiError && err.status >= 400 && err.status < 500;
      setChecked({ problems: refused ? problemsOf(err) : [CHECK_FAILED], failed: true });
    }
  });
  const locked = checking || saving.busy || unknown;

  useEffect(() => {
    if (!restored) heading.current?.focus();
  }, [restored]);

  const dirty = !readOnly && (text !== saved || (id === "" && name !== ""));
  const tell = useRef(onDraft);
  tell.current = onDraft;
  useEffect(() => {
    tell.current(dirty ? { tenant: open.tenant, id, name, text, saved } : null);
  }, [dirty, open.tenant, id, name, text, saved]);

  useEffect(() => {
    if (status === "refused") focusInvalid();
    if (status !== "succeeded" || !result) return;
    setId(result.name);
    setSaved(result.text);
    onSaved();
    // Once per answer; `onSaved` is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, result]);

  /** What was said about the text before this change no longer holds. */
  function edit(change: () => void) {
    setChecked(null);
    saving.reset();
    change();
  }

  function save() {
    if (unknown) return void saving.recheck();
    const wrong =
      name.trim() === "" ? "Enter a name."
      : id === "" && taken === null ? "We can't check whether this name is free until the list of scenarios has loaded. Load it again, then save."
      : id === "" && taken?.includes(name.trim()) ? "A scenario with this name already exists. Open it from the list to change it, or choose another name."
      : null;
    setNameError(wrong);
    if (wrong) return focusInvalid();
    setChecked(null);
    saving.reset();
    void saving.start(name.trim(), text);
  }

  const problems = status === "refused" ? problemsOf(saving.error) : (checked?.problems ?? []);
  const invalid = problems.length > 0 && !checked?.failed;

  return (
    <Section
      headingRef={heading}
      title={id === "" ? "New scenario" : `Edit ${id}`}
      note="The file is checked against the same rules the evals use. The id must match the name."
    >
      <div ref={formRef}>
        {restored && dirty && <div className="mb-3"><Alert tone="info">Your changes were kept. They may not be saved yet.</Alert></div>}
        <div className="mb-3 max-w-xs">
          <Field label="Name (id)" htmlFor="lab-name" hint="Lowercase letters, digits and dashes." error={nameError}>
            <input
              id="lab-name"
              className={inputClass}
              value={name}
              readOnly={locked}
              disabled={id !== ""}
              onChange={(e) => {
                setNameError(null);
                edit(() => setName(e.target.value));
              }}
            />
          </Field>
        </div>
        <Field label="Scenario YAML" htmlFor="lab-yaml">
          <textarea
            id="lab-yaml"
            className={`${inputClass} h-72 font-mono`}
            readOnly={readOnly || locked}
            value={text}
            onChange={(e) => edit(() => setText(e.target.value))}
            spellCheck={false}
            aria-invalid={invalid || undefined}
            aria-describedby={problems.length > 0 ? PROBLEMS_ID : undefined}
          />
        </Field>
        <div className="mt-3 space-y-3">
          {problems.length > 0 && (
            <div id={PROBLEMS_ID}>
              <Alert>
                <ul className="list-disc pl-5">{problems.map((p) => (<li key={p}>{p}</li>))}</ul>
              </Alert>
            </div>
          )}
          {status !== "refused" && <ActionNote action={saving} text={status === "idle" && saving.message ? NOT_SAVED : null} />}
          {readOnly && <Alert tone="info">This scenario is held out, so it is read-only here. You can read it and check it, but not save it.</Alert>}
          {checked && checked.problems.length === 0 && <Alert tone="success">This scenario is valid.</Alert>}
          {status === "succeeded" && result && <Alert tone="success">Saved {result.name}.</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" loading={checking} busyLabel="Checking…" disabled={saving.busy || unknown} onClick={check}>Check</Button>
            {!readOnly && (
              <Button loading={saving.busy} busyLabel={status === "checking" ? busyWords(status) : "Saving…"} disabled={checking} onClick={save}>
                {unknown ? "Check again" : "Save"}
              </Button>
            )}
            <Button variant="quiet" className="h-9" onClick={onClose}>Close</Button>
          </div>
        </div>
      </div>
    </Section>
  );
}
