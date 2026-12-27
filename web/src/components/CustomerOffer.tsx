import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import type { CustomerOffer as Offer } from "../api/types";
import { RemedyChoice } from "./RemedyChoice";
import { useAction } from "../lib/useAction";
import { useApi, useReloadWhen } from "../lib/useApi";
import { useFocusAfterRetry, useFocusWhenLost } from "../lib/useFocusWhenLost";
import { busyWords } from "./ActionNote";
import { Alert, Button, Card, ErrorState } from "./ui";

/**
 * Case page, customer only (S8.10): a team member asked the customer to choose between two
 * options. All text, amounts and timing come from the server in the case language; the pick is an
 * option code the server re-checks, and it promises nothing: a team member reviews it.
 */
export function CustomerOffer({ caseId, version = "", onHold, onChanged }: {
  caseId: string;
  /** Changes when the case does; the question is then read again. */
  version?: string;
  /** `true` from Send on: keep this panel even if the case moves on, so the outcome is shown. */
  onHold?: (hold: boolean) => void;
  onChanged?: () => void;
}) {
  const loaded = useApi(() => api.caseOffer(caseId), [caseId]);
  const { reload } = loaded;
  useReloadWhen(version, reload);
  const box = useRef<HTMLDivElement>(null);
  useFocusAfterRetry(box, loaded.error);
  const [value, setValue] = useState("");
  const sending = useAction<[string], Offer>({
    run: (code) => api.chooseOffer(caseId, code),
    // Closed means it was answered or ran out; the server's own words then say which.
    check: async () => {
      const now = await api.caseOffer(caseId);
      return now.state === "open" ? { outcome: "not_done" } : { outcome: "done", result: now };
    },
    guarded: true, // one answer per offer
  });
  const { status } = sending;
  const changed = useRef(onChanged);
  changed.current = onChanged;
  useEffect(() => {
    if (status === "succeeded") changed.current?.();
    if (status === "succeeded" || status === "refused") void reload();
  }, [status, reload]);

  const own = sending.result && loaded.data?.state === "open" ? sending.result : undefined;
  const offer = own ?? loaded.data;
  const shut = offer !== undefined && offer.state !== "open";
  useFocusWhenLost(box, shut && (status === "succeeded" || status === "refused")); // not on arrival

  if (loaded.error != null) {
    if (loaded.error instanceof ApiError && loaded.error.status === 404) return null;
    return <ErrorState error={loaded.error} title="We couldn't load a question about your case." onRetry={reload} />;
  }
  const unknown = status === "unknown";
  const note = status === "sending" ? null : sending.message;
  if (!offer) return null;
  if (shut) {
    if (offer.state === "none" && !note) return null;
    return (
      <div ref={box} tabIndex={-1}>
        <Card className="space-y-3 p-4">
          {offer.status_text && <p className="text-sm text-foreground">{offer.status_text}</p>}
          {status === "refused" && note && <Alert>{note}</Alert>}
        </Card>
      </div>
    );
  }

  return (
    <div ref={box} tabIndex={-1}>
    <Card className="space-y-3 p-4">
      <h2 className="font-montserrat text-sm font-semibold text-foreground">{offer.heading}</h2>
      <p className="text-sm text-foreground">{offer.intro}</p>
      <RemedyChoice options={offer.options} value={value} onChange={setValue} disabled={sending.busy || unknown} />
      <p className="text-xs text-muted-foreground">{offer.expires_note}</p>
      {note && <Alert tone={status === "refused" ? "danger" : "warning"}>{note}</Alert>}
      <Button type="button" variant="soft" loading={sending.busy} busyLabel={busyWords(status)} disabled={!value}
        onClick={() => {
          if (unknown) return void sending.recheck();
          sending.reset();
          onHold?.(true);
          void sending.start(value);
        }}>
        {unknown ? "Check again" : "Send my choice"}
      </Button>
    </Card>
    </div>
  );
}
