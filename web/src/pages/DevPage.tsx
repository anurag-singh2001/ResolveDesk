import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { developerMode } from "../lib/developerMode";
import { useClientMode } from "../lib/clientMode";
import { api } from "../api/endpoints";
import { ApiError } from "../api/client";
import type { ChaosSettings, ClockState, SweepReport } from "../api/types";
import { Alert, Button, Card, ErrorState, Field, Loading, PageHeader, inputClass } from "../components/ui";
import { ActionNote } from "../components/ActionNote";
import { SkeletonCard, Updating } from "../components/states";
import { useKeepFocus } from "../lib/useFocusWhenLost";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { PartnerWebhooksCard } from "./PartnerWebhooksCard";

const RATE_FIELDS = [
  ["timeout_rate", "Timeout rate", "Provider never answers; nothing happened."],
  ["accept_then_timeout_rate", "Accept then timeout rate", "Provider acts, but the answer is lost."],
  ["transient_error_rate", "Transient error rate", "Temporary failure; a retry works."],
  ["error_rate", "Error rate", "Provider refuses the request."],
] as const;

type Draft = Record<"timeout_rate" | "accept_then_timeout_rate" | "transient_error_rate" | "error_rate" | "delay_ms", string>;

const toDraft = (c: ChaosSettings): Draft => ({
  timeout_rate: String(c.timeout_rate),
  accept_then_timeout_rate: String(c.accept_then_timeout_rate),
  transient_error_rate: String(c.transient_error_rate),
  error_rate: String(c.error_rate),
  delay_ms: String(c.delay_ms),
});

const PRESETS: Array<{ label: string; service: string; settings: Partial<ChaosSettings> }> = [
  { label: "Payment times out after accepting", service: "payment", settings: { accept_then_timeout_rate: 1 } },
  { label: "Payment is down (timeouts)", service: "payment", settings: { timeout_rate: 1 } },
  { label: "Vouchers time out after accepting", service: "vouchers", settings: { accept_then_timeout_rate: 1 } },
  { label: "Messaging fails", service: "messaging", settings: { error_rate: 1 } },
];

const RATES = ["timeout_rate", "accept_then_timeout_rate", "transient_error_rate", "error_rate", "delay_ms"] as const;

/** Saving a service's settings. They replace the old ones, so sending the same again changes nothing. */
function useChaos(onSaved: () => Promise<void>) {
  const action = useAction<[string, Partial<ChaosSettings>], string>({
    run: async (service, settings) => {
      await api.setChaos(service, settings);
      return service;
    },
    check: async (service, settings) => {
      const now = (await api.chaos())[service];
      return now && RATES.every((k) => now[k] === (settings[k] ?? 0)) ? { outcome: "done", result: service } : { outcome: "not_done" };
    },
    guarded: true,
  });
  // Goes up after each save, also one that changed nothing: the fields then show the saved values.
  const [saves, setSaves] = useState(0);
  const reread = async () => {
    await onSaved();
    setSaves((n) => n + 1);
  };
  const save = async (service: string, settings: Partial<ChaosSettings>) => {
    action.reset();
    await action.start(service, settings);
  };
  // Only once it is saved: until then the fields keep what was typed.
  const { status } = action;
  useEffect(() => {
    if (status === "succeeded") void reread();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);
  return { action, save, saves };
}

function ServiceCard({ service, current, onSaved }: { service: string; current: ChaosSettings; onSaved: () => Promise<void> }) {
  const [draft, setDraft] = useState<Draft>(toDraft(current));
  const { action, save, saves } = useChaos(onSaved);
  const box = useRef<HTMLDivElement>(null);
  useKeepFocus(box, action.busy);
  const { busy, status } = action;
  const [resetting, setResetting] = useState(false);
  // By value: another card's save re-reads every service, and must not undo what is typed here.
  const saved = JSON.stringify(toDraft(current));
  useEffect(() => setDraft(JSON.parse(saved) as Draft), [saved, saves]);

  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement>) => setDraft({ ...draft, [k]: e.target.value });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setResetting(false);
    void save(service, {
      timeout_rate: Number(draft.timeout_rate),
      accept_then_timeout_rate: Number(draft.accept_then_timeout_rate),
      transient_error_rate: Number(draft.transient_error_rate),
      error_rate: Number(draft.error_rate),
      delay_ms: Number(draft.delay_ms),
    });
  };

  return (
    <Card className="p-4">
      <form onSubmit={submit} aria-label={`Chaos settings for ${service}`}>
        <h2 className="font-montserrat text-sm font-semibold capitalize text-foreground">{service}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Sets how often the pretend {service} provider fails. Changes the mock only; no real money or message moves. Reset turns the failures off.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {RATE_FIELDS.map(([key, label, hint]) => (
            <Field key={key} label={label} htmlFor={`${service}-${key}`} hint={hint}>
              <input id={`${service}-${key}`} type="number" min={0} max={1} step={0.1} value={draft[key]} onChange={set(key)} className={inputClass} />
            </Field>
          ))}
          <Field label="Delay (ms)" htmlFor={`${service}-delay_ms`} hint="Added to every call.">
            <input id={`${service}-delay_ms`} type="number" min={0} max={30000} step={100} value={draft.delay_ms} onChange={set("delay_ms")} className={inputClass} />
          </Field>
        </div>
        <div className="mt-3 empty:hidden">
          <ActionNote action={action} />
        </div>
        <div ref={box} tabIndex={-1} className="mt-4 flex flex-wrap items-center gap-2">
          {status === "unknown" ? (
            <Button type="button" variant="outline" aria-label={`Check ${service} again`} onClick={() => void action.recheck()}>
              Check again
            </Button>
          ) : (
            <>
              <Button type="submit" variant="soft" disabled={busy && resetting} loading={busy && !resetting} aria-label={`Apply ${service}`}>
                Apply
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy && !resetting}
                loading={busy && resetting}
                aria-label={`Reset ${service}`}
                onClick={() => {
                  setResetting(true);
                  void save(service, {});
                }}
              >
                Reset
              </Button>
            </>
          )}
          <span role="status" className="text-sm text-muted-foreground">
            {status === "succeeded" ? "Saved." : ""}
          </span>
        </div>
      </form>
    </Card>
  );
}

function SweepResult({ r }: { r: SweepReport }) {
  return (
    <Alert tone="success">
      <p className="font-medium">Sweep finished</p>
      <p data-testid="sweep-result" className="mt-1">
        Executed {r.executed.length}, reconciled {r.reconciled.length}, verified {r.verified.length}, escalated {r.escalated_cases.length} case(s).
      </p>
    </Alert>
  );
}

const CLOCK_STEPS = [
  ["+1h", 3600],
  ["+4h", 4 * 3600],
  ["+1 day", 86400],
  ["+15 days", 15 * 86400],
] as const;

const CLOCK_MAX = 60 * 86400; // the server stops there

type ClockMove = { label: string; seconds: number | null; from: number }; // null: reset

function ClockCard() {
  const { data, error, loading, reload } = useApi(() => api.clock(), []);
  const [state, setState] = useState<ClockState | null>(null);
  const shown = state ?? data;
  const move = useAction<[ClockMove], ClockState>({
    run: (m) => (m.seconds === null ? api.resetClock() : api.advanceClock(m.seconds, m.from)),
    check: async (m) => {
      const now = await api.clock();
      setState(now);
      const want = m.seconds === null ? 0 : Math.min(m.from + m.seconds, CLOCK_MAX);
      if (now.offset_seconds === want) return { outcome: "done", result: now };
      if (now.offset_seconds === m.from) return { outcome: "not_done" };
      return { outcome: "refused", error: new ApiError(409, "The clock has moved since you last looked.") };
    },
    guarded: true, // each step says where the clock was; the server refuses a repeat
  });
  const { status, result } = move;
  const [pressed, setPressed] = useState("");
  const [oldTime, setOldTime] = useState(false);
  useEffect(() => {
    if (status === "succeeded" && result) {
      setState(result);
      setOldTime(false);
    }
    // Someone else moved it: show where it is now.
    if (status === "refused") api.clock().then((now) => (setState(now), setOldTime(false)), () => setOldTime(true));
  }, [status, result]);
  const locked = status === "unknown";
  const box = useRef<HTMLDivElement>(null);
  useKeepFocus(box, move.busy);
  const go = (label: string, seconds: number | null) => {
    if (!shown) return;
    setPressed(label);
    move.reset();
    void move.start({ label, seconds, from: shown.offset_seconds });
  };

  return (
    <Card className="p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">Simulated clock</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Moves the time shown, not when approvals expire. It changes no money and sends no messages. It affects what screens report (up to 60 days ahead, for every business on
        this server); approvals and payments still run on real time. Reset puts it back.
      </p>
      {loading ? (
        <Loading label="Loading clock…" />
      ) : error != null && shown == null ? (
        <div className="mt-3">
          <ErrorState title="We couldn't read the clock." error={error} onRetry={reload} />
        </div>
      ) : (
        <>
          <p className="mt-3 text-sm text-foreground">
            Simulated now: <span data-testid="clock-now">{shown ? new Date(shown.now).toLocaleString() : ""}</span>{" "}
            <span className="font-mono tabular-nums text-muted-foreground" data-testid="clock-offset">
              (offset {shown?.offset_seconds ?? 0}s)
            </span>
          </p>
          <div ref={box} tabIndex={-1}>
          <div className="mt-3 flex flex-wrap gap-2">
            {CLOCK_STEPS.map(([label, secs]) => (
              <Button key={label} variant="outline" disabled={(move.busy && pressed !== label) || locked} loading={move.busy && pressed === label} busyLabel="Moving…" onClick={() => go(label, secs)}>
                {label}
              </Button>
            ))}
            <Button variant="outline" disabled={(move.busy && pressed !== "reset") || locked} loading={move.busy && pressed === "reset"} busyLabel="Resetting…" onClick={() => go("reset", null)}>
              Reset clock
            </Button>
          </div>
      <div className="mt-3 space-y-2 empty:hidden">
        <ActionNote action={move} />
        {status === "unknown" && (
          <Button variant="outline" onClick={() => void move.recheck()}>
            Check the clock again
          </Button>
        )}
        {oldTime && <Alert tone="warning">We couldn't read the clock, so the time above may be old.</Alert>}
      </div>
          </div>
        </>
      )}
    </Card>
  );
}

export function DevPage() {
  const clientMode = useClientMode();
  const { data, error, loading, refreshing, refreshError, reload } = useApi(() => api.chaos(), []);
  const presets = useChaos(reload);
  const presetBox = useRef<HTMLDivElement>(null);
  useKeepFocus(presetBox, presets.action.busy);
  const [pressed, setPressed] = useState("");
  // "lost": no answer came, and nothing here can say what the sweep did.
  const sweep = useAction<[], SweepReport | "lost">({
    run: () => api.sweep(),
    check: async () => ({ outcome: "done", result: "lost" }),
  });
  const report = sweep.result;

  return (
    <>
      <PageHeader title="Demo controls" subtitle="For demos only. Break the pretend providers on purpose and watch the system recover. Each control says what it changes. Affects your business only, except the clock, which every business on this server shares." />
      {developerMode && !clientMode && <Link className="mb-4 inline-block text-sm underline underline-offset-4" to="/docs">Developer docs</Link>}
      {loading ? (
        <div className="space-y-6">
          <SkeletonCard lines={2} className="min-h-36" label="Loading demo controls…" />
          <SkeletonCard lines={5} className="min-h-72" />
          <SkeletonCard lines={5} className="min-h-72" />
        </div>
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <div className="space-y-6">
          <Updating active={refreshing} error={refreshError} onRetry={reload} />
          <Card className="p-4">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Presets</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Makes a pretend provider fail in one chosen way. Changes the mock providers only; no real money or message moves.
            </p>
            <div ref={presetBox} tabIndex={-1}>
            <div className="mt-3 flex flex-wrap gap-2">
              {PRESETS.filter((p) => data && p.service in data).map((p) => (
                <Button
                  key={p.label}
                  variant="outline"
                  loading={presets.action.busy && pressed === p.label}
                  disabled={(presets.action.busy && pressed !== p.label) || presets.action.status === "unknown"}
                  onClick={() => {
                    setPressed(p.label);
                    void presets.save(p.service, p.settings);
                  }}
                >
                  {p.label}
                </Button>
              ))}
            </div>
            <div className="mt-3 space-y-2 empty:hidden">
              <ActionNote action={presets.action} />
              {presets.action.status === "unknown" && (
                <Button variant="outline" onClick={() => void presets.action.recheck()}>
                  Check again
                </Button>
              )}
            </div>
            </div>
            <span role="status" className="text-sm text-muted-foreground">
              {presets.action.status === "succeeded" ? `Saved for ${presets.action.result}.` : ""}
            </span>
          </Card>

          {Object.entries(data ?? {}).map(([service, current]) => (
            <ServiceCard key={service} service={service} current={current} onSaved={reload} />
          ))}

          <Card className="p-4">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Recovery sweep</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Finishes approved work that never ran, checks unfinished payments with the provider, and hands stuck cases to a person.
              It can complete pending refunds and vouchers and send the messages that go with them. Safe to run any time.
            </p>
            <div className="mt-3">
              <Button
                loading={sweep.busy}
                busyLabel="Sweeping…"
                onClick={() => {
                  sweep.reset();
                  void sweep.start();
                }}
              >
                Run sweeper
              </Button>
            </div>
            <div className="mt-3">
              <ActionNote action={sweep} />
              {report === "lost" ? (
                <Alert tone="warning">We got no answer, so we can't say what the sweep did. It may still be running. It is safe to run again.</Alert>
              ) : (
                report && <SweepResult r={report} />
              )}
            </div>
          </Card>

          <ClockCard />

          <PartnerWebhooksCard />

          <Card className="p-4 text-sm text-muted-foreground">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Reset demo</h2>
            <p className="mt-1">
              Not available yet. Wiping demo data would also erase payment and refund records, which could hide a real state such as
              "unknown" or "processing". Until a reset can keep those honest, use a terminal:{" "}
              <code className="rounded bg-muted px-1 font-mono">make seed TENANT=all</code> reloads the demo data and{" "}
              <code className="rounded bg-muted px-1 font-mono">make sweep</code> runs the sweeper for every business.
            </p>
            <div className="mt-3">
              <Button variant="outline" disabled aria-label="Reset demo (not available yet)">
                Reset demo
              </Button>
            </div>
          </Card>

          <Card className="p-4 text-sm text-muted-foreground">
            <h2 className="font-montserrat text-sm font-semibold text-foreground">Platform portal</h2>
            <p className="mt-1" data-testid="platform-portal">
              Health, jobs and AI performance across all businesses, with its own sign in.{" "}
              <Link to="/platform" className="underline underline-offset-2 hover:text-brand">Open the platform portal</Link>
            </p>
          </Card>
        </div>
      )}
    </>
  );
}
