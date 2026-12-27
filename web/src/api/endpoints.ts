import { request } from "./client";
import type {
  ReadableExport,
  AuditEvent,
  ChaosSettings,
  ChaosState,
  ClockState,
  PartnerEndpoint,
  PartnerEvent,
  PartnerScenario,
  PartnerSendResult,
  Business,
  Campaign,
  CalendarResponse,
  RoiReport,
  ChannelMix,
  ManualSpend,
  Case,
  CustomerUpdate,
  CaseAnswer,
  GrowthSignal,
  BrandSignalsResponse,
  ChannelRequestBody,
  ChannelsResponse,
  LocationRef,
  RerunAiResult,
  OutletInsight,
  HomeResponse,
  MetricsQuery,
  MetricsResponse,
  SegmentsResponse,
  CohortsResponse,
  Categories,
  Alternatives,
  AskResult,
  AskSuggestion,
  CustomerOffer,
  DecidedBy,
  DecisionResponse,
  SwitchResponse,
  DemoAccount,
  LoginResponse,
  Me,
  Order,
  OrderDetail,
  PendingApproval,
  QueueItem,
  StaffRemedyOptions,
  ProposedRemedy,
  PrivacyContact,
  PrivacyDryRun,
  PrivacyQueue,
  PolicyDoc,
  RulesSummary,
  PolicySectionDetail,
  ManagedPolicyDoc,
  PdfHold,
  PdfRetention,
  PolicyPublication,
  PolicyReview,
  PolicyScopes,
  SweepReport,
  Consents,
  DataHeld,
  ErasureInfo,
  ErasureRequest,
  TimelineEntry,
  Language,
  Preferences,
  ReplyTemplates,
  RemedyOptions,
} from "./types";

const enc = encodeURIComponent;

export interface ApprovalFilters {
  location_id?: string;
  action?: string;
  sort?: string;
}

export interface QueueFilters {
  reason?: string;
  category?: string;
  owned_by_me?: boolean;
}

export const api = {
  // Demo controls (APP_ENV dev/test only; 404 elsewhere).
  chaos: () => request<ChaosState>("/admin/chaos"),
  setChaos: (service: string, settings: Partial<ChaosSettings>) =>
    request<ChaosState>("/admin/chaos", { method: "POST", body: { service, ...settings } }),
  sweep: () => request<SweepReport>("/admin/sweep", { method: "POST" }),
  clock: () => request<ClockState>("/admin/clock"),
  /** Steps add up, so each says where the clock was; the server refuses a repeat. */
  advanceClock: (advance_seconds: number, expected_offset_seconds: number) =>
    request<ClockState>("/admin/clock", { method: "POST", body: { advance_seconds, expected_offset_seconds } }),
  resetClock: () => request<ClockState>("/admin/clock", { method: "POST", body: { reset: true } }),
  // Simulated delivery-partner webhooks (S24). Same dev/test-only rule.
  partnerEndpoints: () => request<PartnerEndpoint[]>("/admin/partner-endpoints"),
  partnerEvents: (limit = 20) => request<PartnerEvent[]>(`/admin/partner-events?limit=${limit}`),
  sendPartnerEvent: (source_key: string, scenario: PartnerScenario) =>
    request<PartnerSendResult>("/admin/partner-sim/send", { method: "POST", body: { source_key, scenario } }),
  businesses: () => request<Business[]>("/auth/businesses", { anonymous: true }),
  demoAccounts: () => request<DemoAccount[]>("/auth/demo-accounts", { anonymous: true }),
  login: (tenant: string, email: string, password: string) =>
    request<LoginResponse>("/auth/login", {
      method: "POST",
      body: { tenant, email, password },
      anonymous: true,
    }),
  me: () => request<Me>("/me"),
  myConsents: () => request<Consents>("/me/consents"),
  setConsent: (purpose: string, granted: boolean) =>
    request<Consents>(`/me/consents/${enc(purpose)}`, { method: "POST", body: { granted } }),
  dataHeld: () => request<DataHeld>("/me/data-held"),
  dataExport: () => request<unknown>("/me/data-export"),
  readableExport: () => request<ReadableExport>("/me/data-export/readable"),
  myErasureRequest: () => request<ErasureRequest | null>("/me/erasure-request"),
  requestErasure: (notifyVia?: "phone" | "email") =>
    request<ErasureRequest>("/me/erasure-request", { method: "POST", body: notifyVia ? { notify_via: notifyVia } : {} }),
  erasureInfo: () => request<ErasureInfo>("/me/erasure-info"),
  privacyQueue: () => request<PrivacyQueue>("/data-requests/queue"),
  privacyDryRun: (id: string) => request<PrivacyDryRun>(`/data-requests/${enc(id)}/dry-run`),
  rejectErasure: (id: string, reason: string) =>
    request<unknown>(`/data-requests/${enc(id)}/reject`, { method: "POST", body: { reason } }),
  approveErasure: (id: string, d: PrivacyDryRun) =>
    request<{ status?: string; reason?: string | null }>(`/data-requests/${enc(id)}/approve`, {
      method: "POST",
      body: { payload_hash: d.payload_hash, approval_token: d.approval_token },
    }),
  withdrawErasure: () => request<ErasureRequest>("/me/erasure-request/cancel", { method: "POST" }),
  categories: () => request<Categories>("/meta/categories"),
  preferences: () => request<Preferences>("/me/preferences"),
  setPreferences: (language: Language) =>
    request<Preferences>("/me/preferences", { method: "PUT", body: { language } }),
  policies: () => request<PolicyDoc[]>("/policies"),
  rulesSummary: () => request<RulesSummary>("/policies/rules-summary"),
  policySection: (docKey: string, section: string) =>
    request<PolicySectionDetail>(`/policies/${enc(docKey)}/${enc(section)}`),
  managedPolicies: () => request<ManagedPolicyDoc[]>("/policies/manage"),
  pdfRetention: () => request<PdfRetention>("/policies/retention"),
  savePdfRetention: (days: number) =>
    request<PdfRetention>("/policies/retention", { method: "PUT", body: { days } }),
  savePdfHold: (id: string, hold: PdfHold, expected_updated_at: string) =>
    request<PdfRetention>(`/policies/${enc(id)}/hold`, { method: "PUT", body: { hold, expected_updated_at } }),
  policyScopes: () => request<PolicyScopes>("/policies/scopes"),
  uploadPolicyPdf: (form: FormData) =>
    request<ManagedPolicyDoc>("/policies/uploads", { method: "POST", body: form }),
  /** This person's own upload with this key; 404 when it did not arrive. */
  sentPolicyUpload: (key: string) => request<ManagedPolicyDoc>(`/policies/uploads/${enc(key)}`),
  reviewPolicy: (id: string) => request<PolicyReview>(`/policies/${enc(id)}/review`),
  publishPolicy: (id: string, body: PolicyPublication, replaces = "") =>
    request<ManagedPolicyDoc>(`/policies/${enc(id)}/publish${replaces ? "?replaces=" + enc(replaces) : ""}`, { method: "POST", body }),
  revokePolicy: (id: string) =>
    request<ManagedPolicyDoc>(`/policies/${enc(id)}/revoke`, { method: "POST", body: {} }),
  privacyContact: () => request<PrivacyContact>("/meta/privacy"),
  orders: (limit = 50) => request<Order[]>(`/orders?limit=${limit}`),
  order: (id: string) => request<OrderDetail>(`/orders/${enc(id)}`),
  customerUpdates: () => request<CustomerUpdate[]>("/customer/updates"),
  cases: (limit = 100) => request<Case[]>(`/cases?limit=${limit}`),
  case: (id: string) => request<Case>(`/cases/${enc(id)}`),
  /** The case without the customer's contact block (no contact view is recorded). */
  caseStatus: (id: string) => request<Case>(`/cases/${enc(id)}?contact=false`),
  askCase: (id: string, question: string, language: Language, signal: AbortSignal) =>
    request<CaseAnswer>(`/cases/${enc(id)}/questions`, {
      method: "POST", body: { question, language }, signal,
    }),
  questionReviews: () =>
    request<{ case_id: string; requested_at: string }[]>("/case-question-reviews"),
  acknowledgeQuestion: (id: string, requested_at: string) =>
    request<{ ok: boolean }>(`/cases/${enc(id)}/question-review/ack`, {
      method: "POST", body: { requested_at },
    }),
  replyTemplates: (id: string) => request<ReplyTemplates>(`/cases/${enc(id)}/reply-templates`),
  staffReply: (id: string, body: { template_id: string; note?: string; idempotency_key: string }) =>
    request<{ sent: boolean }>(`/cases/${enc(id)}/staff-reply`, { method: "POST", body }),
  closeCase: (id: string, reason: string) =>
    request<{ case_id: string; status: string; close_reason: string }>(`/cases/${enc(id)}/close`, {
      method: "POST",
      body: { reason },
    }),
  orderRemedyOptions: (orderId: string, category: string) =>
    request<RemedyOptions>(`/orders/${enc(orderId)}/remedy-options?category=${enc(category)}`),
  caseRemedyOptions: (id: string) => request<RemedyOptions>(`/cases/${enc(id)}/remedy-options`),
  setRemedyChoice: (id: string, option: string) =>
    request<Case>(`/cases/${enc(id)}/remedy-choice`, { method: "PUT", body: { option } }),
  createCase: (body: { transaction_id: string; category: string | null; message: string; remedy_choice?: string | null; idempotency_key: string }) =>
    request<Case>("/cases", { method: "POST", body }),
  replyToCase: (id: string, message: string, idempotency_key?: string) =>
    request<Case>(`/cases/${enc(id)}/messages`, { method: "POST", body: { message, idempotency_key } }),
  /** The case this person's own report or reply with this key landed on; 404 when none did. */
  customerSent: (key: string) => request<{ case_id: string }>(`/customer/sent/${enc(key)}`),
  rerunAi: (id: string) => request<RerunAiResult>(`/cases/${enc(id)}/rerun-ai`, { method: "POST" }),
  timeline: (id: string) => request<TimelineEntry[]>(`/cases/${enc(id)}/timeline`),
  events: (id: string) => request<AuditEvent[]>(`/cases/${enc(id)}/events`),
  staffRemedyOptions: (id: string) =>
    request<StaffRemedyOptions>(`/cases/${enc(id)}/staff-remedy-options`),
  categorise: (id: string, category: string) =>
    request<StaffRemedyOptions>(`/cases/${enc(id)}/categorise`, { method: "POST", body: { category } }),
  proposeRemedy: (id: string, action: string, amount_paise: number) =>
    request<ProposedRemedy>(`/cases/${enc(id)}/propose`, { method: "POST", body: { action, amount_paise } }),
  approvals: (limit = 200, filters: ApprovalFilters = {}) => {
    const q = new URLSearchParams({ limit: String(limit) });
    if (filters.location_id) q.set("location_id", filters.location_id);
    if (filters.action) q.set("action", filters.action);
    if (filters.sort && filters.sort !== "oldest") q.set("sort", filters.sort);
    return request<PendingApproval[]>(`/approvals?${q.toString()}`);
  },
  caseQueue: (filters: QueueFilters = {}) => {
    const q = new URLSearchParams();
    if (filters.reason) q.set("reason", filters.reason);
    if (filters.category) q.set("category", filters.category);
    if (filters.owned_by_me) q.set("owned_by_me", "true");
    const qs = q.toString();
    return request<QueueItem[]>(`/cases/queue${qs ? `?${qs}` : ""}`);
  },
  locations: () => request<LocationRef[]>("/locations"),
  outletInsights: () => request<OutletInsight[]>("/insights/outlets"),
  home: (channel?: string | null) => request<HomeResponse>(`/home${channel ? `?channel=${enc(channel)}` : ""}`),
  metrics: (q: MetricsQuery) => {
    const p = new URLSearchParams({ granularity: q.granularity, days: String(q.days), group_by: q.group_by });
    if (q.location_id) p.set("location_id", q.location_id);
    if (q.brand_id) p.set("brand_id", q.brand_id);
    return request<MetricsResponse>(`/insights/metrics?${p.toString()}`);
  },
  segments: (brandId?: string) =>
    request<SegmentsResponse>(`/insights/segments${brandId ? `?brand_id=${enc(brandId)}` : ""}`),
  cohorts: (brandId?: string) =>
    request<CohortsResponse>(`/insights/cohorts${brandId ? `?brand_id=${enc(brandId)}` : ""}`),
  brandSignals: () => request<BrandSignalsResponse>("/growth/brand-signals"),
  channels: () => request<ChannelsResponse>("/channels"),
  requestChannel: (key: string, body: ChannelRequestBody) =>
    request<{ channel_key: string; requested_at: string }>(`/channels/${enc(key)}/requests`, { method: "POST", body }),
  growthCalendar: () => request<CalendarResponse>("/growth/calendar"),
  growthSignals: () => request<GrowthSignal[]>("/growth/signals"),
  refreshSignals: () => request<GrowthSignal[]>("/growth/signals/refresh", { method: "POST" }),
  proposeCampaign: (signalId: string) =>
    request<Campaign>(`/growth/signals/${enc(signalId)}/campaign`, { method: "POST", body: {} }),
  campaign: (id: string) => request<Campaign>(`/growth/campaigns/${enc(id)}`),
  decideCampaign: (id: string, decision: "approved" | "rejected") =>
    request<Campaign>(`/growth/campaigns/${enc(id)}/approve`, { method: "POST", body: { decision } }),
  channelMix: () => request<ChannelMix>("/growth/channel-mix"),
  enterSpend: (body: { channel: string; amount_paise: number; period_start: string; period_end: string; idempotency_key: string }) =>
    request<ManualSpend>("/growth/spend", { method: "POST", body }),
  campaignRoi: (id: string) => request<RoiReport>(`/growth/campaigns/${enc(id)}/roi`),
  campaignVerdict: (id: string) => request<Campaign>(`/growth/campaigns/${enc(id)}/verdict`, { method: "POST" }),
  /** Who decided; 404 while nobody has. */
  decision: (proposalId: string) => request<DecidedBy & { case_id: string }>(`/approvals/${enc(proposalId)}/decision`),
  alternatives: (proposalId: string) => request<Alternatives>(`/approvals/${enc(proposalId)}/alternatives`),
  switchRemedy: (proposalId: string, body: { action: string; amount_paise: number; approve: boolean; note: string; self_approve_reason?: string }) =>
    request<SwitchResponse>(`/approvals/${enc(proposalId)}/switch`, { method: "POST", body }),
  askSuggestion: (proposalId: string) => request<AskSuggestion>(`/approvals/${enc(proposalId)}/ask-customer`),
  askCustomer: (proposalId: string, options: { action: string; amount_paise: number }[]) =>
    request<AskResult>(`/approvals/${enc(proposalId)}/ask-customer`, { method: "POST", body: { options } }),
  caseOffer: (id: string) => request<CustomerOffer>(`/cases/${enc(id)}/offer`),
  chooseOffer: (id: string, option: string) =>
    request<CustomerOffer>(`/cases/${enc(id)}/offer-choice`, { method: "PUT", body: { option } }),
  decide: (proposalId: string, decision: "approved" | "rejected", note: string | null) =>
    request<DecisionResponse>(`/approvals/${enc(proposalId)}/decision`, {
      method: "POST",
      body: { decision, note },
    }),
};
