import { useRef, useState } from "react";
import { ApiError, errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { ManagedPolicyDoc, PolicyPublication } from "../api/types";
import { Alert, Badge, Button, Loading } from "../components/ui";
import { useApi } from "../lib/useApi";
import { categoryLabel } from "../lib/format";

type Props = {
  docKey: string;
  replacements: ManagedPolicyDoc[];
  caseRules: string[];
  onCancel: () => void;
  onRefresh: (published?: ManagedPolicyDoc) => Promise<void>;
};

const field = "mt-1.5 block w-full rounded-md border border-border bg-background px-3 py-2 font-normal";
const titleHint = "Use 2–100 characters with at least one letter. Use letters, digits, spaces, apostrophes, dashes, commas, parentheses or &. Leave out links and filenames.";

function passageError(text: string, excerpt: string) {
  if (Array.from(excerpt).length > 1200) return "Shorten the passage to 1,200 characters or fewer.";
  const start = text.indexOf(excerpt);
  if (start < 0) return "Copy the exact wording from this page, including line breaks.";
  if (text.lastIndexOf(excerpt) !== start) return "This wording appears more than once. Select a longer passage.";
  return null;
}

export function PolicyPdfReview({ docKey, replacements, caseRules, onCancel, onRefresh }: Props) {
  const { data: doc, loading, error } = useApi(() => api.reviewPolicy(docKey), [docKey]);
  const [page, setPage] = useState(1);
  const source = useRef<HTMLTextAreaElement>(null);
  const [category, setCategory] = useState<PolicyPublication["category"] | "">("");
  const [confirmed, setConfirmed] = useState(false);
  const [replaces, setReplaces] = useState("");
  const [approvePassage, setApprovePassage] = useState(false);
  const [title, setTitle] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (loading) return <><Loading label="Opening draft…" /><Button variant="outline" onClick={onCancel}>Cancel</Button></>;
  if (stale || error || !doc || doc.doc_key !== docKey || doc.status !== "draft" || !doc.reviewable
    || !doc.review_token || !doc.content_hash || !doc.pages?.length || doc.pages.length !== doc.page_count
    || doc.pages.some((value) => !value.trim())) {
    return (
      <div className="space-y-3">
        <Alert>{error && !(error instanceof ApiError && error.status === 409)
          ? errorMessage(error)
          : "This review is no longer valid. Refresh the list and review the current draft before publishing."}</Alert>
        <Button variant="outline" onClick={() => void onRefresh()}>Refresh documents</Button>
      </div>
    );
  }

  const text = doc.pages[page - 1];
  const candidates = replacements.filter((old) => old.category === category && old.scope_key === doc.scope_key);
  const rule = caseRules.find((key) => doc.topic === `case_${key}`);
  const publicTitle = title.trim();
  const passage = excerpt.trim();
  const titleValid = /^[\p{L}\p{M}\p{Nd} '’&(),–—-]{2,100}$/u.test(publicTitle) && /\p{L}/u.test(publicTitle);
  const issue = passage ? passageError(text, passage) : null;
  const ready = confirmed && (!approvePassage || (titleValid && !!passage && !issue));

  function turnPage(next: number) {
    setPage(next);
    setExcerpt("");
    setProblem(null);
  }

  async function publish() {
    if (busy || !ready || !category || !doc) return;
    setBusy(true);
    setProblem(null);
    try {
      const published = await api.publishPolicy(docKey, {
        review_token: doc.review_token,
        category,
        confirmed_original: true,
        ...(approvePassage && { public_passage: { title: publicTitle, page, excerpt: passage } }),
      }, replaces);
      await onRefresh(published);
    } catch (err) {
      if (err instanceof ApiError && [403, 404, 409, 410, 412].includes(err.status)) setStale(true);
      else setProblem(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <fieldset disabled={busy} className="min-w-0 space-y-4 text-sm text-foreground">
      <legend className="sr-only">Review draft before publication</legend>
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-montserrat text-base font-semibold [overflow-wrap:anywhere]">{doc.title}</h4>
        <Badge tone="warning">Draft · v{doc.version}</Badge>
        <Button variant="quiet" className="ml-auto" onClick={onCancel}>Cancel review</Button>
      </div>
      <dl className="grid gap-3 rounded-lg bg-muted p-3 sm:grid-cols-3 [&_dd]:font-medium [&_dd]:[overflow-wrap:anywhere] [&_dt]:text-xs [&_dt]:text-muted-foreground">
        <div><dt>Scope</dt><dd>{doc.scope === "org" ? "Whole business" : doc.scope}</dd></div>
        <div><dt>Topic</dt><dd>{doc.topic}</dd></div>
        <div><dt>Effective dates</dt><dd>{doc.in_force_from} – {doc.in_force_to ?? "No end date"}</dd></div>
        <div className="sm:col-span-3"><dt>Content hash</dt><dd className="break-all font-mono text-xs">{doc.content_hash}</dd></div>
      </dl>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-2">
          <h5 className="font-semibold">Extracted text</h5>
          <div className="flex flex-wrap items-center justify-between gap-1">
            <Button variant="quiet" disabled={page === 1} onClick={() => turnPage(page - 1)}>Previous</Button>
            <select aria-label="Review page" className="rounded-md border border-border bg-background p-2" value={page} onChange={(event) => turnPage(Number(event.target.value))}>
              {doc.pages.map((_, i) => <option key={i} value={i + 1}>Page {i + 1} of {doc.pages.length}</option>)}
            </select>
            <Button variant="quiet" disabled={page === doc.pages.length} onClick={() => turnPage(page + 1)}>Next</Button>
          </div>
          <textarea key={page} readOnly ref={source} aria-label={`Extracted text on page ${page}`} value={text}
            className="block h-60 w-full resize-y rounded-lg border border-border bg-background p-3 leading-relaxed lg:h-96" />
          <p className="text-xs text-muted-foreground">Compare every page with your original PDF. Check image captions, tables and amounts carefully.</p>
        </div>
        <div className="min-w-0 space-y-4">
          <label className="block font-semibold">
            Document category
            <select className={field} value={category} onChange={(event) => {
              setCategory(event.target.value as typeof category);
              setReplaces("");
              setConfirmed(false);
            }}>
              <option value="">Choose a category</option>
              <option value="policy">Policy</option>
              <option value="sop">SOP</option>
              <option value="catalogue">Catalogue</option>
            </select>
          </label>
          <div className="space-y-3 rounded-lg border border-border p-3">
            <p className="font-semibold">Staff access</p>
            <p className="text-xs text-muted-foreground">Only staff within this scope can read the full PDF.</p>
            <p className="text-xs text-muted-foreground">
              {rule && category === "policy"
                ? `Case rule · ${categoryLabel(rule)}. An approved passage may appear on a customer’s own matching case.`
                : rule
                  ? "Choose Policy to apply this case rule. SOP and catalogue approvals are for future use only."
                  : "Only a Policy with a matching case rule can show an approved passage on a customer’s own case. Other approvals are for future use only."}
            </p>
            <label className="flex items-start gap-2 font-medium">
              <input type="checkbox" className="mt-1 shrink-0" checked={approvePassage} onChange={(event) => {
                setApprovePassage(event.target.checked);
                setTitle("");
                setExcerpt("");
                setProblem(null);
              }} />
              Approve one passage for customer use
            </label>
            {approvePassage && (
              <>
                <p className="text-xs text-muted-foreground">Only approve wording safe for a customer’s own case. Exclude internal instructions, contact details and private information.</p>
                <label className="block font-medium">
                  Public display title
                  <input className={field} value={title} aria-describedby="public-title-hint" aria-invalid={!!title && !titleValid} onChange={(event) => setTitle(event.target.value)} />
                </label>
                <p id="public-title-hint" className={title && !titleValid ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>{titleHint}</p>
                <label className="block font-medium">
                  Exact passage from page {page}
                  <textarea rows={4} value={excerpt} className={field} aria-invalid={!!issue} aria-describedby="passage-hint" onChange={(event) => setExcerpt(event.target.value)} />
                </label>
                <Button variant="outline" onClick={() => {
                  const selected = source.current;
                  if (!selected || selected.selectionStart === selected.selectionEnd) {
                    selected?.focus();
                    setProblem("Select words in the extracted text first, or paste them into the passage field.");
                    return;
                  }
                  setExcerpt(selected.value.slice(selected.selectionStart, selected.selectionEnd).trim());
                  setProblem(null);
                }}>Use selected text</Button>
                <p id="passage-hint" className="text-xs text-muted-foreground">Select or paste up to 1,200 characters that appear once on this page. Changing pages clears the passage.</p>
                {issue && <Alert>{issue}</Alert>}
              </>
            )}
          </div>
          {candidates.length > 0 && (
            <div className="space-y-2">
              <label className="block font-medium">
                Replace published PDF (optional)
                <select className={field} value={replaces} onChange={(event) => {
                  setReplaces(event.target.value);
                  setConfirmed(false);
                }}>
                  <option value="">No replacement</option>
                  {candidates.map((old) => (
                    <option key={old.doc_key} value={old.doc_key}>{old.title} · v{old.version} · {old.doc_key}</option>
                  ))}
                </select>
              </label>
              {replaces && <Alert tone="warning">Publishing retires the selected version immediately. The new version must already be in force.</Alert>}
            </div>
          )}
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1 shrink-0" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
            I compared every page with the original PDF and verified this version, scope and effective dates.
          </label>
          {problem && <Alert>{problem}</Alert>}
          <Button className="h-auto min-h-10 w-full py-2" loading={busy} disabled={!ready || !category} onClick={() => void publish()}>
            {approvePassage ? "Publish and approve passage" : "Publish for staff"}
          </Button>
        </div>
      </div>
    </fieldset>
  );
}
