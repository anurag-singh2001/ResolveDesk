import { useState } from "react";
import type { FormEvent } from "react";
import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Channel, ChannelStatus } from "../api/types";
import { useAuth } from "../auth/session";
import { Alert, Badge, Button, Card, EmptyState, ErrorState, Field, Loading, PageHeader, inputClass } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { Updating } from "../components/states";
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

function RequestForm({ channel, onSent }: { channel: Channel; onSent: () => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = (f: string) => `req-${channel.key}-${f}`;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim() && !phone.trim()) {
      setError("Give an email or a phone number so we can reach you.");
      return;
    }
    setBusy(true);
    try {
      await api.requestChannel(channel.key, {
        contact_name: name.trim(),
        ...(email.trim() ? { contact_email: email.trim() } : {}),
        ...(phone.trim() ? { contact_phone: phone.trim() } : {}),
        note: note.trim(),
      });
      onSent();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-3 space-y-3 border-t border-border pt-3" aria-label={`We use ${channel.name}`}>
      <p className="text-xs text-muted-foreground">
        This saves your request for the ResolveDesk team. Nothing is sent to {channel.name}, and we never ask for a password.
      </p>
      {error && <Alert>{error}</Alert>}
      <Field label="Contact name" htmlFor={id("name")}>
        <input id={id("name")} type="text" required maxLength={120} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Email" htmlFor={id("email")}>
        <input id={id("email")} type="email" maxLength={254} autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Phone" htmlFor={id("phone")} hint="An email or a phone number is enough.">
        <input id={id("phone")} type="tel" maxLength={20} autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} className={inputClass} />
      </Field>
      <Field label="Note (optional)" htmlFor={id("note")}>
        <textarea id={id("note")} rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} className={inputClass} />
      </Field>
      <Button type="submit" loading={busy}>Send request</Button>
    </form>
  );
}

function ChannelCard({ c, demo, canRequest, onSent }: { c: Channel; demo: boolean; canRequest: boolean; onSent: () => void }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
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
          {sent || c.requested_at ? (
            <p className="text-sm text-muted-foreground" data-testid="requested">
              {sent ? "Request saved." : `Requested on ${formatDateTime(c.requested_at)}`}
            </p>
          ) : open ? (
            <RequestForm channel={c} onSent={() => { setSent(true); setOpen(false); onSent(); }} />
          ) : (
            <Button variant="outline" onClick={() => setOpen(true)}>We use this</Button>
          )}
        </div>
      )}
    </Card>
  );
}

export function ChannelsPage() {
  const { me } = useAuth();
  const { data, error, loading, refreshing, refreshError, reload } = useApi(() => api.channels(), []);
  const canRequest = me?.role === "hq_owner";
  return (
    <div>
      <PageHeader
        title="Channels"
        subtitle="Will ResolveDesk work with the systems you already use? Each card says what it would read, what it could do, and its honest status."
      />
      {loading && <Loading />}
      {error != null && <ErrorState error={error} onRetry={reload} />}
      {data && (
        <div className="space-y-4">
          <Updating active={refreshing} error={refreshError} onRetry={reload} />
          {data.demo && (
            <Alert tone="info">Demo data: no system is connected. Orders and messages here come from sample data.</Alert>
          )}
          {data.channels.length === 0 ? (
            <EmptyState title="No channels to show" />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {data.channels.map((c) => (
                <ChannelCard key={c.key} c={c} demo={data.demo} canRequest={canRequest} onSent={() => void reload()} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
