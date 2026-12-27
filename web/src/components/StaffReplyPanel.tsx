import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { Case, ReplyTemplates, StaffMessage } from "../api/types";
import { useAuth } from "../auth/session";
import { formatDateTime, humanize } from "../lib/format";
import { useFocusWhenLost } from "../lib/useFocusWhenLost";
import { newKey } from "../lib/newKey";
import { useAction } from "../lib/useAction";
import type { CheckResult } from "../lib/useAction";
import { useApi, useReloadWhen } from "../lib/useApi";
import { ActionNote, busyWords } from "./ActionNote";
import { ConfirmPanel } from "./ConfirmPanel";
import { CheckingNote } from "./ProposalOutcome";
import { Section, Skeleton, SkeletonGroup } from "./states";
import { Alert, Button, Card, Field, inputClass, useInvalidFocus } from "./ui";

export const OTHER_VERSION =
  "An earlier version of this message was already sent. Check the messages listed below. Send this one only if the customer should get it as well.";
export const CLOSED_FIRST = "This case was closed before your message was sent. The customer did not get it.";
export const CLOSED_OTHERWISE = "This case is already closed, with another reason.";

type Reply = Parameters<typeof api.staffReply>[1];

/** The note as the server stores it, so a hidden character does not make our own note look different. */
const asStored = (note: string | undefined) => (note ?? "").normalize("NFKC").replace(/\p{Cf}/gu, "").trim();

/** Looks for this message among those added since its form was first sent. Read only. The case does
 * not show the key, so it goes by sender, message and note. */
async function findSent(caseId: string, reply: Reply, before: StaffMessage[], me: string | undefined): Promise<CheckResult<{ sent: boolean }>> {
  const c = await api.caseStatus(caseId);
  const now = c.staff_messages;
  if (!now || !me) throw new Error("no messages to compare with");
  const found = now.some((m, i) => {
    if (m.kind !== "template" || m.template_id !== reply.template_id || m.sender_user_id !== me) return false;
    if (before.some((b) => b.kind === "template" && b.at === m.at && b.sender_user_id === me)) return false;
    const next = now[i + 1]; // a note is stored right after its message
    const note = next?.kind === "note" && next.sender_user_id === me ? next.text : "";
    return asStored(note) === asStored(reply.note);
  });
  if (found) return { outcome: "done", result: { sent: true } };
  return c.closed ? { outcome: "refused", error: new ApiError(409, CLOSED_FIRST) } : { outcome: "not_done" };
}

async function findClosed(caseId: string, reason: string): Promise<CheckResult<unknown>> {
  const c = await api.caseStatus(caseId);
  if (!c.closed) return { outcome: "not_done" };
  return c.close_reason === reason ? { outcome: "done", result: c } : { outcome: "refused", error: new ApiError(409, CLOSED_OTHERWISE) };
}

const isConflict = (err: unknown) => err instanceof ApiError && err.status === 409;

/** Staff: reply to the customer from a template (+ optional note) and close the case. */
export function StaffReplyPanel({ kase, onChanged }: { kase: Case; onChanged: () => void }) {
  const { me } = useAuth();
  const opts = useApi(() => api.replyTemplates(kase.id), [kase.id]);
  useReloadWhen(JSON.stringify([kase.closed, kase.stage, kase.staff_messages?.length]), opts.reload);
  const [templateId, setTemplateId] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  // One key until the server has answered for this form, even if it is edited after a lost answer:
  // the first send may still land, and the server then refuses the edited one (409). `before` is
  // what the case already held when the key was first used.
  const form = useRef<{ key: string; before: StaffMessage[] | null }>({ key: newKey(), before: null });
  const closeButton = useRef<HTMLButtonElement>(null);
  const closedCard = useRef<HTMLDivElement>(null);
  const sentNote = useRef<HTMLDivElement>(null);
  const { formRef, focusInvalid } = useInvalidFocus();

  const reply = useAction<[Reply], { sent: boolean }>({
    run: (body) => api.staffReply(kase.id, body),
    check: (body) => findSent(kase.id, body, form.current.before ?? [], me?.user_id),
    guarded: true,
  });
  const close = useAction<[string], unknown>({
    run: (why) => api.closeCase(kase.id, why),
    check: (why) => findClosed(kase.id, why),
    guarded: true, // a case closes once
  });

  const { status: replyStatus, error: replyError } = reply;
  useFocusWhenLost(sentNote, replyStatus === "succeeded"); // the button is off until a new message is chosen
  useEffect(() => {
    const conflict = replyStatus === "refused" && isConflict(replyError);
    if (replyStatus === "refused" && !conflict) focusInvalid();
    if (replyStatus !== "succeeded" && !conflict) return;
    form.current = { key: newKey(), before: null };
    if (replyStatus === "succeeded") {
      setTemplateId("");
      setNote("");
    }
    onChanged();
    // Once per answer; `onChanged` is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replyStatus, replyError]);

  const { status: closeStatus, error: closeError } = close;
  useEffect(() => {
    if (closeStatus === "succeeded" || (closeStatus === "refused" && isConflict(closeError))) onChanged();
    if (closeStatus === "succeeded") closedCard.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [closeStatus, closeError]);

  const replyUnknown = replyStatus === "unknown";
  const closeUnknown = closeStatus === "unknown";
  const locked = reply.busy || replyUnknown;
  const refusal = replyStatus === "refused" && replyError instanceof ApiError ? replyError : null;
  const otherVersion = refusal?.status === 409 && String(refusal.detail).includes("different message");
  const noteError = refusal?.status === 422 && /^(a|the) note /.test(String(refusal.detail)) ? reply.message : null;
  const replyNote = noteError ? null : <ActionNote action={reply} text={otherVersion ? OTHER_VERSION : null} />;
  const checkAgain = (
    <Button variant="outline" loading={reply.busy} busyLabel={busyWords(replyStatus)} onClick={() => void reply.recheck()}>
      Check again
    </Button>
  );

  if (kase.closed || closeStatus === "succeeded") {
    const why = kase.close_reason ?? reason;
    return (
      <div ref={closedCard} tabIndex={-1}>
        <Card className="p-4">
          <h2 className="font-montserrat text-sm font-semibold text-foreground">Closed</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {opts.data?.close_reasons.find((r) => r.id === why)?.label ?? humanize(why || "closed")}. No further replies can be sent.
          </p>
          {(locked || refusal) && (
            <div className="mt-3 space-y-3">
              {replyNote}
              {locked && checkAgain}
            </div>
          )}
          <Sent kase={kase} />
        </Card>
      </div>
    );
  }

  function edit(change: () => void) {
    if (replyStatus === "succeeded") reply.reset(); // "Sent" was about the message before this one
    change();
  }

  function send(e: FormEvent, chosen: boolean) {
    e.preventDefault();
    if (reply.busy) return;
    if (replyUnknown) {
      void reply.recheck();
      return;
    }
    if (!chosen) return;
    reply.reset();
    form.current.before ??= kase.staff_messages ?? [];
    void reply.start({ template_id: templateId, note: note.trim() || undefined, idempotency_key: form.current.key });
  }

  const fields = (data: ReplyTemplates) => {
    const chosen = data.templates.find((x) => x.id === templateId);
    const reasonLabel = data.close_reasons.find((r) => r.id === reason)?.label;
    return (
      <>
        <form ref={formRef} onSubmit={(e) => send(e, Boolean(chosen))} className="space-y-3">
          <Field label="Message" htmlFor="staff-template" hint={`Sent in the customer's language (${data.language}). Figures are filled in by the system.`}>
            <select id="staff-template" className={inputClass} value={chosen ? templateId : ""} disabled={locked} onChange={(e) => edit(() => setTemplateId(e.target.value))}>
              <option value="">{data.templates.length ? "Choose a message…" : "No messages fit this case right now"}</option>
              {data.templates.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.label}
                </option>
              ))}
            </select>
          </Field>
          {templateId && !chosen && !locked && <Alert tone="warning">The message you chose no longer fits this case. Choose another.</Alert>}
          {chosen && (
            <p className="rounded-lg border border-border px-3 py-2 text-sm text-foreground" role="group" aria-label="Preview">
              {chosen.preview}
            </p>
          )}
          <Field
            label="Note from our team (optional)"
            htmlFor="staff-note"
            hint="Shown to the customer as “From our team”. Do not mention refunds, payments or amounts, and do not add links."
            error={noteError}
          >
            <textarea id="staff-note" rows={2} maxLength={data.note_max_length} className={inputClass} value={note} readOnly={locked} onChange={(e) => edit(() => setNote(e.target.value))} />
          </Field>
          <p className="text-xs text-muted-foreground">
            {note.length}/{data.note_max_length}
          </p>
          {replyNote}
          {replyStatus === "succeeded" && (
            <div ref={sentNote} tabIndex={-1}>
              <Alert tone="success">Sent to the customer.</Alert>
            </div>
          )}
          <Button type="submit" loading={reply.busy} busyLabel={busyWords(replyStatus)} disabled={(!chosen && !replyUnknown) || close.busy}>
            {replyUnknown ? "Check again" : "Send to customer"}
          </Button>
        </form>

        <div className="mt-6 space-y-3 border-t border-border pt-4">
          <h3 className="text-sm font-semibold text-foreground">Close this case</h3>
          <Field label="Reason" htmlFor="close-reason">
            <select id="close-reason" className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} disabled={confirming || close.busy || closeUnknown}>
              <option value="">Choose a reason…</option>
              {data.close_reasons.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </select>
          </Field>
          {confirming ? (
            <ConfirmPanel
              title={`Close this case as “${reasonLabel ?? humanize(reason)}”?`}
              confirmLabel="Yes, close the case"
              confirmVariant="danger"
              busy={close.busy}
              busyLabel={busyWords(closeStatus)}
              confirmDisabled={reply.busy}
              onConfirm={() => {
                close.reset();
                void close.start(reason).then(() => setConfirming(false));
              }}
              onCancel={() => setConfirming(false)}
              returnFocusRef={closeButton}
            >
              The customer is told, and it cannot be reopened.
              <CheckingNote status={closeStatus} />
            </ConfirmPanel>
          ) : (
            <>
              <ActionNote action={close} />
              <Button
                ref={closeButton}
                variant="outline"
                disabled={!reason || reply.busy}
                loading={close.busy}
                busyLabel={busyWords(closeStatus)}
                onClick={() => (closeUnknown ? void close.recheck() : setConfirming(true))}
              >
                {closeUnknown ? "Check again" : "Close case…"}
              </Button>
            </>
          )}
        </div>
      </>
    );
  };

  return (
    <Card className="p-4 sm:p-6">
      <h2 className="mb-3 font-montserrat text-sm font-semibold text-foreground">Reply to the customer</h2>
      <Section state={opts} sign={false} what="the replies" skeleton={<FormSkeleton />}>
        {fields}
      </Section>
      <Sent kase={kase} />
    </Card>
  );
}

function FormSkeleton() {
  return (
    <SkeletonGroup label="Loading replies…" className="h-96">
      <div className="space-y-4">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-10" />
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-16" />
        <Skeleton className="h-9 w-40" />
        <Skeleton className="mt-6 h-4 w-32" />
        <Skeleton className="h-10" />
        <Skeleton className="h-9 w-32" />
      </div>
    </SkeletonGroup>
  );
}

function Sent({ kase }: { kase: Case }) {
  const msgs = kase.staff_messages ?? [];
  if (msgs.length === 0) return null;
  return (
    <div className="mt-6 border-t border-border pt-4">
      <h3 className="text-sm font-semibold text-foreground">Sent to the customer</h3>
      <ul className="mt-2 space-y-2">
        {msgs.map((m, i) => (
          <li key={`${m.at}-${i}`} className="text-sm text-foreground">
            <span className="text-xs text-muted-foreground">
              {formatDateTime(m.at)} · {m.kind === "note" ? "Note from our team" : "Message"}
            </span>
            <p className="[overflow-wrap:anywhere]">{m.text}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
