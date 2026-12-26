import { useEffect, useState } from "react";
import { ApiError, errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { OrderDetail, PartnerEndpoint, PartnerEvent, PartnerEventStatus, PartnerScenario, PartnerSendResult } from "../api/types";
import { Alert, Badge, Button, Card, Field, inputClass } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { formatPaise } from "../lib/money";
import { Updating } from "../components/states";
import { useApi } from "../lib/useApi";

// Simulated delivery-partner webhooks (S24). The server builds and signs each event and passes it
// through the real receiver; this card only picks the source and the scenario and shows the answer.

export const SCENARIOS: Array<{ key: PartnerScenario; label: string }> = [
  { key: "new_order", label: "New order" },
  { key: "late_delivery", label: "Late delivery" },
  { key: "on_time_delivery", label: "On-time delivery" },
  { key: "cancel", label: "Cancel order" },
  { key: "complaint", label: "Complaint" },
  { key: "replay_last", label: "Send the last event again" },
  { key: "bad_signature", label: "Bad signature" },
];

const TYPE_TEXT: Record<string, string> = {
  "order.placed": "New order",
  "order.delivered": "Delivered",
  "order.cancelled": "Cancelled",
  "complaint.raised": "Complaint",
};

const STATUS_TEXT: Record<PartnerEventStatus, string> = {
  applied: "Applied",
  duplicate: "Duplicate",
  ignored: "Ignored",
  rejected: "Rejected",
  invalid: "Invalid",
};

const STATUS_TONE: Record<PartnerEventStatus, "success" | "neutral" | "warning" | "danger"> = {
  applied: "success",
  duplicate: "neutral",
  ignored: "warning",
  rejected: "danger",
  invalid: "danger",
};

const REASON_TEXT: Record<string, string> = {
  bad_signature: "the signature did not match",
  stale_timestamp: "the timestamp was too old",
  source_mismatch: "it was sent to the wrong source",
};

/** Reason codes in plain words; unknown codes lose their underscores. */
export function reasonText(reason: string | null | undefined): string {
  if (!reason) return "";
  return REASON_TEXT[reason] ?? reason.replace(/_/g, " ");
}

/** One line for a send: what the receiver did, in words a client can follow. */
export function resultLine(r: PartnerSendResult): string {
  const why = reasonText(r.result.reason);
  if (r.http_status === 401 || r.result.status === "rejected") {
    return "Rejected: the signature check failed, so nothing was saved.";
  }
  switch (r.result.status) {
    case "applied":
      return "Signature verified. Event applied.";
    case "duplicate":
      return "Signature verified. Duplicate event: already received, nothing changed.";
    case "ignored":
      // Follow-ups act on this partner's newest open order; say how to get one instead of a bare code.
      if (r.result.reason === "unknown_order") {
        return "Signature verified. Event ignored: no open order from this partner to update. Send a New order first.";
      }
      return `Signature verified. Event ignored${why ? `: ${why}` : ""}.`;
    case "invalid":
      return "Signature verified, but the event did not match the expected format, so nothing was saved.";
  }
}

function sourceLabel(e: PartnerEndpoint): string {
  return `${e.label} (${e.location_name})`;
}

function OrderPanel({ orderRef, orderId }: { orderRef: string; orderId?: string | null }) {
  // HQ may read any order of its business (GET /orders/{id}). Without an id from the log, look the
  // ref up among the newest orders, where a fresh webhook order sits.
  const { data, error, loading } = useApi(async (): Promise<OrderDetail | null> => {
    if (orderId) return api.order(orderId);
    const recent = await api.orders(200);
    const hit = recent.find((o) => o.external_ref === orderRef);
    return hit ? api.order(hit.id) : null;
  }, [orderRef, orderId]);
  if (loading) return <p className="mt-2 text-xs text-muted-foreground">Looking up the order…</p>;
  if (error != null) return <p className="mt-2 text-xs text-red-700 dark:text-red-400">{errorMessage(error)}</p>;
  if (!data) return <p className="mt-2 text-xs text-muted-foreground">Not found in the latest 200 orders.</p>;
  return (
    <div className="mt-2 rounded-md border border-border p-3 text-xs text-foreground" data-testid="partner-order">
      <p className="font-medium">
        Order <span className="font-mono">{data.external_ref}</span> is in ResolveDesk
      </p>
      <p className="mt-1 text-muted-foreground">
        {[data.brand_name, data.location_name].filter(Boolean).join(" · ")}
        {data.brand_name || data.location_name ? " · " : ""}
        <span className="font-mono tabular-nums">{formatPaise(data.total_paise)}</span> · {data.status}
      </p>
      <p className="mt-1 text-muted-foreground">
        Promised {formatDateTime(data.promised_at)} · delivered {data.completed_at ? formatDateTime(data.completed_at) : "not yet"}
      </p>
      {data.via_delivery_app && <p className="mt-1 text-muted-foreground">Refunds for this order stay in the partner app.</p>}
    </div>
  );
}

function EventRow({ e, label }: { e: PartnerEvent; label: string }) {
  const [open, setOpen] = useState(false);
  // Only where the order exists: the server's order id when it sends the field, else an applied event.
  const canOpen = !!e.order_ref && (e.order_id !== undefined ? !!e.order_id : e.status === "applied");
  return (
    <li className="min-w-0 py-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={STATUS_TONE[e.status]}>{STATUS_TEXT[e.status]}</Badge>
        {e.type && <span className="text-sm text-foreground">{TYPE_TEXT[e.type] ?? e.type}</span>}
        <span className="text-xs text-muted-foreground">{label}</span>
      </div>
      <p className="mt-1 break-all text-xs text-muted-foreground">
        <time dateTime={e.received_at}>{formatDateTime(e.received_at)}</time>
        {e.event_id && (
          <>
            {" "}· event <span className="font-mono">{e.event_id}</span>
          </>
        )}
        {e.order_ref && (
          <>
            {" "}· order <span className="font-mono">{e.order_ref}</span>
          </>
        )}
        {e.reason && <> · {reasonText(e.reason)}</>}
      </p>
      {canOpen && (
        <button
          type="button"
          className="mt-1 text-xs underline underline-offset-2 hover:text-brand"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? "Hide order" : `View order ${e.order_ref}`}
        </button>
      )}
      {open && e.order_ref && <OrderPanel orderRef={e.order_ref} orderId={e.order_id} />}
    </li>
  );
}

export function PartnerWebhooksCard() {
  const endpoints = useApi(() => api.partnerEndpoints(), []);
  const events = useApi(() => api.partnerEvents(20), []);
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<Array<{ scenario: string; r: PartnerSendResult }>>([]);
  const [sendError, setSendError] = useState<unknown>(null);
  const list = endpoints.data ?? [];

  useEffect(() => {
    if (!source && list.length > 0) setSource(list[0].source_key);
  }, [list, source]);

  // No simulator on this server (not dev/test, or the backend is older): show nothing.
  if (endpoints.error instanceof ApiError && endpoints.error.status === 404) return null;

  async function send(scenario: PartnerScenario, label: string) {
    setBusy(true);
    setSendError(null);
    try {
      const r = await api.sendPartnerEvent(source, scenario);
      setResults((prev) => [{ scenario: label, r }, ...prev].slice(0, 5));
    } catch (err) {
      setSendError(err);
    } finally {
      setBusy(false);
      await events.reload();
    }
  }

  const labelFor = (key: string) => {
    const ep = list.find((e) => e.source_key === key);
    return ep ? ep.label : key;
  };

  return (
    <Card className="min-w-0 p-4">
      <section aria-label="Partner webhooks (simulated)">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-montserrat text-sm font-semibold text-foreground">Partner webhooks (simulated)</h2>
          <Badge tone="warning">Simulated</Badge>
        </div>
        <p className="mt-1 text-sm text-muted-foreground">
          Simulated, not a live connection. This sends made-up delivery-app events to a test endpoint, the way a partner would. Each event is
          signed, and the receiver checks the signature, the time it was sent and whether it has seen the event before. No real partner is
          called and no money moves.
        </p>

        {endpoints.loading ? (
          <p className="mt-3 text-sm text-muted-foreground" role="status">Loading test endpoints…</p>
        ) : endpoints.error != null ? (
          <div className="mt-3">
            <Alert>{errorMessage(endpoints.error)}</Alert>
            <Button className="mt-2" variant="outline" onClick={() => void endpoints.reload()}>
              Retry
            </Button>
          </div>
        ) : list.length === 0 ? (
          <p className="mt-3 text-sm text-muted-foreground" data-testid="partner-no-endpoints">
            No test endpoints yet. Run <code className="rounded bg-muted px-1 font-mono">uv run python -m scripts.seed_partner_endpoints</code> to add
            one per delivery app.
          </p>
        ) : (
          <>
            <div className="mt-3 max-w-sm">
              <Field label="Source" htmlFor="partner-source" hint="Which delivery app the pretend event comes from.">
                <select id="partner-source" className={inputClass} value={source} onChange={(e) => setSource(e.target.value)}>
                  {list.map((e) => (
                    <option key={e.endpoint_id} value={e.source_key}>
                      {sourceLabel(e)}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Scenarios">
              {SCENARIOS.map((s) => (
                <Button key={s.key} variant="outline" disabled={busy || !source} onClick={() => void send(s.key, s.label)}>
                  {s.label}
                </Button>
              ))}
            </div>
          </>
        )}

        {sendError != null && (
          <div className="mt-3">
            <Alert>{errorMessage(sendError)}</Alert>
          </div>
        )}
        {results.length > 0 && (
          <ul className="mt-3 space-y-1.5" aria-label="Send results">
            {results.map(({ scenario, r }, i) => {
              const rejected = r.http_status === 401 || r.result.status === "rejected";
              return (
                <li
                  key={`${i}-${r.sent.event_id ?? ""}`}
                  data-testid="partner-result"
                  className={
                    "min-w-0 break-words text-sm " +
                    (rejected ? "text-red-700 dark:text-red-400" : r.result.status === "applied" ? "text-green-700 dark:text-green-400" : "text-foreground")
                  }
                >
                  <span className="font-medium">{scenario}:</span> {resultLine(r)}
                  {r.sent.event_id && <span className="ml-1 break-all font-mono text-xs text-muted-foreground">({r.sent.event_id})</span>}
                </li>
              );
            })}
          </ul>
        )}

        <div className="mt-4 border-t border-border pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Last 20 events</h3>
            <Button variant="outline" onClick={() => void events.reload()}>
              Refresh
            </Button>
          </div>
          {events.data && <Updating active={events.refreshing} error={events.refreshError} onRetry={events.reload} />}
          {events.loading ? (
            <p className="mt-2 text-sm text-muted-foreground" role="status">Loading events…</p>
          ) : events.error != null ? (
            <p className="mt-2 text-sm text-red-700 dark:text-red-400">{errorMessage(events.error)}</p>
          ) : (events.data ?? []).length === 0 ? (
            <p className="mt-2 text-sm text-muted-foreground">No events yet. Send one above.</p>
          ) : (
            <ul className="mt-1 divide-y divide-border" aria-label="Partner event log">
              {(events.data ?? []).map((e, i) => (
                <EventRow key={`${e.received_at}-${e.event_id ?? "none"}-${e.status}-${i}`} e={e} label={labelFor(e.source_key)} />
              ))}
            </ul>
          )}
        </div>
      </section>
    </Card>
  );
}
