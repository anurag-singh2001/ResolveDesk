import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import { ApiError } from "../api/client";
import type { Campaign, CampaignApproval, GrowthSignal } from "../api/types";
import { ActionNote, busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { Section, SkeletonCard } from "../components/states";
import { Alert, Badge, Button, Card, Dl, EmptyState, ErrorState, PageHeader } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { formatPaise } from "../lib/money";
import { roleLabel } from "../lib/roles";
import { hashTargetClass, useHashTarget } from "../lib/useHashTarget";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { useFocusWhenLost, useKeepFocus } from "../lib/useFocusWhenLost";
import { useAuth } from "../auth/session";
import { ManualSpendPanel } from "./ManualSpendPanel";
import { RoiPanel } from "./RoiPanel";

/** Basis points → "12.3%", rounded half up with integer maths (same rule as the server's
 * format_pct in app/modules/growth/signals.py, so headline and diagnosis agree). */
export function pct(bp: number): string {
  const tenths = Math.floor((Math.abs(bp) + 5) / 10);
  return `${bp < 0 ? "-" : ""}${Math.floor(tenths / 10)}.${tenths % 10}%`;
}

/** The server's own words for a refusal, e.g. why this approver can't count (a 403 included). */
function refusal(action: { status: string; error: unknown }): string | null {
  const { error } = action;
  if (action.status !== "refused" || !(error instanceof ApiError) || typeof error.detail !== "string") return null;
  return `${error.detail.charAt(0).toUpperCase()}${error.detail.slice(1).replace(/\.$/, "")}.`;
}

type CampaignDecision = "approved" | "rejected";

/** Who approved or rejected so far. Roles stay visible: one approval must come from an HQ owner. */
function person(a: CampaignApproval): string {
  const who = a.by_me ? "You" : a.name;
  return who ? `${who} (${roleLabel(a.role)})` : roleLabel(a.role);
}

function Decide({ campaign, onAnswer, onStale }: { campaign: Campaign; onAnswer: (c: Campaign) => void; onStale: () => void }) {
  const [asking, setAsking] = useState<CampaignDecision | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const decide = useAction<[CampaignDecision], Campaign>({
    run: (decision) => api.decideCampaign(campaign.id, decision),
    check: async () => {
      const now = await api.campaign(campaign.id);
      if (now.approvals.some((a) => a.by_me)) return { outcome: "done", result: now };
      if (now.status !== "pending_approval") return { outcome: "refused", error: new ApiError(409, `campaign is ${humanize(now.status).toLowerCase()}`) };
      return { outcome: "not_done" };
    },
    guarded: true, // the server keeps one decision per person and campaign
  });
  const { status, result } = decide;
  useKeepFocus(box, decide.busy);
  useEffect(() => {
    if (status === "succeeded" && result) onAnswer(result);
    if (status === "refused") onStale();
    // Once per answer; the callbacks are new on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  const open = campaign.status === "pending_approval";
  const mine = campaign.approvals.find((a) => a.by_me);
  const lapsed = mine?.decision === "approved" && new Date(mine.expires_at).getTime() <= Date.now();
  return (
    <div ref={box} tabIndex={-1} className="space-y-3">
      <ActionNote action={decide} text={refusal(decide)} />
      {mine ? (
        <p role="status" className="text-sm text-foreground">
          You {mine.decision === "approved" ? "approved" : "rejected"} this campaign{mine.decided_at ? ` on ${formatDateTime(mine.decided_at)}` : ""}.
          {open && (lapsed ? " Your approval has expired and no longer counts. You cannot approve again." : " It still needs another approval before anything is sent.")}
        </p>
      ) : (
        open && (
          <>
            <Alert tone="info">
              Sending needs two different approvers, and at least one must be an HQ owner. You cannot approve twice. The
              system checks this when you decide.
            </Alert>
            {asking ? (
              <ConfirmPanel
                title={asking === "approved" ? "Approve this campaign?" : "Reject this campaign?"}
                confirmLabel={asking === "approved" ? "Yes, approve" : "Yes, reject"}
                confirmVariant={asking === "approved" ? "soft" : "danger"}
                busy={decide.busy}
                busyLabel={busyWords(status)}
                onCancel={() => setAsking(null)}
                onConfirm={() => {
                  decide.reset();
                  void decide.start(asking).then(() => setAsking(null));
                }}
              >
                {asking === "approved"
                  ? `The offer goes to ${campaign.treatment_n} customers, up to ${formatPaise(campaign.budget_paise)} in total, as soon as the last approval needed is in. You cannot take your approval back.`
                  : "Nothing will be sent, and this campaign cannot be reopened."}
              </ConfirmPanel>
            ) : status === "unknown" ? (
              <Button variant="outline" onClick={() => void decide.recheck()}>
                Check again
              </Button>
            ) : (
              <div className="flex flex-wrap gap-2">
                <Button variant="soft" onClick={() => setAsking("approved")}>
                  Approve campaign
                </Button>
                <Button variant="outline" onClick={() => setAsking("rejected")}>
                  Reject campaign
                </Button>
              </div>
            )}
          </>
        )
      )}
    </div>
  );
}

function Measure({ campaign, onAnswer }: { campaign: Campaign; onAnswer: (c: Campaign) => void }) {
  const measure = useAction<[], Campaign>({
    run: () => api.campaignVerdict(campaign.id),
    check: async () => {
      const now = await api.campaign(campaign.id);
      return now.playbook ? { outcome: "done", result: now } : { outcome: "not_done" };
    },
    guarded: true, // one result per campaign
  });
  const { status, result } = measure;
  useEffect(() => {
    if (status === "succeeded" && result) onAnswer(result);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);
  return (
    <div className="space-y-3">
      <ActionNote action={measure} text={refusal(measure)} />
      <Button
        variant="outline"
        loading={measure.busy}
        busyLabel={status === "checking" ? "Checking…" : "Measuring…"}
        onClick={() => {
          if (status === "unknown") return void measure.recheck();
          measure.reset();
          void measure.start();
        }}
      >
        {status === "unknown" ? "Check again" : "Measure result"}
      </Button>
    </div>
  );
}

function CampaignPanel({ signalId, campaignId, location }: { signalId: string; campaignId: string; location: string }) {
  const state = useApi(() => api.campaign(campaignId), [campaignId]);
  // The answer to an action, until the next read.
  const [answer, setAnswer] = useState<Campaign | null>(null);
  const playbook = useRef<HTMLDivElement>(null);
  const [refreshing, setRefreshing] = useState(false);
  useEffect(() => setAnswer(null), [state.data]); // a failed read keeps `data`, and so the answer
  const measured = Boolean((answer ?? state.data)?.playbook);
  useFocusWhenLost(playbook, measured);

  async function refresh() {
    setRefreshing(true);
    await state.reload();
    setRefreshing(false);
  }

  return (
    <div className="mt-4 border-t border-border pt-2">
      <Section state={state} what="this campaign" sign={false} skeleton={<SkeletonCard lines={8} className="min-h-96" label="Loading campaign…" />}>
        {(data) => {
          const current = answer ?? data;
          const pending = current.status === "pending_approval";
          const approved = current.approvals.filter((a) => a.decision === "approved");
          const refused = current.approvals.filter((a) => a.decision === "rejected");
          return (
            <div className="space-y-3" data-testid={`campaign-${signalId}`}>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-montserrat text-sm font-semibold text-foreground">Win-back campaign for {location}</h3>
                <Badge tone={current.status === "rejected" ? "danger" : current.fully_approved ? "success" : "warning"}>{humanize(current.status)}</Badge>
                <Button variant="quiet" className="ml-auto" loading={refreshing} busyLabel="Refreshing…" aria-label={`Refresh the campaign for ${location}`} onClick={() => void refresh()}>
                  Refresh
                </Button>
              </div>
              <Dl
                items={[
                  ["Audience (offer sent)", `${current.treatment_n} customers`],
                  ["Holdout (no offer, for comparison)", `${current.holdout_n} customers`],
                  ["Budget", formatPaise(current.budget_paise)],
                  [
                    "Approvals so far",
                    `${approved.length} of 2: ${approved.map(person).join(", ") || "none yet"}${
                      approved.length >= 2 && !approved.some((a) => a.role === "hq_owner") ? ". An HQ owner must still approve" : ""
                    }`,
                  ],
                  ...(refused.length ? [["Rejected by", refused.map(person).join(", ")] as [string, string]] : []),
                  ["Approval needed by", formatDateTime(current.expires_at)],
                  ["Sent", current.sent_at ? formatDateTime(current.sent_at) : "Not sent"],
                ]}
              />
              {pending && (current.overlap_customers === null || current.frequency_cap_customers === null) && (
                <Alert tone="info">
                  <span data-testid="calendar-warning-unavailable">Clash warnings are not available for your view of this campaign. Check the campaign calendar before approving.</span>
                </Alert>
              )}
              {pending && ((current.overlap_customers ?? 0) > 0 || (current.frequency_cap_customers ?? 0) > 0) && (
                <Alert tone="warning">
                  <span data-testid="calendar-warning">
                    Heads up, nothing is blocked: {current.overlap_customers ?? 0} customer{current.overlap_customers === 1 ? "" : "s"} also in an overlapping campaign and {current.frequency_cap_customers ?? 0} inside the 30-day frequency cap. See the{" "}
                    <Link to="/growth/calendar" className="underline underline-offset-2">campaign calendar</Link>.
                  </span>
                </Alert>
              )}
              <Decide campaign={current} onAnswer={setAnswer} onStale={() => void refresh()} />
              <RoiPanel campaignId={current.id} />
              {current.playbook ? (
                <div ref={playbook} tabIndex={-1} className="card-chai p-3 text-sm" data-testid="playbook">
                  <div className="font-medium text-foreground">Verdict: {humanize(current.playbook.verdict)}</div>
                  <p className="mt-1 text-foreground">{current.playbook.lesson}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {current.playbook.confidence_note} ({current.playbook.treatment_n} offered, {current.playbook.holdout_n} held out)
                  </p>
                </div>
              ) : (
                current.sent_at && <Measure campaign={current} onAnswer={setAnswer} />
              )}
            </div>
          );
        }}
      </Section>
    </div>
  );
}

function SignalCard({ signal, location }: { signal: GrowthSignal; location: string }) {
  const { me } = useAuth();
  const [campaignId, setCampaignId] = useState<string | null>(signal.campaign_id ?? null);
  const propose = useAction<[], string>({
    run: async () => (await api.proposeCampaign(signal.id)).id,
    check: async () => {
      const now = (await api.growthSignals()).find((x) => x.id === signal.id);
      if (!now) throw new Error("the signal is not in the list");
      return now.campaign_id ? { outcome: "done", result: now.campaign_id } : { outcome: "not_done" };
    },
    guarded: true, // one campaign per signal
  });
  const box = useRef<HTMLDivElement>(null);
  const made = propose.result;
  useEffect(() => {
    if (made) setCampaignId(made);
  }, [made]);
  useFocusWhenLost(box, campaignId !== null);
  const proposing = useRef<HTMLDivElement>(null);
  useKeepFocus(proposing, propose.busy);
  const findings = signal.diagnosis.findings ?? [];
  const hypotheses = signal.diagnosis.hypotheses ?? [];

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-montserrat text-sm font-semibold text-foreground">{location}: repeat customers down</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {pct(signal.baseline_bp)} before ({signal.baseline_n} orders), {pct(signal.recent_bp)} now ({signal.recent_n} orders),
            down {pct(signal.drop_bp).replace("%", "")} points.
          </p>
        </div>
        <Badge>{humanize(signal.status)}</Badge>
      </div>
      {findings.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-foreground" aria-label="What the data shows">
          {findings.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      {hypotheses.length > 0 && (
        <div className="mt-2 text-sm text-muted-foreground">
          <span className="font-medium">Possible causes (not confirmed):</span>
          <ul className="list-disc pl-5">
            {hypotheses.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </div>
      )}
      {campaignId ? (
        <div ref={box} tabIndex={-1}>
          <CampaignPanel signalId={signal.id} campaignId={campaignId} location={location} />
        </div>
      ) : (
        <div ref={proposing} tabIndex={-1} className="mt-4 space-y-3">
          <ActionNote action={propose} text={refusal(propose)} />
          <Button
            variant="soft"
            loading={propose.busy}
            busyLabel={busyWords(propose.status)}
            onClick={() => {
              if (propose.status === "unknown") return void propose.recheck();
              propose.reset();
              void propose.start();
            }}
          >
            {propose.status === "unknown" ? "Check again" : "Propose win-back campaign"}
          </Button>
          {me?.role === "hq_owner" && (
            <p className="text-xs text-muted-foreground">
              Whoever proposes cannot approve, and one approval must come from an HQ owner. If you are the only HQ owner, ask the outlet's manager to propose it.
            </p>
          )}
        </div>
      )}
    </Card>
  );
}

export function GrowthPage() {
  const { me } = useAuth();
  const state = useApi(() => api.growthSignals(), []);
  const locations = useApi(() => api.locations(), []);
  const [found, setFound] = useState<GrowthSignal[] | null>(null);
  // `lost`: no answer came, so this is only what is saved now.
  const refresh = useAction<[], { list: GrowthSignal[]; lost: boolean }>({
    run: async () => ({ list: await api.refreshSignals(), lost: false }),
    check: async () => ({ outcome: "done", result: { list: await api.growthSignals(), lost: true } }),
  });
  const { status, result } = refresh;
  useEffect(() => {
    if (status === "succeeded" && result) setFound(result.list);
  }, [status, result]);

  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  const nameOf = (id: string) => names.get(id) ?? "Outlet (name not loaded)";
  // Names and signals arrive together, so no heading changes under the reader.
  const page = { ...state, data: found ?? state.data, loading: state.loading || locations.loading };
  const target = useHashTarget(Boolean(!page.loading && page.data?.length));

  return (
    <>
      <PageHeader
        title="Growth"
        subtitle="Outlets where repeat customers are dropping, and win-back campaigns to test. Nothing is sent without two approvals."
        actions={
          me?.role === "hq_owner" ? (
            <Button
              variant="outline"
              loading={refresh.busy}
              busyLabel="Refreshing…"
              onClick={() => {
                if (status === "unknown") return void refresh.recheck();
                refresh.reset();
                void refresh.start();
              }}
            >
              {status === "unknown" ? "Check again" : "Refresh signals"}
            </Button>
          ) : undefined
        }
      />
      <div className="empty:hidden">
        <p role="status" className={status === "succeeded" && !result?.lost ? "mb-4 text-sm text-muted-foreground" : "sr-only"}>
          {status === "succeeded" && !result?.lost ? "Signals are up to date." : ""}
        </p>
        {status === "succeeded" && result?.lost && (
          <div className="mb-4">
            <Alert tone="warning">We got no answer to the refresh. This is what is saved now. You can refresh again.</Alert>
          </div>
        )}
      </div>
      <div className="mb-4 empty:hidden">
        <ActionNote action={refresh} text={refusal(refresh)} />
      </div>
      {locations.error != null && (
        <div className="mb-4">
          <ErrorState title="We couldn't load the outlet names." error={locations.error} onRetry={locations.reload} />
        </div>
      )}
      <Section
        state={page}
        what="the signals"
        skeleton={
          <div className="space-y-4">
            <SkeletonCard lines={5} className="min-h-56" label="Loading signals…" />
            <SkeletonCard lines={5} className="min-h-56" />
          </div>
        }
        empty={
          <EmptyState level={2} title="No signals right now">
            When an outlet's repeat-customer rate drops meaningfully, it shows up here.
          </EmptyState>
        }
      >
        {(list) => (
          <ul className="space-y-4">
            {list.map((s) => (
              <li key={s.id} id={`signal-${s.id}`} tabIndex={-1} className={target === `signal-${s.id}` ? hashTargetClass : undefined}>
                <SignalCard signal={s} location={nameOf(s.location_id)} />
              </li>
            ))}
          </ul>
        )}
      </Section>
      {me?.role === "hq_owner" && <ManualSpendPanel />}
    </>
  );
}
