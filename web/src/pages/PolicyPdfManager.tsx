import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api/endpoints";
import { ApiError, UnknownOutcomeError, errorMessage } from "../api/client";
import type { ManagedPolicyDoc } from "../api/types";
import { busyWords } from "../components/ActionNote";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { Alert, Badge, Button, Card, EmptyState, Loading } from "../components/ui";
import { arrived } from "../lib/arrived";
import { newKey } from "../lib/newKey";
import { useAction } from "../lib/useAction";
import { useFocusWhenLost } from "../lib/useFocusWhenLost";
import { useApi } from "../lib/useApi";
import { categoryLabel } from "../lib/format";
import { PolicyPdfReview } from "./PolicyPdfReview";
import { isRetired, PdfDeadlines, PolicyPdfRetention } from "./PolicyPdfRetention";

const today = new Date().toISOString().slice(0, 10);

/** The server's own words for a definite "nothing was saved" (app/api/routes_policies.py). */
const INDEXING_FAILED = /^PDF indexing failed\. No draft was saved\./;

/** Sends the upload. The server's 503 for "indexing failed" is a definite answer, not a lost one. */
async function upload(form: FormData): Promise<ManagedPolicyDoc> {
  try {
    return await api.uploadPolicyPdf(form);
  } catch (err) {
    if (err instanceof UnknownOutcomeError && typeof err.serverDetail === "string" && INDEXING_FAILED.test(err.serverDetail)) {
      throw new ApiError(422, "PDF indexing is unavailable. Ask an operator to check the local model before retrying.");
    }
    throw err;
  }
}

export function PolicyPdfManager({ onStatusChange }: { onStatusChange: () => Promise<void> }) {
  // After a failed re-read, statuses, holds and deadlines may have changed: hide them, as on a first failure.
  const { data, error: loadError, refreshError, loading, reload } = useApi(() => api.managedPolicies(), []);
  const error = loadError ?? refreshError;
  const retention = useApi(() => api.pdfRetention(), []);
  const preview = retention.error || retention.refreshError ? undefined : retention.data;
  const deadlines = new Map(preview?.documents.map((item) => [item.doc_key, item]));
  const { data: scopes, error: scopesError } = useApi(() => api.policyScopes(), []);
  const categories = useApi(() => api.categories(), []);
  const rules = categories.data?.categories ?? [];
  const [topic, setTopic] = useState("");
  const selectedRule = rules.find((rule) => topic.trim() === `case_${rule}`);
  const [working, setWorking] = useState(false);
  // One key until the server has answered, so sending the form again cannot make a second draft.
  const key = useRef(newKey());
  const form = useRef<HTMLFormElement>(null);
  const sending = useAction<[FormData], ManagedPolicyDoc>({
    run: upload,
    check: (sent) => arrived(api.sentPolicyUpload(String(sent.get("idempotency_key")))),
    guarded: true,
  });
  const revoking = useAction<[ManagedPolicyDoc], ManagedPolicyDoc>({
    run: async (doc) => {
      await api.revokePolicy(doc.doc_key);
      return doc;
    },
    check: async (doc) => {
      const now = (await api.managedPolicies()).find((d) => d.doc_key === doc.doc_key);
      return now?.status === "revoked" ? { outcome: "done", result: doc } : { outcome: "not_done" };
    },
    guarded: true, // a withdrawn document stays withdrawn
  });
  const [confirming, setConfirming] = useState<string | null>(null);
  // Stays open and busy until the lists agree, so withdrawn text is never beside "revoked".
  const finishing = confirming !== null && (revoking.status === "succeeded" || revoking.status === "refused");
  const [revokeNote, setRevokeNote] = useState<{ key: string; tone: "success" | "danger" | "warning"; text: string } | null>(null);
  const revokeBox = useRef<HTMLDivElement>(null);
  useFocusWhenLost(revokeBox, revokeNote !== null);
  const uploadUnknown = sending.status === "unknown";
  const revokeUnknown = revoking.status === "unknown";
  const busy = working || sending.busy || revoking.busy || finishing || uploadUnknown || revokeUnknown;
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [retentionError, setRetentionError] = useState<string | null>(null);
  const uploadedPdfs = data?.filter((doc) => doc.source_type === "pdf") ?? [];

  async function updateRetention(save?: () => Promise<unknown>) {
    if (busy || reviewId) return;
    setWorking(true);
    setRetentionError(null);
    try {
      await save?.();
    } catch (err) {
      setRetentionError(err instanceof ApiError && err.status === 409
        ? "This record changed since the preview loaded. Review the latest hold and deadlines before trying again."
        : errorMessage(err));
    } finally {
      await refresh();
      setWorking(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (reviewId || busy) return;
    const formEl = event.currentTarget;
    const values = new FormData(formEl);
    const fileInput = formEl.elements.namedItem("file");
    const file = fileInput instanceof HTMLInputElement ? fileInput.files?.[0] : undefined;
    if (!file || !file.size) {
      setProblem("Choose a PDF file to upload.");
      return;
    }
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setProblem("Choose a PDF file.");
      return;
    }
    const scope = String(values.get("scope"));
    const scopeSlug = String(values.get("scope_slug") ?? "").trim();
    if (scope !== "org" && !scopeSlug) {
      setProblem("Enter the brand or location slug for this document’s scope.");
      return;
    }
    const payload = new FormData();
    payload.append("file", file);
    for (const key of ["title", "topic", "version", "effective_from", "effective_to", "scope"]) {
      const value = String(values.get(key) ?? "").trim();
      if (value) payload.append(key, value);
    }
    if (scope !== "org") payload.append("scope_slug", scopeSlug);

    payload.append("idempotency_key", key.current);
    setProblem(null);
    setMessage(null);
    sending.reset();
    void sending.start(payload);
  }

  const uploaded = sending.status === "succeeded" ? sending.result : undefined;
  const clash = sending.status === "refused" && sending.error instanceof ApiError && sending.error.status === 409;
  const { reload: reloadRetention } = retention;
  useEffect(() => {
    if (!uploaded && !clash) return;
    key.current = newKey();
    if (uploaded) {
      form.current?.reset();
      setTopic("");
      const pages = uploaded.page_count === 1 ? "1 page" : `${uploaded.page_count} pages`;
      const chunks = uploaded.chunk_count === 1 ? "1 chunk" : `${uploaded.chunk_count} chunks`;
      setMessage(`Indexed ${pages} in ${chunks}. ${uploaded.status === "draft"
        ? "This draft is not searchable. Review the original before publishing."
        : `It is already ${uploaded.status}. Check it in the list below.`}`);
    }
    void reload();
    void reloadRetention();
  }, [uploaded, clash, reload, reloadRetention]);

  const revoked = revoking.status === "succeeded" ? revoking.result : undefined;
  const asked = useRef<{ doc: ManagedPolicyDoc | null; message: string | null }>({ doc: null, message: null });
  asked.current.message = revoking.message;
  const latestRefresh = useRef(refresh);
  latestRefresh.current = refresh;
  useEffect(() => {
    const { doc, message: words } = asked.current;
    if (!doc || !["succeeded", "refused", "unknown", "idle"].includes(revoking.status)) return;
    const show = () => {
      setConfirming(null);
      if (revoked) setRevokeNote({ key: doc.doc_key, tone: "success", text: `${doc.title} has been revoked.` });
      else if (words) setRevokeNote({ key: doc.doc_key, tone: revoking.status === "refused" ? "danger" : "warning", text: words });
    };
    if (revoked || revoking.status === "refused") void latestRefresh.current().then(show);
    else show();
  }, [revoked, revoking.status]);

  const uploadProblem = sending.status === "sending" ? null
    : clash ? "An earlier upload from this form was already saved with other details. Check the list below. Upload again only if this is a separate document."
    : sending.message;
  const noteInList = !error && uploadedPdfs.some((d) => d.doc_key === revokeNote?.key && !deadlines.get(d.doc_key)?.purged_at);
  const revokeAnswer = revokeNote && (
    <div ref={revokeBox} tabIndex={-1}>
      <Alert tone={revokeNote.tone}>
        <p>{revokeNote.text}</p>
        {(revokeUnknown || revoking.status === "checking") && (
          <Button type="button" variant="outline" className="mt-2" loading={revoking.busy} busyLabel={busyWords(revoking.status)}
            onClick={() => void revoking.recheck()}>Check again</Button>
        )}
      </Alert>
    </div>
  );

  async function refresh() {
    await Promise.all([reload(), retention.reload(), onStatusChange()]);
  }

  function revoke(doc: ManagedPolicyDoc) {
    asked.current.doc = doc;
    setRevokeNote(null);
    setProblem(null);
    setMessage(null);
    revoking.reset();
    void revoking.start(doc);
  }

  return (
    <section aria-labelledby="pdf-policy-manager-title" className="my-8 space-y-4" data-testid="pdf-policy-manager">
      <div>
        <h2 id="pdf-policy-manager-title" className="font-montserrat text-lg font-semibold text-foreground">Business PDF policies</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Upload policy, SOP and catalogue PDFs for authorized staff. Only a reviewed policy linked to a case rule can show an approved passage on a customer’s own case. The full PDF stays private.
        </p>
      </div>
      {message && <Alert tone="success">{message}</Alert>}
      {problem && <Alert>{problem}</Alert>}
      {!noteInList && revokeAnswer}
      <Card className="p-5 sm:p-6">
        <form ref={form} className="grid gap-4 sm:grid-cols-2" onSubmit={submit}>
          <label className="text-sm font-medium text-foreground sm:col-span-2">
            PDF file
            <input required name="file" type="file" accept="application/pdf,.pdf" className="mt-1.5 block w-full rounded-md border border-border p-2 text-sm" />
            <span className="mt-1 block text-xs font-normal text-muted-foreground">Up to 10 MB and 100 pages. Every page needs selectable text. Check images and tables against the original.</span>
          </label>
          <label className="text-sm font-medium text-foreground sm:col-span-2">
            Document title
            <input required name="title" maxLength={160} className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal" />
          </label>
          <label className="min-w-0 text-sm font-medium text-foreground">
            Case rule (optional)
            <select className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal"
              value={selectedRule ?? ""} disabled={!rules.length}
              aria-describedby="case-rule-help"
              onChange={(event) => setTopic(event.target.value ? `case_${event.target.value}` : "")}>
              <option value="">Custom topic</option>
              {rules.map((rule) => <option key={rule} value={rule}>{categoryLabel(rule)}</option>)}
            </select>
          </label>
          <label className="text-sm font-medium text-foreground">
            Topic key
            <input required name="topic" maxLength={80} placeholder="late_delivery" aria-describedby="case-rule-help"
              value={topic} onChange={(event) => setTopic(event.target.value)}
              className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal" />
          </label>
          <p id="case-rule-help" className="-mt-2 text-xs leading-relaxed text-muted-foreground sm:col-span-2">
            {categories.error ? "Case rules could not be loaded. Refresh to choose one. " : ""}
            Choose a rule to fill the exact topic key, such as <code>case_late_delivery</code>. Select Policy during review.
            Use one applicable policy per rule. For staff reference only, use a custom topic without the <code>case_</code> prefix.
          </p>
          <label className="text-sm font-medium text-foreground">
            Version
            <input required name="version" type="number" min="1" step="1" defaultValue="1" className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal" />
          </label>
          <label className="text-sm font-medium text-foreground">
            Applies from
            <input required name="effective_from" type="date" defaultValue={today} className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal focus-within:border-ring focus-within:ring-1 focus-within:ring-ring" />
          </label>
          <label className="text-sm font-medium text-foreground">
            Applies until (optional)
            <input name="effective_to" type="date" className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal focus-within:border-ring focus-within:ring-1 focus-within:ring-ring" />
          </label>
          <ScopeSelector scopes={scopes} scopesError={!!scopesError} />
          <div className="sm:col-span-2">
            {/* Not a submit while unknown: checking must not depend on the fields being valid. */}
            <Button type={uploadUnknown ? "button" : "submit"} loading={sending.busy} busyLabel={busyWords(sending.status)} disabled={!!reviewId || (busy && !uploadUnknown)}
              onClick={uploadUnknown ? () => void sending.recheck() : undefined}>
              {uploadUnknown ? "Check again" : "Upload PDF for review"}
            </Button>
            {uploadProblem && (
              <div className="mt-3">
                <Alert tone={sending.status === "refused" ? "danger" : "warning"}>{uploadProblem}</Alert>
              </div>
            )}
          </div>
        </form>
      </Card>
      <PolicyPdfRetention preview={preview} loading={retention.loading} disabled={busy || !!reviewId}
        onReload={() => void updateRetention()}
        onSave={(days) => void updateRetention(() => api.savePdfRetention(days))} />
      {retentionError && <Alert>Could not update retention. {retentionError}</Alert>}
      <div>
        <h3 className="font-montserrat text-base font-semibold text-foreground">Uploaded documents</h3>
        {loading ? <Loading label="Loading uploaded policies…" /> : error ? (
          <Alert>Could not load uploaded documents: {errorMessage(error)}</Alert>
        ) : !uploadedPdfs.length ? (
          <EmptyState title="No business PDFs uploaded yet" />
        ) : (
          <div className="mt-3 space-y-3">
            {uploadedPdfs.map((doc) => {
              const entry = deadlines.get(doc.doc_key);
              const item = entry?.version === doc.version ? entry : undefined;
              if (item?.purged_at) return null;
              const retired = preview && item && isRetired(item, preview.as_of);
              return (
              <Card key={doc.doc_key} className="p-4 sm:p-5">
                {reviewId === doc.doc_key ? (
                  <PolicyPdfReview
                    docKey={doc.doc_key}
                    replacements={uploadedPdfs.filter((old) => {
                      const state = deadlines.get(old.doc_key);
                      return old.status === "published" && !!old.scope_key && old.scope_key === doc.scope_key && old.topic === doc.topic
                        && old.version < doc.version && state?.version === old.version
                        && preview && !isRetired(state, preview.as_of);
                    })}
                    caseRules={rules}
                    onCancel={() => setReviewId(null)}
                    onRefresh={async (published) => {
                      await refresh();
                      setReviewId(null);
                      if (published) setMessage(`Publication recorded for ${published.title}. Check the current status below.`);
                    }}
                  />
                ) : (
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0 [overflow-wrap:anywhere]">
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="font-medium text-foreground">{doc.title}</h4>
                        <Badge tone={retired || doc.status === "revoked" ? "muted" : doc.status === "published" ? "success" : "warning"}>
                          {retired && doc.status !== "revoked" ? "Retired" : doc.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {doc.topic} · v{doc.version} · {doc.scope === "org" ? "Whole business" : doc.scope} · {doc.page_count ?? "—"} {doc.page_count === 1 ? "page" : "pages"} · {doc.chunk_count} {doc.chunk_count === 1 ? "chunk" : "chunks"} · from {doc.in_force_from}{doc.in_force_to ? ` to ${doc.in_force_to}` : ""}
                      </p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {!retired && doc.status === "draft" && (doc.reviewable ? "Private draft for HQ review." : "This draft cannot be verified. Revoke it and upload the original again.")}
                        {!retired && doc.status === "published" && (doc.has_public_passage ? "Staff access · One passage approved." : "Staff only.")}
                        {doc.status === "revoked" && "Withdrawn from staff browsing."}
                        {doc.reviewed_at && ` Reviewed ${doc.reviewed_at.slice(0, 10)} · ${doc.category === "sop" ? "SOP" : doc.category}`}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      {item && !retired && doc.status === "draft" && doc.reviewable && (
                        <Button type="button" variant="soft" disabled={busy || !!reviewId} onClick={() => {
                          setMessage(null);
                          setProblem(null);
                          setReviewId(doc.doc_key);
                        }}>Review draft</Button>
                      )}
                      {!retired && doc.status !== "revoked" && (
                        <Button type="button" variant="danger" disabled={busy || !!reviewId || confirming !== null} onClick={() => setConfirming(doc.doc_key)}>Revoke</Button>
                      )}
                    </div>
                  </div>
                )}
                {noteInList && revokeNote?.key === doc.doc_key && <div className="mt-4">{revokeAnswer}</div>}
                {confirming === doc.doc_key && (
                  <div className="mt-4">
                    <ConfirmPanel title={`Revoke ${doc.title}?`} confirmLabel="Revoke document" confirmVariant="danger"
                      busy={revoking.busy || finishing} busyLabel={busyWords(revoking.status)} returnFocusRef={revokeBox}
                      onCancel={() => setConfirming(null)} onConfirm={() => revoke(doc)}>
                      {doc.status === "published" ? "Staff can no longer read it, and it is not used for new cases." : "This draft can no longer be reviewed or published."} This can't be undone: you would have to upload it again.
                    </ConfirmPanel>
                  </div>
                )}
                {item && preview && reviewId !== doc.doc_key && (
                  <PdfDeadlines key={item.updated_at} item={item} asOf={preview.as_of} disabled={busy || !!reviewId || !item.updated_at}
                    onSave={(hold) => void updateRetention(() => api.savePdfHold(item.doc_key, hold, item.updated_at))} />
                )}
              </Card>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}

function ScopeSelector({
  scopes,
  scopesError,
}: {
  scopes: { brands: Array<{ slug: string; name: string }>; locations: Array<{ slug: string; name: string }> } | undefined;
  scopesError: boolean;
}) {
  const [scope, setScope] = useState("org");
  const options = scope === "brand" ? scopes?.brands ?? [] : scope === "location" ? scopes?.locations ?? [] : [];
  return (
    <>
      <label className="text-sm font-medium text-foreground">
        Business scope
        <select name="scope" value={scope} onChange={(event) => setScope(event.target.value)} className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal">
          <option value="org">Whole business</option>
          <option value="brand">One brand</option>
          <option value="location">One location</option>
        </select>
      </label>
      {scope !== "org" && (
        <label className="text-sm font-medium text-foreground">
          {scope === "brand" ? "Brand" : "Location"}
          <select required name="scope_slug" disabled={!options.length} className="mt-1.5 block h-10 w-full rounded-md border border-border bg-background px-3 font-normal">
            <option value="">Choose {scope === "brand" ? "a brand" : "a location"}</option>
            {options.map((option) => <option key={option.slug} value={option.slug}>{option.name}</option>)}
          </select>
          {scopesError && <span className="mt-1 block text-xs font-normal text-red-700">Business scopes could not be loaded. Try refreshing before uploading.</span>}
          {!scopesError && !options.length && <span className="mt-1 block text-xs font-normal text-muted-foreground">No {scope} scopes are configured for this business.</span>}
        </label>
      )}
    </>
  );
}
