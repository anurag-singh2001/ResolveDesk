import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import { busyWords } from "../components/ActionNote";
import { Skeleton, SkeletonCard, SkeletonGroup } from "../components/states";
import { Alert, Button, Card, ErrorState, PageError, Field, PageHeader, inputClass, useInvalidFocus } from "../components/ui";
import { RemedyChoice } from "../components/RemedyChoice";
import { categoryLabel } from "../lib/format";
import { formatPaise } from "../lib/money";
import { arrived } from "../lib/arrived";
import { newKey } from "../lib/newKey";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";

const FREE_TEXT = "__free_text__";
const MAX_LEN = 2000;

type Report = Parameters<typeof api.createCase>[0];

export function ReportProblemPage() {
  const { orderId = "" } = useParams();
  const navigate = useNavigate();
  const order = useApi(() => api.order(orderId), [orderId]);
  const cats = useApi(() => api.categories(), []);
  const [category, setCategory] = useState("");
  const [message, setMessage] = useState("");
  const [remedy, setRemedy] = useState("");
  const [errors, setErrors] = useState<{ category?: string; message?: string; remedy?: string }>({});
  const { formRef, focusInvalid } = useInvalidFocus();
  // Options depend on the order and the category; the server computes amounts and timing.
  const asks = Boolean(category && category !== FREE_TEXT && orderId);
  const choices = useApi(() => (asks ? api.orderRemedyOptions(orderId, category) : Promise.resolve(null)), [orderId, category]);
  const options = choices.data?.choice_required ? choices.data.options : [];
  // Nothing is chosen for the customer: a preselected remedy would be sent as their own choice.
  useEffect(() => setRemedy(""), [choices.data]);

  // Kept until the server has answered, even if the words change: the first send may still land.
  const key = useRef(newKey());
  const sending = useAction<[Report], { case_id: string }>({
    run: async (report) => ({ case_id: (await api.createCase(report)).id }),
    check: (report) => arrived(api.customerSent(report.idempotency_key)),
    guarded: true,
  });
  const { status, result } = sending;
  const unknown = status === "unknown";
  const locked = sending.busy || unknown;
  const clash = status === "refused" && sending.error instanceof ApiError && sending.error.status === 409;
  const [earlier, setEarlier] = useState<string | null>(null);
  useEffect(() => {
    if (status === "succeeded" && result) navigate(`/cases/${result.case_id}`, { replace: true });
  }, [status, result, navigate]);
  useEffect(() => {
    if (!clash) return;
    let live = true;
    const used = key.current;
    key.current = newKey();
    api.customerSent(used).then((sent) => live && setEarlier(sent.case_id)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [clash]);

  if (order.loading || cats.loading) {
    return (
      <SkeletonGroup label="Loading the form…">
        <Skeleton className="mb-4 h-5 w-32" />
        <Skeleton className="h-9 w-64" />
        <Skeleton className="mb-6 mt-2 h-6 w-48" />
        <SkeletonCard lines={4} className="h-[26rem] max-w-2xl" />
      </SkeletonGroup>
    );
  }
  if (order.error || !order.data) return <PageError error={order.error} what="this order" onRetry={order.reload} />;
  if (cats.error || !cats.data) return <PageError error={cats.error} what="the form" onRetry={cats.reload} />;
  const o = order.data;
  const { categories, free_text } = cats.data;

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (sending.busy) return;
    if (unknown) {
      void sending.recheck();
      return;
    }
    const wrong = {
      category: category ? undefined : "Choose what went wrong.",
      message: message.trim() ? undefined : "Tell us what happened.",
      remedy: options.length > 1 && !remedy ? "Choose how you would like this settled." : undefined,
    };
    setErrors(wrong);
    // The choices sit between the two fields, so go to the first problem in reading order.
    if (wrong.remedy && !wrong.category) {
      formRef.current?.querySelector<HTMLInputElement>('input[name="remedy_choice"]')?.focus();
      return;
    }
    if (wrong.category || wrong.message) return focusInvalid();
    sending.reset();
    setEarlier(null);
    void sending.start({
      transaction_id: o.id,
      category: category === FREE_TEXT ? null : category,
      message: message.trim(),
      remedy_choice: options.length > 1 ? remedy : null,
      idempotency_key: key.current,
    });
  }

  const problem = clash
    ? "Your earlier report from this form was already sent, with different details. Send this one only if you want to add it."
    : status === "sending" ? null : sending.message;

  return (
    <>
      <Link to={`/orders/${o.id}`} className="mb-4 inline-flex text-sm text-muted-foreground transition-colors duration-200 hover:text-foreground">
        ← Order {o.external_ref}
      </Link>
      <PageHeader title="Report a problem" subtitle={`Order ${o.external_ref} · ${formatPaise(o.total_paise)}`} />
      <Card className="max-w-2xl p-5 sm:p-6">
        <form ref={formRef} onSubmit={onSubmit} className="space-y-5" noValidate aria-label="Report a problem">
          <Field label="What went wrong?" htmlFor="category" error={errors.category}>
            <select id="category" className={inputClass} value={category} disabled={locked}
              onChange={(e) => {
                setCategory(e.target.value);
                setErrors((was) => ({ ...was, category: undefined }));
              }}>
              <option value="">Choose one</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {categoryLabel(c)}
                </option>
              ))}
              {free_text && <option value={FREE_TEXT}>Not sure, just describe it</option>}
            </select>
          </Field>
          {choices.error != null && (
            <ErrorState error={choices.error} title="We couldn't load your choices for this problem. You can still send the report." onRetry={choices.reload} />
          )}
          <RemedyChoice options={options} value={remedy} disabled={locked} error={errors.remedy}
            onChange={(code) => {
              setRemedy(code);
              setErrors((was) => ({ ...was, remedy: undefined }));
            }} />
          <Field label="Tell us what happened" htmlFor="message" error={errors.message} hint={`${message.length}/${MAX_LEN}`}>
            <textarea
              id="message"
              rows={5}
              maxLength={MAX_LEN}
              className={inputClass}
              value={message}
              readOnly={locked}
              onChange={(e) => {
                setMessage(e.target.value);
                setErrors((was) => ({ ...was, message: undefined }));
              }}
              placeholder="For example: the order arrived 40 minutes late and the fries were missing."
            />
          </Field>
          <p className="text-xs text-muted-foreground">
            We check your report against the order's records. A refund is always approved by a person, and we
            only tell you it's done once the payment is confirmed.
          </p>
          {problem && (
            <Alert tone={status === "refused" ? "danger" : "warning"}>
              <p>{problem}</p>
              {earlier && (
                <Link to={`/cases/${earlier}`} className="mt-2 inline-flex min-h-6 items-center font-medium underline underline-offset-2 hover:text-brand">
                  Open the earlier report
                </Link>
              )}
            </Alert>
          )}
          <div className="flex justify-end gap-2">
            <Link to={`/orders/${o.id}`} className="inline-flex h-8 items-center rounded-md px-2.5 text-sm font-medium text-muted-foreground transition-colors duration-200 hover:bg-muted hover:text-foreground">
              Cancel
            </Link>
            <Button type="submit" disabled={choices.loading && !unknown} loading={sending.busy} busyLabel={busyWords(status)}>
              {unknown ? "Check again" : "Submit report"}
            </Button>
          </div>
        </form>
      </Card>
    </>
  );
}
