// Shapes from docs/api/frontend-contract.md. Fields marked NEW there are optional here so the
// app keeps working against a backend that doesn't send them yet.

export type Role = "customer" | "location_manager" | "franchisee_owner" | "hq_owner";

export interface ChaosSettings {
  timeout_rate: number;
  transient_error_rate: number;
  accept_then_timeout_rate: number;
  error_rate: number;
  processing_rate: number;
  settle_after_polls: number;
  delay_ms: number;
  seed: number;
}

export type ChaosState = Record<string, ChaosSettings>;

// Simulated delivery-partner webhooks (S24, dev/test only; 404 elsewhere). HQ owner.
// GET /admin/partner-endpoints. The page never shows the secret; only the terminal script uses it.
export interface PartnerEndpoint {
  endpoint_id: string;
  source_key: string;
  label: string;
  location_name: string;
  secret?: string | null;
}

export type PartnerEventStatus = "applied" | "duplicate" | "ignored" | "rejected" | "invalid";

// GET /admin/partner-events?limit=20, newest first.
export interface PartnerEvent {
  received_at: string;
  source_key: string;
  type: string | null; // null on rejected and invalid rows: their body is not trusted
  event_id: string | null;
  order_ref: string | null;
  status: PartnerEventStatus;
  reason: string | null;
  order_id?: string | null; // the order in ResolveDesk, when one exists for this ref
}

export type PartnerScenario =
  | "new_order"
  | "late_delivery"
  | "on_time_delivery"
  | "cancel"
  | "complaint"
  | "replay_last"
  | "bad_signature";

// POST /admin/partner-sim/send. `sent` is a short summary of the event the server built.
export interface PartnerSendResult {
  sent: { event_id?: string; type?: string; order_ref?: string | null; [k: string]: unknown };
  result: { status: PartnerEventStatus; reason?: string | null };
  http_status: number;
}

export interface SweepReport {
  executed: string[];
  reconciled: string[];
  escalated_cases: string[];
  verified: string[];
  pruned_threads: number;
  events_published: number;
}

export interface Business {
  slug: string;
  name: string;
  vertical: string;
}

export interface DemoAccount {
  tenant: string;
  email: string;
  name: string;
  role: Role;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_at?: string; // NEW
}

export interface Me {
  user_id: string;
  name: string;
  email: string;
  role: Role;
  location_ids: string[];
  brand_ids: string[];
  tenant?: Business; // NEW
  growth_enabled?: boolean; // NEW: the tenant's growth flag
}

export interface Categories {
  categories: string[];
  free_text: boolean;
}

/** The customer's own choice of language for messages we send them (S5.6). */
export type Language = "en" | "hi-Latn" | "hi";

export interface Preferences {
  language: Language;
}

export interface PolicySection {
  id: string;
  anchor: string;
  title: string;
  text: string;
}

export interface PolicyDoc {
  id: string;
  title: string;
  topic: string;
  version: number;
  in_force_from: string;
  in_force_to: string | null;
  scope: string;
  sections: PolicySection[];
}

export type ManagedPolicyStatus = "draft" | "quarantined" | "published" | "revoked";

export type PdfHold = "legal" | "investigation" | null;

export interface PdfDeadline {
  updated_at: string;
  doc_key: string;
  version: number;
  reason: string | null;
  draft_expires_at: string | null;
  cutoff: string | null;
  due_at: string | null;
  hold: PdfHold;
  purged_at: string | null;
}

export interface PdfRetention {
  as_of: string;
  days: number;
  enabled: boolean;
  due: number;
  overdue: number;
  held: number;
  needs_review: number;
  purged: number;
  documents: PdfDeadline[];
}

export interface ManagedPolicyDoc {
  scope_key: string;
  doc_key: string;
  title: string;
  topic: string;
  version: number;
  in_force_from: string;
  in_force_to: string | null;
  scope: string;
  status: ManagedPolicyStatus;
  page_count: number | null;
  chunk_count: number;
  source_type: "markdown" | "pdf";
  category: string | null;
  reviewed_at: string | null;
  has_public_passage: boolean;
  reviewable: boolean;
}

export interface PolicyReview extends ManagedPolicyDoc {
  content_hash: string;
  review_token: string;
  pages: string[];
}

export interface PolicyPublication {
  review_token: string;
  category: "policy" | "sop" | "catalogue";
  confirmed_original: true;
  public_passage?: { title: string; page: number; excerpt: string };
}

export interface PolicyScopes {
  brands: Array<{ slug: string; name: string }>;
  locations: Array<{ slug: string; name: string }>;
}

export interface RuleLine {
  code: string;
  kind: "voucher" | "refund" | "refund_missing" | "apology";
  text: string;
  approval: "instant" | "team" | null;
  approval_text: string | null;
  max_paise: number | null;
  percent: number | null;
  min_minutes_late: number | null;
  label: string | null;
}

export interface CategoryRule {
  category: string;
  title: string;
  options: RuleLine[];
  tiers: RuleLine[];
  notes: string[];
  decided_by: "instant" | "team" | "mixed";
  setting_keys: string[];
}

/** One setting behind the rules; only staff receive these. */
export interface RuleSetting {
  key: string;
  value: unknown;
  source: "pack_default" | "tenant_override";
}

export interface RulesSummary {
  language: Language;
  pack_name: string;
  pack_version: number;
  pack_updated: string;
  settings_updated: string | null;
  in_force_since: string;
  in_force_text: string;
  narrower_note?: string | null;
  categories: CategoryRule[];
  settings: RuleSetting[];
}

export interface PrivacyContact {
  name: string;
  email: string;
}

export interface CustomerUpdate {
  case_id: string;
  transaction_id: string | null;
  order_ref: string | null;
  stage: string;
  action: string | null;
  amount_paise: number | null;
  message: string;
  updated_at: string;
  update_id: string;
  awaiting_choice: boolean;
}

export interface Order {
  id: string;
  external_ref: string;
  brand_id: string | null;
  location_id: string | null;
  brand_name?: string | null; // NEW
  location_name?: string | null; // NEW
  placed_at: string;
  total_paise: number;
  status: string;
  source?: string | null; // S22: the order channel (transactions.source)
  via_delivery_app?: boolean; // S22: placed through a third-party delivery app, which refunds it
}

export interface OrderItem {
  sku: string;
  name: string;
  quantity: number;
  quantity_fulfilled: number;
  total_paise: number;
}

export interface OrderDetail extends Order {
  items: OrderItem[];
  promised_at: string | null;
  completed_at: string | null;
}

export type Stage =
  | "received"
  | "investigating"
  | "awaiting_info"
  | "awaiting_approval"
  | "processing"
  | "confirmed"
  | "declined"
  | "escalated"
  | "closed";

export interface CustomerMessage {
  at: string;
  text: string;
}

/** Staff only: who to contact about a case. Customers never receive this. */
export interface CaseCustomer {
  ref: string;
  name: string;
  phone: string | null;
  email: string | null;
}

/** Live guidance for this specific case. Internal identifiers are staff-only. */
export interface CasePolicyEvidence {
  state: "available" | "blocked";
  title: string | null;
  page: number | null;
  excerpt: string | null;
  staff_key?: string | null;
  staff_version?: number | null;
}

export interface CaseAnswer {
  disposition: "answered" | "needs_human" | "refused_out_of_scope";
  message: string;
  status: string | null;
  policy_evidence: CasePolicyEvidence | null;
  staff_context: string[];
  review_requested: boolean;
}

export interface Case {
  id: string;
  customer?: CaseCustomer | null;
  transaction_id: string | null;
  order_ref?: string | null; // NEW
  category: string | null;
  stage: Stage | string;
  message: string;
  action: string | null;
  amount_paise: number | null;
  proposal_id: string | null;
  created_at?: string | null; // NEW
  customer_messages?: CustomerMessage[]; // only on GET /cases/{id}
  can_rerun_ai?: boolean; // staff, GET /cases/{id}: escalated because the AI was unavailable
  staff_messages?: StaffMessage[]; // GET /cases/{id}, staff only (S7.6)
  closed?: boolean;
  close_reason?: string | null;
  basis?: string[]; // which rule set the amount (S8.3)
  sources?: DecisionSource[]; // cited policy sections as links (S8.3)
  staff_review?: StaffReview | null;
  decided?: DecidedBy | null; // staff only, GET /cases/{id}
  policy_evidence?: CasePolicyEvidence | null; // GET /cases/{id} only
}

export interface RerunAiResult {
  status: "started" | "already_running" | string;
}

export interface StaffMessage {
  at: string;
  kind: "template" | "note";
  template_id: string | null;
  text: string;
  sender_user_id: string | null;
}

export interface ReplyTemplates {
  language: string;
  templates: Array<{ id: string; label: string; preview: string }>;
  close_reasons: Array<{ id: string; label: string }>;
  note_max_length: number;
  closed: boolean;
}

export interface TimelineEntry {
  at: string;
  stage: string;
  title: string;
  text: string;
}

export interface AuditEvent {
  occurred_at: string;
  actor_type: string;
  event: string;
  payload: Record<string, unknown>;
}

/** A cited policy section resolved on the server (S8.3): title and number from our policy table. */
export interface DecisionSource {
  doc_key: string | null;
  version: number | null;
  document_title: string | null;
  section_id: string | null;
  href: string; // /policies#<doc>-<section>, the document, or the page when the section changed
  section_changed: boolean;
  policy_revised?: boolean;
  note: string | null;
}

export interface PolicySectionDetail extends PolicySection {
  document_id: string;
  document_title: string;
  version: number;
  in_force_from: string;
  in_force_to: string | null;
}

export interface Citation {
  section_ref: string;
  doc_key: string;
  version: number | string;
}

/** A case that needs a person (GET /cases/queue, S7.3). */
export interface QueueItem {
  case_id: string;
  order_ref: string | null;
  location_name: string | null;
  category: string | null;
  status: string;
  reason_kind: "escalated" | "awaiting_approval";
  reason_code: string;
  reason: string;
  waiting_since: string;
  waiting_seconds: number;
  owner_user_id: string | null;
  owner_name: string | null;
  owned_by_me: boolean;
  language: string;
  amount_paise: number | null;
  proposal_id: string | null;
  action?: string | null;
  risk?: string | null;
}

/** Who decided a proposal (staff only). `name` is null when it was automatic or the account was erased. */
export interface DecidedBy {
  decision: string;
  mode: string; // human | auto
  decided_at: string;
  name: string | null;
  by_me: boolean;
}

export interface StaffReview {
  customer_chose: boolean;
  proposed_by_me: boolean;
  owner_name: string | null;
}

export interface PendingApproval {
  staff_review?: StaffReview;
  proposal_id: string;
  case_id: string;
  category: string | null;
  action: string;
  risk: "low" | "medium" | "high" | string;
  amount_paise: number | null;
  order_ref: string | null;
  order_total_paise: number | null;
  order_source?: string | null; // S22: the order's source system (delivery_app, pos, ...)
  approval_valid_minutes?: number | null; // S22: configured approval validity once decided
  reason: string;
  checks: Record<string, boolean | number | string>; // pass/fail booleans plus values (amounts, counts) and needs_* flags
  eligible: boolean;
  errors: string[];
  created_at?: string | null; // NEW
  customer_messages?: CustomerMessage[]; // only on GET /cases/{id}
  customer_message?: string | null; // NEW
  location_name?: string | null; // NEW
  citations?: Citation[]; // NEW
  basis?: string[]; // which rule set the amount (S8.3)
  sources?: DecisionSource[]; // cited sections as links (S8.3)
  offer?: StaffOffer | null; // S8.10: the question put to the customer, if any
  queue_reason?: "customer_chose" | "no_customer_answer" | "safety_review" | null; // S8.10
}

/** S8.10: what an approver sees of a question put to the customer. */
export interface StaffOffer {
  state: "open" | "expired";
  asked_at: string;
  expires_at: string;
  options: { code: string; kind: string; amount_paise: number }[];
}

export interface OfferedOption {
  code: string;
  action: string;
  amount_paise: number;
}

export interface AskSuggestion {
  proposal_id: string;
  can_ask: boolean;
  blocked_reason: string | null;
  answer_days: number;
  options: OfferedOption[];
}

export interface AskResult {
  proposal_id: string;
  expires_at: string;
  options: OfferedOption[];
}

/** S8.10: what the customer sees. Text comes from server templates in the case language. */
export interface CustomerOffer {
  state: "none" | "open" | "chosen" | "expired" | "review";
  heading: string;
  intro: string;
  expires_note: string;
  status_text: string;
  options: RemedyOption[];
  expires_at?: string | null;
}

export interface OutletInsight {
  location_id: string;
  name: string;
  cases_opened: number;
  refunds_confirmed_count: number;
  refunds_confirmed_paise: number;
  vouchers_issued_count: number;
  vouchers_issued_paise: number;
  median_decision_minutes: number | null;
  orders: number;
  repeat_rate_bp: number | null; // basis points; null with no orders
  min_sample?: number; // server's floor: fewer orders than this read "too few to judge"
}

export interface LocationRef {
  id: string;
  slug: string;
  name: string;
}

export interface GrowthSignal {
  id: string;
  location_id: string;
  metric: string;
  baseline_bp: number;
  recent_bp: number;
  baseline_n: number;
  recent_n: number;
  drop_bp: number;
  status: string;
  diagnosis: { findings?: string[]; hypotheses?: string[] };
  diagnosis_source: string;
  recent_end: string;
  campaign_id?: string | null; // NEW: the signal's campaign, once one was proposed
}

export interface CampaignApproval {
  decided_by: string;
  name?: string | null; // null: the account was erased
  by_me?: boolean;
  decided_at?: string;
  role: string;
  decision: "approved" | "rejected";
  expires_at: string;
}

export interface PlaybookEntry {
  verdict: string;
  uplift_bp: number | null;
  treatment_n: number;
  holdout_n: number;
  confidence_note: string;
  lesson: string;
}

export interface Campaign {
  id: string;
  signal_id: string;
  location_id: string;
  status: string;
  payload_hash: string;
  params: Record<string, unknown>;
  budget_paise: number;
  expires_at: string;
  sent_at: string | null;
  treatment_n: number;
  holdout_n: number;
  approvals: CampaignApproval[];
  fully_approved: boolean;
  playbook: PlaybookEntry | null;
  // Same counts as the calendar (S12.8); counts only, never customer ids.
  overlap_customers: number | null; // null: not known for this caller (never shown as 0)
  frequency_cap_customers: number | null;
}

export interface DecisionResponse {
  proposal_id: string;
  decision: "approved" | "rejected";
  expires_at: string;
  execution: string;
}

export interface SwitchAlternative {
  action: string;
  min_paise: number;
  max_paise: number;
  step_paise: number;
  needs_hq_above_paise: number | null;
  you_can_approve_up_to_paise: number;
  /** A voucher in place of a refund: the refund it replaces (max is that plus a small bonus). */
  replaces_refund_paise?: number | null;
}

export interface Alternatives {
  proposal_id: string;
  current_action: string;
  current_amount_paise: number | null;
  alternatives: SwitchAlternative[];
}

export interface SwitchResponse {
  old_proposal_id: string;
  proposal_id: string;
  action: string;
  amount_paise: number | null;
  decision: "approved" | null;
  waiting_for: "hq_owner" | "second_person" | string | null;
  self_approved?: "downgrade" | "owner_override" | null;
  expires_at: string | null;
  execution: string;
}

export interface ClockState {
  now: string;
  offset_seconds: number;
}

export interface ConsentState {
  purpose: string;
  channel: string;
  granted: boolean;
  updated_at: string | null;
}

export interface ConsentEvent {
  purpose: string;
  channel: string;
  granted: boolean;
  source: string;
  notice_version: string;
  at: string;
}

export interface ConsentPurposeCopy {
  purpose: string;
  channel: string;
  granted: boolean;
  title: string;
  benefit: string;
  sent: string;
  cap: string;
  cap_days: number;
  channel_label: string;
  switch_label: string;
  state_label: string;
}

export interface ConsentHistoryCopy extends ConsentEvent {
  purpose_label: string;
  channel_label: string;
  action_label: string;
}

export interface ConsentBenefits {
  language: string;
  headings: Record<"title" | "intro" | "history" | "note" | "on" | "off" | "notice", string>;
  always_on: { title: string; body: string; badge: string };
  purposes: ConsentPurposeCopy[];
  history_labelled: ConsentHistoryCopy[];
}

export interface Consents {
  notice_version: string;
  consents: ConsentState[];
  history: ConsentEvent[];
  benefits: ConsentBenefits;
}

export interface HeldItem {
  key: string;
  label: string;
  purpose: string;
  use: "help" | "marketing";
  use_label: string;
  retention: string;
  retention_provisional: boolean;
  value: string | null;
  count: number | null;
  summary: string;
}

export interface PrivacyContact {
  label: string;
  configured: boolean;
  name: string;
  email: string;
  response_target_days: number;
  response_text: string;
}

export interface DataHeld {
  language: string;
  headings: Record<"title" | "item" | "yours" | "purpose" | "keep" | "use" | "processors" | "not_kept" | "contact" | "page_title" | "page_subtitle" | "download_title" | "download_body" | "readable_link", string>;
  items: HeldItem[];
  processors: { name: string; role: string; data: string }[];
  not_kept: string[];
  provisional_label: string | null;
  contact: PrivacyContact;
}

export type ErasureStage = "received" | "deferred" | "done" | "withdrawn" | "rejected";
export interface ExportField {
  label: string;
  value: string;
}

export interface ExportSection {
  key: string;
  title: string;
  purpose: string | null;
  retention: string | null;
  retention_provisional: boolean;
  records: ExportField[][];
  history?: ExportField[][];
}

export interface ReadableExport {
  language: string;
  title: string;
  generated: string;
  tz_note: string;
  labels: { why: string; howlong: string; empty: string; history: string; print: string; back: string };
  provisional_label: string | null;
  sections: ExportSection[];
  contact: PrivacyContact;
}

export interface ErasureRequest {
  id: string;
  kind: string;
  status: "pending_approval" | "deferred" | "completed" | "withdrawn" | "rejected";
  stage: ErasureStage;
  stage_label: string;
  stage_text: string;
  reason_code: string | null;
  reason: string | null;
  deferred_until: string | null;
  received_at: string;
  received_text: string;
  expected_by: string | null;
  expected_text: string | null;
  completed_at: string | null;
  // What happened to the one completion message; null until it is final.
  completion_message: "sent" | "failed" | "unknown" | "expired" | "none" | null;
  can_withdraw: boolean;
  contact: PrivacyContact;
}

export interface ErasureInfo {
  language: string;
  title: string;
  intro: string;
  headings: Record<"remove" | "keep" | "wait", string>;
  remove: string[];
  keep: { key: string; label: string; reason: string; provisional: boolean }[];
  wait: string[];
  provisional_label: string | null;
  timing: string;
  target_days: number;
  contact: PrivacyContact;
  completion_notice: {
    channels: ("phone" | "email")[];
    default: "phone" | "email" | null;
    labels: Record<string, string>;
    text: string;
    choose: string;
  };
  buttons: Record<"request" | "confirm" | "back" | "withdraw", string>;
  confirm: { title: string; body: string };
  status_title: string;
}

export interface RemedyOption {
  code: string;
  kind: "voucher" | "refund" | string;
  title: string;
  summary: string; // amount computed by the server
  amount_paise: number;
  approval: "instant" | "team" | string;
  timing: string;
}

export interface RemedyOptions {
  options: RemedyOption[];
  choice_required: boolean;
  /** What is saved on the case; null before the customer has saved a choice. */
  chosen?: string | null;
}

export interface StaffRemedyOption {
  action: string;
  min_paise: number;
  max_paise: number;
}

export interface StaffRemedyOptions {
  categories: string[];
  category: string | null;
  options: StaffRemedyOption[];
  note: string | null;
}

export interface ProposedRemedy {
  proposal_id: string;
  case_id: string;
  action: string;
  amount_paise: number | null;
  created: boolean;
  status: "awaiting_approval" | "approved" | "executed" | "rejected" | "expired";
  needs_hq: boolean;
}

export interface PrivacyQueueItem {
  id: string;
  kind: string;
  customer_ref: string;
  status: "pending_approval" | "deferred";
  stage: "received" | "deferred";
  received_at: string;
  target_at: string;
  days_left: number;
  overdue: boolean;
  deferred_until: string | null;
  reason_code: string | null;
  reason: string | null;
}

export interface PrivacyQueue {
  target_days: number;
  truncated: boolean;
  items: PrivacyQueueItem[];
}

/** What approving an erasure would do, as counts only, with the approval bound to it. */
export interface PrivacyDryRun {
  request_id: string;
  status: string;
  remove: Record<string, number>;
  keep: Record<string, number>;
  deferred: { code: string; until: string | null; reason: string } | null;
  payload_hash: string;
  approval_token: string;
  expires_at: string;
}

// GET /insights/metrics. Money is integer paise, *_bp are basis points, null means no data.
export interface MetricPoint {
  bucket_start: string; // YYYY-MM-DD, start of the day or ISO week in the response timezone
  cases_opened: number;
  cases_by_category: Record<string, number>;
  refunds_count: number;
  refunds_paise: number;
  vouchers_count: number;
  vouchers_paise: number;
  remedy_spend_paise: number;
  decisions: number;
  median_decision_minutes: number | null;
  sla_met_bp: number | null;
  orders: number;
  repeat_orders: number;
  repeat_rate_bp: number | null;
  revenue_paise: number;
  aov_paise: number | null;
  ai_decided: number;
  ai_overridden: number;
  ai_accuracy_bp: number | null;
}

/** A rate with its sample size, in the platform quality view's convention (S20): under the
 * sample floor the state is low_sample and percent_tenths is null, so no percentage shows. */
export interface SampleMetric {
  state: "measured" | "zero" | "low_sample" | "unknown" | "not_applicable";
  numerator: number | null;
  denominator: number | null;
  percent_tenths: number | null;
  label: string;
}

/** Window totals for one group, summed on the server from integer counters (S22). */
export interface GroupSummary {
  cases_opened: number;
  cases_by_category: Record<string, number>;
  orders: number;
  revenue_paise: number;
  remedy_spend_paise: number;
  remedy_share_tenths: number | null; // tenths of a percent; null when there was no revenue
  remedy_share_label: string | null;
  ai_accuracy: SampleMetric;
  sla_met: SampleMetric;
  repeat_rate: SampleMetric;
}

export interface MetricGroup {
  id: string | null;
  name: string;
  points: MetricPoint[];
  summary: GroupSummary;
}

export interface MetricsResponse {
  granularity: "day" | "week";
  timezone: string;
  start: string;
  end: string;
  decision_sla_minutes: number;
  min_sample: number; // below this many cases a rate reads "too few to judge"
  groups: MetricGroup[];
}

export interface MetricsQuery {
  granularity: "day" | "week";
  days: number;
  group_by: "none" | "location" | "brand";
  location_id?: string;
  brand_id?: string;
}

// --- Segments and cohorts (S11.2): aggregates only, no customer identity ---------------------
export interface SegmentCell {
  segment: string;
  suppressed: boolean; // fewer customers than the small-cell minimum: numbers withheld
  in_segment: number | null;
  share_bp: number | null;
  orders: number | null;
  total_spend_paise: number | null;
  aov_paise: number | null;
  contactable_whatsapp: number | null;
  own_channel: number | null;
  aggregator_only: number | null;
  aggregator_only_not_contactable: number | null;
}

export interface SegmentGroup {
  id: string | null;
  name: string;
  customers: number | null; // null: hidden (under the small-cell minimum)
  segments: SegmentCell[];
}

export interface SegmentsResponse {
  as_of: string;
  lapsed_days: number;
  new_days: number;
  small_cell_min: number;
  cells_hidden_below_min: boolean;
  groups: SegmentGroup[];
}

export interface CohortCell {
  month: number;
  measurable: boolean;
  returned: number | null;
  return_bp: number | null;
}

export interface CohortRow {
  cohort_month: string;
  suppressed: boolean;
  size: number | null;
  cells: CohortCell[];
}

export interface CohortGroup {
  id: string | null;
  name: string;
  cohorts: CohortRow[];
}

export interface CohortsResponse {
  as_of: string;
  small_cell_min: number;
  cells_hidden_below_min: boolean;
  groups: CohortGroup[];
}

// S11.4: brand-level repeat-rate readings (GET /growth/brand-signals). Aggregates only.
export interface BrandSignal {
  brand_id: string;
  name: string;
  status: "drop" | "steady" | "low_volume";
  baseline_orders: number;
  recent_orders: number;
  min_orders: number;
  baseline_bp: number | null; // null when low_volume: no trend is shown
  recent_bp: number | null;
  drop_bp: number | null;
  diagnosis: { findings?: string[]; hypotheses?: string[] } | null;
}

// GET /channels (S23.C1). Status is computed on the server; "connected" never appears in demo.
// "simulated" (S24): an enabled test endpoint took an event in the last 24 h. Never a live connection.
export type ChannelStatus = "connected" | "demo_data" | "needs_approval" | "ready_to_set_up" | "available_on_request" | "simulated";

export interface Channel {
  key: string;
  name: string;
  kind: string;
  status: ChannelStatus;
  reads: string[];
  can_do: string[];
  cannot_do: string[];
  business_provides: string[];
  platform_approval: boolean;
  partner_app_note: string | null;
  last_received_at: string | null;
  requested_at: string | null;
}

export interface ChannelsResponse {
  demo: boolean;
  channels: Channel[];
}

// POST /channels/{key}/requests (S23.C2). HQ only; no other field is accepted.
export interface ChannelRequestBody {
  contact_name: string;
  contact_email?: string;
  contact_phone?: string;
  note?: string;
}

export interface BrandSignalsResponse {
  as_of: string;
  recent_start: string;
  baseline_start: string;
  definition: string;
  brands: BrandSignal[];
}

// GET /growth/calendar (S11.3a). Read-only. Money is integer paise; warnings are counts only.
export interface CalendarCampaign {
  id: string;
  status: string;
  location_id: string;
  location_name: string;
  brands: { id: string; name: string }[];
  audience_n: number;
  treatment_n: number;
  holdout_n: number;
  budget_paise: number;
  start: string;
  window_end: string;
  window_days: number;
  // Treatment members per send state; every state stays apart (never one "sent" total).
  send_counts: Record<string, number>;
  overlap_customers: number;
  frequency_cap_customers: number;
}

export interface CalendarResponse {
  as_of: string;
  campaigns: CalendarCampaign[];
}

export interface RoiArm {
  customers: number;
  ordered: number;
  orders: number;
  revenue_paise: number;
}

export interface RoiReport {
  campaign_id: string;
  status: string;
  verdict: string | null;
  window_over: boolean;
  arms: { treatment: RoiArm; holdout: RoiArm };
  send_states: Record<string, number>;
  incremental_revenue_paise: number | null;
  cost: { offer_budget_paise: number; message_cost_each_paise: number; message_cost_paise: number; succeeded_sends: number; gross_cost_paise: number; note: string };
  gross_margin_bp: number;
  gate: "ok" | "inconclusive" | "window_open";
  headline: { basis: "revenue" | "margin"; value_paise: number; net_paise: number; ratio_bp: number | null } | null;
  message: string | null;
  people_needed_per_arm: number | null;
  revenue_note: string;
  holdout_advice: { holdout_percent: number; audience_n: number; detectable_lift_bp: number | null; recommended_holdout_percent: number | null; note: string };
}

// GET /growth/channel-mix and POST /growth/spend (S11.3b, S12.7). Money is integer paise.
export interface ManualSpend {
  id: string;
  channel: string;
  amount_paise: number;
  period_start: string;
  period_end: string;
  /** The key the form sent; null on entries made without one. */
  idempotency_key?: string | null;
  verification: string;
}

export interface ChannelMix {
  whatsapp: { campaigns: number; budget_cap_paise: number; treatment_sends: number; succeeded_sends: number; note: string };
  manual_spend: ManualSpend[];
  manual_spend_note: string;
}

/** GET /home (S23): the HQ home for hq_owner and franchisee_owner. Every figure is computed on
 * the server in the caller's scope; the page only lays it out. */
export type NeedsKind = "approval" | "campaign_approval" | "signal" | "privacy_request";

export interface NeedsItem {
  kind: NeedsKind;
  /** The record the link opens: proposal, campaign, signal or data request. */
  id: string;
  case_id?: string | null;
  signal_id?: string | null;
  location_name?: string | null;
  since: string;
  due_at?: string | null;
  overdue: boolean;
  action?: string | null;
  amount_paise?: number | null;
  order_ref?: string | null;
  budget_paise?: number | null;
  metric?: string | null;
  drop_bp?: number | null;
  days_left?: number | null;
  customer_ref?: string | null;
}

export interface HomeComparison {
  state: "measured" | "low_sample";
  usual_tenths: number | null;
  change_percent_tenths: number | null;
  direction: "up" | "down" | "same" | null;
  label: string;
}

export interface HomeDayCount {
  actual: number;
  usual: HomeComparison;
}

export interface HomeYesterdayGroup {
  id: string | null;
  name: string;
  orders: HomeDayCount;
  late: HomeDayCount;
  complaints: HomeDayCount;
  refunds: HomeDayCount;
  late_share: SampleMetric;
  baseline_orders: number;
}

export interface HomeYesterday {
  date: string;
  timezone: string;
  group_by: "brand" | "location";
  channel: string | null;
  channels: string[];
  baseline_days: string[];
  late_after_minutes: number;
  min_sample: number;
  groups: HomeYesterdayGroup[];
  total: HomeYesterdayGroup;
}

export interface HomeMoneyWindow {
  start: string;
  end: string;
  refunds_count: number;
  refunds_paise: number;
  vouchers_count: number;
  vouchers_paise: number;
  total_paise: number;
  /** Delivery-app deductions: no payout data yet, so always unknown (never ₹0). */
  deductions: { state: "unknown"; paise: null; label: string };
}

export interface HomeFixSignal {
  id: string;
  location_id: string;
  location_name: string | null;
  metric: string;
  baseline_bp: number;
  recent_bp: number;
  baseline_n: number;
  recent_n: number;
  drop_bp: number;
  findings: string[];
  hypotheses: string[];
  diagnosis_source: string;
  recent_end: string;
}

export interface HomeResponse {
  as_of: string;
  demo_data: boolean;
  growth_enabled: boolean;
  needs_you: { items: NeedsItem[]; total: number; truncated: boolean };
  yesterday: HomeYesterday;
  money_lost: { channel: string | null; yesterday: HomeMoneyWindow; last_7_days: HomeMoneyWindow };
  fix_this_week: { state: "signal" | "none" | "module_off"; signal: HomeFixSignal | null };
}
