import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { UnknownOutcomeError, errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Consents, DataHeld, ErasureInfo, ErasureRequest, ErasureStage, PrivacyContact } from "../api/types";
import { ActionNote, busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import {
  Alert,
  Badge,
  Button,
  Card,
  ErrorState,
  Field,
  Loading,
  PageHeader,
  ScrollRegion,
  Switch,
  inputClass,
  numClass,
  tableClass,
  tdClass,
  thClass,
} from "../components/ui";
import { Skeleton, SkeletonCard, SkeletonGroup, SkeletonRows } from "../components/states";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";


function when(iso: string): string {
  return new Date(iso).toLocaleString();
}

function ConsentCard({ data, onChange }: { data: Consents; onChange: (c: Consents) => void }) {
  const b = data.benefits;
  const [purpose, setPurpose] = useState("");
  // The switch keeps showing what is saved; it moves only when the server confirms.
  const saving = useAction<[string, boolean], Consents>({
    run: (which, granted) => api.setConsent(which, granted),
    check: async (which, granted) => {
      const now = await api.myConsents();
      const mine = now.benefits.purposes.filter((p) => p.purpose === which);
      return mine.length > 0 && mine.every((p) => p.granted === granted) ? { outcome: "done", result: now } : { outcome: "not_done" };
    },
    guarded: true, // it sets one value, so sending it twice leaves the same choice
  });
  const { status, result, reset } = saving;
  const changed = useRef(onChange);
  changed.current = onChange;
  useEffect(() => {
    if (status !== "succeeded" || !result) return;
    changed.current(result);
    reset();
    // "Check again" goes away here, so its focus moves to the switch it was about.
    if (!document.activeElement || document.activeElement === document.body || document.activeElement.matches(":disabled")) {
      document.querySelector<HTMLElement>(`[data-testid="consent-${purpose}"] [role="switch"]`)?.focus({ preventScroll: true });
    }
  }, [status, result, reset, purpose]);

  return (
    <Card className="p-5">
      <h2 className="font-montserrat text-base font-semibold text-foreground">{b.headings.title}</h2>
      <p className="mt-1 text-sm text-muted-foreground">{b.headings.intro}</p>
      <ul className="mt-3 divide-y divide-border">
        {b.purposes.map((p) => (
          <li key={`${p.purpose}-${p.channel}`} className="space-y-2 py-3" data-testid={`consent-${p.purpose}`}>
            <h3 className="text-sm font-semibold text-foreground">{p.title}</h3>
            <p className="text-sm text-foreground">{p.benefit}</p>
            <p className="text-sm text-muted-foreground">
              {p.sent} {p.cap} {p.channel_label}.
            </p>
            <Switch
              id={`consent-${p.purpose}-${p.channel}`}
              label={p.switch_label}
              stateLabel={p.state_label}
              checked={p.granted}
              busy={saving.busy || status === "unknown"}
              onChange={(next) => {
                setPurpose(p.purpose);
                reset();
                void saving.start(p.purpose, next);
              }}
            />
            {/* Always one line high, so nothing moves when "Sending…" appears. */}
            <p role="status" className="min-h-5 text-right text-xs text-muted-foreground">
              {purpose === p.purpose && saving.busy ? busyWords(status) : ""}
            </p>
            {purpose === p.purpose && <ActionNote action={saving} />}
            {purpose === p.purpose && (status === "unknown" || status === "checking") && (
              <Button variant="outline" loading={saving.busy} busyLabel={busyWords(status)} onClick={() => void saving.recheck()}>Check again</Button>
            )}
          </li>
        ))}
        <li className="space-y-1 py-3" data-testid="consent-always-on">
          <h3 className="text-sm font-semibold text-foreground">
            {b.always_on.title}
            <Badge tone="muted" className="ml-2">{b.always_on.badge}</Badge>
          </h3>
          <p className="text-sm text-muted-foreground">{b.always_on.body}</p>
        </li>
      </ul>
      <p className="mt-2 text-sm text-foreground" data-testid="consent-note">{b.headings.note}</p>
      {b.history_labelled.length > 0 && (
        <details className="mt-3 text-sm text-muted-foreground" open>
          <summary className="cursor-pointer">{b.headings.history}</summary>
          <ul className="mt-2 space-y-1" data-testid="consent-history">
            {b.history_labelled.map((h, i) => (
              <li key={i}>
                {when(h.at)}: {h.action_label} {h.purpose_label} {h.channel_label}. {b.headings.notice}: {h.notice_version}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}

function List({ items, testId }: { items: ReactNode[]; testId: string }) {
  return (
    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted-foreground" data-testid={testId}>
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  );
}

function ErasureExplained({ info }: { info: ErasureInfo }) {
  const h = info.headings;
  return (
    <div className="mt-3 space-y-4">
      <div>
        <h3 className="text-sm font-semibold text-foreground">{h.remove}</h3>
        <List testId="erase-remove" items={info.remove} />
      </div>
      <div>
        <h3 className="text-sm font-semibold text-foreground">{h.keep}</h3>
        <List
          testId="erase-keep"
          items={info.keep.map((k) => (
            <span key={k.key}>
              <span className="text-foreground">{k.label}.</span> {k.reason}
              {k.provisional && info.provisional_label && (
                <Badge tone="warning" className="ml-1">{info.provisional_label}</Badge>
              )}
            </span>
          ))}
        />
      </div>
      <div>
        <h3 className="text-sm font-semibold text-foreground">{h.wait}</h3>
        <List testId="erase-wait" items={info.wait} />
      </div>
      <p className="text-sm text-muted-foreground" data-testid="erase-timing">{info.timing}</p>
    </div>
  );
}

const STAGE_TONE: Record<ErasureStage, "info" | "warning" | "success" | "neutral"> = {
  received: "info",
  deferred: "warning",
  done: "success",
  withdrawn: "neutral",
  rejected: "warning",
};

// The skeletons below follow the server's fixed copy (app/engine/data_held.py): eight items held,
// and what an erasure removes, keeps and waits for.

function ErasureSkeleton() {
  const list = (rows: number, row: string) => (
    <div className="space-y-2">
      <Skeleton className="h-4 w-1/4" />
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className={row} />)}
    </div>
  );
  return (
    <Card className="p-5">
      <SkeletonGroup className="space-y-4">
        <div className="space-y-2">
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-10 sm:h-5" />
        </div>
        {list(6, "h-4 w-1/2")}
        {list(6, "h-20 sm:h-9")}
        {list(2, "h-14 sm:h-9")}
        <Skeleton className="h-9 w-40" />
      </SkeletonGroup>
    </Card>
  );
}

function HeldSkeleton() {
  return (
    <Card className="p-5">
      <SkeletonGroup className="space-y-4">
        <Skeleton className="h-6 w-56" />
        <SkeletonRows rows={8} rowClassName="h-44 sm:h-24" />
        <Skeleton className="h-24 sm:h-20" />
      </SkeletonGroup>
    </Card>
  );
}

function ErasureCard() {
  const info = useApi(() => api.erasureInfo(), []);
  const current = useApi(() => api.myErasureRequest(), []);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [latest, setLatest] = useState<ErasureRequest | null>(null);
  // The last request or withdrawal got no clear answer, so only a fresh read may show a status.
  const [unsure, setUnsure] = useState(false);
  const [via, setVia] = useState<"phone" | "email" | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const statusBox = useRef<HTMLDivElement>(null);
  // The button that was pressed is gone once the status changes, so the new status takes its focus.
  useEffect(() => {
    if (latest && document.activeElement === document.body) statusBox.current?.focus();
  }, [latest]);

  if (info.loading || current.loading) return <ErasureSkeleton />;
  if (info.error || !info.data) return <ErrorState error={info.error} onRetry={info.reload} />;
  if (current.error) return <ErrorState error={current.error} onRetry={current.reload} />;
  const text = info.data;
  const notice = text.completion_notice;
  const req = latest ?? current.data;
  const open = req?.can_withdraw ?? false;
  const unchecked = unsure && (current.refreshing || current.refreshError != null);

  async function act(call: () => Promise<ErasureRequest>) {
    setBusy(true);
    setFailure(null);
    setUnsure(false);
    try {
      setLatest(await call());
      setConfirming(false);
    } catch (err) {
      setFailure(errorMessage(err));
      if (err instanceof UnknownOutcomeError) {
        setUnsure(true);
        setLatest(null);
        setConfirming(false);
        await current.reload();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <div ref={card} tabIndex={-1}>
      <h2 className="font-montserrat text-base font-semibold text-foreground">{text.title}</h2>
      <p className="mt-1 text-sm text-muted-foreground">{text.intro}</p>
      <ErasureExplained info={text} />
      {failure && <Alert>{failure}</Alert>}
      {unchecked && (current.refreshError != null ? <ErrorState error={current.refreshError} onRetry={current.reload} /> : <Loading />)}
      {!unchecked && req && (
        <div ref={statusBox} tabIndex={-1} className="mt-4 border-t border-border pt-3 text-sm" data-testid="erasure-status">
          <h3 className="font-semibold text-foreground">{text.status_title}</h3>
          <p className="mt-2">
            <Badge tone={STAGE_TONE[req.stage]}>{req.stage_label}</Badge>
          </p>
          <p className="mt-2 text-foreground">{req.stage_text}</p>
          <p className="mt-1 text-muted-foreground">{req.received_text}</p>
          {req.expected_text && <p className="text-muted-foreground">{req.expected_text}</p>}
          <div className="mt-2">
            <ContactLine contact={req.contact} />
          </div>
        </div>
      )}
      {!unchecked && open && (
        <div className="mt-3">
          <Button variant="outline" loading={busy} busyLabel="Sending…" onClick={() => void act(() => api.withdrawErasure())}>
            {text.buttons.withdraw}
          </Button>
        </div>
      )}
      {!unchecked && !open && (
        <div className="mt-3">
          <Button variant="danger" disabled={confirming} onClick={() => setConfirming(true)}>
            {text.buttons.request}
          </Button>
        </div>
      )}
      {!unchecked && !open && confirming && (
        <div className="mt-3">
        <ConfirmPanel
          title={text.confirm.title}
          confirmLabel={text.buttons.confirm}
          cancelLabel={text.buttons.back}
          confirmVariant="danger"
          busy={busy}
          onCancel={() => setConfirming(false)}
          onConfirm={() => void act(() => api.requestErasure(via ?? notice.default ?? undefined))}
          returnFocusRef={card}
          data-testid="erase-confirm"
        >
          <p>{text.confirm.body}</p>
          <p className="mt-2 text-sm text-foreground" data-testid="erase-notice">{notice.text}</p>
          {notice.channels.length > 1 && (
            <div className="mt-2">
              <Field label={notice.choose} htmlFor="erase-notify-via">
                <select
                  id="erase-notify-via"
                  className={inputClass}
                  value={via ?? notice.default ?? ""}
                  onChange={(e) => setVia(e.target.value as "phone" | "email")}
                >
                  {notice.channels.map((c) => (
                    <option key={c} value={c}>{notice.labels[c]}</option>
                  ))}
                </select>
              </Field>
            </div>
          )}
        </ConfirmPanel>
        </div>
      )}
      </div>
    </Card>
  );
}

function ContactLine({ contact }: { contact: PrivacyContact }) {
  const who = [contact.name, contact.email].filter(Boolean).join(", ");
  return (
    <p className="text-sm text-foreground" data-testid="privacy-contact">
      <span className="font-medium">{contact.label}:</span> {who}
      {who ? ". " : ""}
      {contact.response_text}
    </p>
  );
}

function HeldCard({ data }: { data: DataHeld }) {
  const h = data.headings;
  return (
    <Card className="p-5">
      <h2 className="font-montserrat text-base font-semibold text-foreground">{h.title}</h2>
      <ScrollRegion className="mt-3" label={h.title}>
        <table className={tableClass} data-testid="held-table">
          <thead>
            <tr>
              <th scope="col" className={thClass}>{h.item}</th>
              <th scope="col" className={thClass}>{h.yours}</th>
              <th scope="col" className={thClass}>{h.purpose}</th>
              <th scope="col" className={thClass}>{h.keep}</th>
              <th scope="col" className={thClass}>{h.use}</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) => (
              <tr key={item.key} data-testid={`held-${item.key}`}>
                <th scope="row" className={`${tdClass} text-left font-medium`}>{item.label}</th>
                <td className={`${tdClass} ${numClass}`}>{item.summary}</td>
                <td className={`${tdClass} text-muted-foreground`}>{item.purpose}</td>
                <td className={`${tdClass} text-muted-foreground`}>
                  {item.retention}
                  {item.retention_provisional && data.provisional_label && (
                    <Badge tone="warning" className="ml-1">{data.provisional_label}</Badge>
                  )}
                </td>
                <td className={`${tdClass} text-muted-foreground`}>{item.use_label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      {data.processors.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-foreground">
            {h.processors}
            {data.provisional_label && (
              <Badge tone="warning" className="ml-2">{data.provisional_label}</Badge>
            )}
          </h3>
          <ul className="mt-1 space-y-1 text-sm text-muted-foreground" data-testid="held-processors">
            {data.processors.map((p) => (
              <li key={p.name}>
                {p.name} ({p.role}): {p.data}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.not_kept.length > 0 && (
        <div className="mt-4" data-testid="held-not-kept">
          <h3 className="text-sm font-semibold text-foreground">{h.not_kept}</h3>
          <ul className="mt-1 space-y-1 text-sm text-muted-foreground">
            {data.not_kept.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

// Getting your own data must not depend on the "what we hold" read succeeding.
const FALLBACK = {
  page_title: "Privacy & data",
  download_title: "Download my data",
  download_body: "A copy of your details, orders, cases and choices.",
  readable_link: "Open readable version",
};

export function PrivacyPage() {
  const held = useApi(() => api.dataHeld(), []);
  const consents = useApi(() => api.myConsents(), []);
  const [downloading, setDownloading] = useState(false);
  const [dlError, setDlError] = useState<string | null>(null);
  const [latest, setLatest] = useState<Consents | null>(null);

  async function download() {
    setDownloading(true);
    setDlError(null);
    try {
      const body = await api.dataExport();
      const blob = new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "my-data.json";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDlError(errorMessage(err));
    } finally {
      setDownloading(false);
    }
  }

  const current = latest ?? consents.data;
  const downloadText = held.data?.headings ?? FALLBACK;
  return (
    <>
      <PageHeader title={held.data?.headings.page_title ?? FALLBACK.page_title} subtitle={held.data?.headings.page_subtitle ?? (held.loading && <Skeleton className="h-10 w-96 sm:h-6" />)} />
      <div className="space-y-4">
        {(held.loading || held.data) && (
          // One height for both, so the cards below stay put when the contact arrives.
          <Card className="min-h-28 p-4 sm:min-h-20">
            {held.data ? (
              <ContactLine contact={held.data.contact} />
            ) : (
              <SkeletonGroup label="" className="space-y-2">
                <Skeleton />
                <Skeleton className="h-4 w-3/5" />
              </SkeletonGroup>
            )}
          </Card>
        )}
        {held.loading ? (
          <HeldSkeleton />
        ) : held.error || !held.data ? (
          <ErrorState error={held.error} onRetry={held.reload} />
        ) : (
          <HeldCard data={held.data} />
        )}
        {consents.loading ? (
          <SkeletonCard lines={7} className="h-96" />
        ) : consents.error || !current ? (
          <ErrorState error={consents.error} onRetry={consents.reload} />
        ) : (
          <ConsentCard data={current} onChange={setLatest} />
        )}
        {held.loading ? <SkeletonCard label="" lines={2} className="h-40" /> : (
        <Card className="p-5">
          <h2 className="font-montserrat text-base font-semibold text-foreground">{downloadText.download_title}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{downloadText.download_body}</p>
          {dlError && <Alert>{dlError}</Alert>}
          <div className="mt-3">
            <Button variant="outline" loading={downloading} busyLabel="Preparing…" onClick={() => void download()}>
              {downloadText.download_title}
            </Button>
            <Link
              to="/privacy/export"
              className="ml-4 inline-flex min-h-6 items-center text-sm font-medium text-foreground underline underline-offset-2 transition-colors duration-200 hover:text-brand"
            >
              {downloadText.readable_link}
            </Link>
          </div>
        </Card>
        )}
        <ErasureCard />
        {held.data && (
          <footer className="border-t border-border pt-3">
            <ContactLine contact={held.data.contact} />
          </footer>
        )}
      </div>
    </>
  );
}
