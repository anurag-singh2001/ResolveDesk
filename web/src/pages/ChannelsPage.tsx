import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/endpoints";
import type { Channel, ChannelRequestBody, ChannelStatus } from "../api/types";
import { useAuth } from "../auth/session";
import { ActionNote, busyWords } from "../components/ActionNote";
import { Section, SkeletonCard, SkeletonGroup } from "../components/states";
import { Alert, Badge, Button, Card, EmptyState, Field, PageHeader, inputClass, useInvalidFocus } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { useAction } from "../lib/useAction";
import type { ActionState } from "../lib/useAction";
import { useApi } from "../lib/useApi";

// Plain words for each status. The server decides the status; this page only names it.
export const STATUS_TEXT: Record<ChannelStatus, string> = {
  demo_data: "Demo data",
  needs_approval: "Needs approval",
  available_on_request: "Available on request",
  ready_to_set_up: "Ready to set up",
  connected: "Connected",
  simulated: "Simulated",
};

/** Shown on a card whose events come from the simulated partner endpoint (S24). */
export const SIMULATED_TEXT = "Receiving simulated events from a test endpoint. Not a live connection.";

const STATUS_TONE: Record<ChannelStatus, "neutral" | "warning" | "success" | "muted"> = {
  demo_data: "neutral",
  needs_approval: "warning",
  available_on_request: "muted",
  ready_to_set_up: "neutral",
  connected: "success",
  simulated: "warning",
};

/** The badge text, never "Connected" while the server says this is demo data. */
export function statusText(status: ChannelStatus, demo: boolean): string {
  return demo && status === "connected" ? STATUS_TEXT.demo_data : STATUS_TEXT[status];
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{title}</h3>
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-foreground">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}

type Saved = { requested_at: string };
type RequestErrors = { name?: string; email?: string; phone?: string };

// The same shapes the server accepts, so a slip shows next to its field.
const EMAIL = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$/;
const PHONE = /^\+?[0-9][0-9 ()-]{6,18}$/;

function RequestForm({ channel, action }: { channel: Channel; action: ActionState<[ChannelRequestBody], Saved> }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<RequestErrors>({});
  const { formRef, focusInvalid } = useInvalidFocus();
  const first = useRef<HTMLInputElement>(null);
  const id = (f: string) => `req-${channel.key}-${f}`;
  const unknown = action.status === "unknown";
  const locked = action.busy || unknown;

  // "We use this" went away when it opened this form.
  useEffect(() => first.current?.focus(), []);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (action.busy) return;
    if (unknown) {
      void action.recheck();
      return;
    }
    const to = { name: name.trim(), email: email.trim(), phone: phone.trim() };
    const found: RequestErrors = {};
    if (!to.name) found.name = "Enter a contact name.";
    if (!to.email && !to.phone) found.email = "Give an email or a phone number so we can reach you.";
    if (to.email && !EMAIL.test(to.email)) found.email = "Enter an email address, like name@example.com.";
    if (to.phone && !PHONE.test(to.phone)) found.phone = "Enter a phone number, like +91 98765 43210.";
    setErrors(found);
    if (Object.keys(found).length > 0) {
      focusInvalid();
      return;
    }
    action.reset();
    void action.start({
      contact_name: to.name,
      ...(to.email ? { contact_email: to.email } : {}),
      ...(to.phone ? { contact_phone: to.phone } : {}),
      note: note.trim(),
    });
  }

  return (
    <form ref={formRef} onSubmit={onSubmit} noValidate className="mt-3 space-y-3 border-t border-border pt-3" aria-label={`We use ${channel.name}`}>
      <p className="text-xs text-muted-foreground">
        This saves your request for the ResolveDesk team. Nothing is sent to {channel.name}, and we never ask for a password.
      </p>
      <Field label="Contact name" htmlFor={id("name")} error={errors.name}>
        <input ref={first} id={id("name")} type="text" required maxLength={120} autoComplete="name" readOnly={locked} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Email" htmlFor={id("email")} error={errors.email}>
        <input id={id("email")} type="email" maxLength={254} autoComplete="email" readOnly={locked} value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Phone" htmlFor={id("phone")} hint="An email or a phone number is enough." error={errors.phone}>
        <input id={id("phone")} type="tel" maxLength={20} autoComplete="tel" readOnly={locked} value={phone} onChange={(e) => setPhone(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Note (optional)" htmlFor={id("note")}>
        <textarea id={id("note")} rows={2} maxLength={500} readOnly={locked} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />
      </Field>
      <ActionNote action={action} />
      <Button type="submit" loading={action.busy} busyLabel={busyWords(action.status)}>
        {unknown ? "Check again" : "Send request"}
      </Button>
    </form>
  );
}

function ChannelCard({ c, demo, canRequest, onSent }: { c: Channel; demo: boolean; canRequest: boolean; onSent: () => void }) {
  const [open, setOpen] = useState(false);
  const result = useRef<HTMLParagraphElement>(null);
  const request = useAction<[ChannelRequestBody], Saved>({
    run: async (body) => ({ requested_at: (await api.requestChannel(c.key, body)).requested_at }),
    // Read only. The form is offered only where nothing was requested yet, so a date means one is saved.
    check: async () => {
      const now = (await api.channels()).channels.find((x) => x.key === c.key);
      if (!now) throw new Error("the channel is not listed, so nobody can tell");
      return now.requested_at ? { outcome: "done", result: { requested_at: now.requested_at } } : { outcome: "not_done" };
    },
    guarded: true, // the server keeps one request per channel and business day
  });
  const { status } = request;
  const saved = status === "succeeded" ? request.result : undefined;
  useEffect(() => {
    if (status !== "succeeded") return;
    result.current?.focus();
    onSent();
    // Once per answer; `onSent` is a new function on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);
  return (
    <Card className="min-w-0 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-foreground">{c.name}</h2>
        <Badge tone={STATUS_TONE[demo && c.status === "connected" ? "demo_data" : c.status]}>{statusText(c.status, demo)}</Badge>
      </div>
      {c.status === "connected" && !demo && c.last_received_at && (
        <p className="mt-1 text-xs text-muted-foreground">Last update {formatDateTime(c.last_received_at)}</p>
      )}
      {c.status === "simulated" && (
        <p className="mt-2 text-sm text-foreground" data-testid="simulated-note">
          {SIMULATED_TEXT}
        </p>
      )}
      {c.partner_app_note && (
        <p className="mt-2 text-sm text-foreground" data-testid="partner-app-note">
          {c.partner_app_note}
        </p>
      )}
      {c.platform_approval && <p className="mt-2 text-sm text-muted-foreground">The app's owner must also agree before live orders can be read.</p>}
      <div className="mt-3 space-y-3">
        <List title="What ResolveDesk would read" items={c.reads} />
        <List title="What it could do" items={c.can_do} />
        <List title="What it cannot do" items={c.cannot_do} />
        <List title="What you would provide" items={c.business_provides} />
      </div>
      {canRequest && (
        <div className="mt-3">
          {saved || c.requested_at ? (
            <p ref={result} tabIndex={-1} className="text-sm text-muted-foreground" data-testid="requested">
              {`Requested on ${formatDateTime(saved?.requested_at ?? c.requested_at)}.`}
              {/* A repeat gets the earlier request back, so never say that these details were stored. */}
              {saved && " Only the first request of the day is kept."}
            </p>
          ) : open ? (
            <RequestForm channel={c} action={request} />
          ) : (
            <Button variant="outline" onClick={() => setOpen(true)}>We use this</Button>
          )}
        </div>
      )}
    </Card>
  );
}

function ChannelsSkeleton() {
  return (
    <SkeletonGroup label="Loading channels…" className="pt-6">
      <div className="grid gap-4 md:grid-cols-2">
        {[0, 1, 2, 3].map((i) => (
          <SkeletonCard key={i} lines={9} className="min-h-96" />
        ))}
      </div>
    </SkeletonGroup>
  );
}

export function ChannelsPage() {
  const { me } = useAuth();
  const channels = useApi(() => api.channels(), []);
  const canRequest = me?.role === "hq_owner";
  return (
    <div>
      <PageHeader
        title="Channels"
        subtitle="Will ResolveDesk work with the systems you already use? Each card says what it would read, what it could do, and its honest status."
      />
      <Section state={channels} what="the channels" skeleton={<ChannelsSkeleton />}>
        {(data) => (
        <div className="space-y-4">
          {data.demo && (
            <Alert tone="info">Demo data: no system is connected. Orders and messages here come from sample data.</Alert>
          )}
          {data.channels.length === 0 ? (
            <EmptyState level={2} title="No channels to show">The systems your kind of business can ask for appear here.</EmptyState>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {data.channels.map((c) => (
                <ChannelCard key={c.key} c={c} demo={data.demo} canRequest={canRequest} onSent={() => void channels.reload()} />
              ))}
            </div>
          )}
        </div>
        )}
      </Section>
    </div>
  );
}
