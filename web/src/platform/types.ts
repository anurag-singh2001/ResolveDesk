// Shapes of the aggregate-only platform routes. Counts, sums and labels: no ids, no text.
export interface TenantRow { tenant_slug: string; vertical_pack: string }
export interface CaseCountRow { tenant_slug: string; day: string; status: string; case_count: number }
export interface ApprovalCountRow { tenant_slug: string; day: string; decision: string; mode: string; approval_count: number }
export interface ActivityRow { tenant_slug: string; last_system_event_at: string | null }
export interface LlmUsageRow {
  tenant_slug: string; day: string; provider: string; model: string; purpose: string; outcome: string;
  run_count: number; call_count: number; failure_count: number; tokens_in: number; tokens_out: number;
  cost_micro_paise: number; latency_ms_total: number;
}
export interface AlertRow {
  rule: string; scope: string; status: string; value: number; threshold: number;
  opened_at: string; last_seen_at: string; resolved_at: string | null;
}
export interface ErrorLogRow {
  service: string; level: string; event_code: string; error_class: string; day: string;
  occurrences: number; last_at: string;
}
export interface JobRunRow {
  tenant_slug: string; day: string; job: string; status: string; run_count: number;
  finished_count: number; duration_ms_total: number; last_started_at: string | null;
}

export interface SchedulerRunRow {
  day: string; job: string; status: string; run_count: number;
  finished_count: number; duration_ms_total: number; last_started_at: string | null;
}

export interface LabScenarioItem { id: string; kind: string; held_out: boolean; message: string }
export interface LabListing { tenants: string[]; scratch_configured: boolean; scenarios: LabScenarioItem[] }
export interface LabCompareRow { id: string; pipeline: string; before: string; now: string; change: string }
export interface LabSummaryRow { tenant: string; pipeline: string; metrics: Record<string, string> }
export interface LabComparison {
  last_report: { name: string; when: string } | null;
  scenarios: LabCompareRow[];
  new_rows: LabSummaryRow[];
  last_rows: LabSummaryRow[];
}
export interface LabRun {
  run_id: string; status: "idle" | "running" | "succeeded" | "failed"; tenant: string; ids: string[];
  pipeline: string; started_at: string | null; finished_at: string | null; message: string;
  comparison: LabComparison | null;
  /** The request that started it. "" when no run is known. */
  request_key: string;
  /** Only on the answer to a start: the run this request was first used for, so nothing new started. */
  repeat_of?: string | null;
}

// GET /platform/channel-requests (S23.C2): the one list here that is not an aggregate. It holds
// the business contact an HQ owner typed in for the platform team; no note, no ids.
export interface ChannelRequestRow {
  tenant_slug: string; tenant_name: string; channel_key: string; contact_name: string;
  contact_email: string | null; contact_phone: string | null; requested_at: string;
}
