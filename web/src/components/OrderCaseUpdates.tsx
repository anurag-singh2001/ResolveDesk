import { Link } from "react-router-dom";
import { customerUpdateLabel, hasRemedyStatus } from "../lib/customerUpdateLabel";
import { formatDateTime } from "../lib/format";
import { formatPaise } from "../lib/money";
import { useCustomerUpdates } from "./CustomerUpdates";
import { Badge } from "./ui";

export function OrderUpdatesNotice() {
  const { loading, error, reload } = useCustomerUpdates();
  if (error) return (
    <p className="mb-4 text-sm text-muted-foreground">
      Case updates unavailable. <button className="underline" onClick={() => void reload()}>Retry updates</button>
    </p>
  );
  return loading ? <p className="mb-4 text-sm text-muted-foreground">Checking case updates…</p> : null;
}

export function OrderCaseUpdates({ orderId, detail = false }: { orderId: string; detail?: boolean }) {
  const { updates, error } = useCustomerUpdates();
  const cases = updates.filter((u) => u.transaction_id === orderId);
  if (error || !cases.length) return null;
  return (
    <ul aria-label="Case updates" className={detail ? "card-chai mb-5 divide-y divide-border" : "divide-y divide-border border-t border-border"}>
      {cases.map((u) => (
        <li key={u.case_id}>
          <Link to={`/cases/${u.case_id}`} className="block space-y-2 px-4 py-3 text-sm hover:bg-muted/40">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={u.awaiting_choice ? "warning" : u.stage === "confirmed" ? "success" : "neutral"}
                className="max-w-full !whitespace-normal">
                {customerUpdateLabel(u)}
              </Badge>
              {hasRemedyStatus(u) && u.action === "refund" && u.amount_paise != null && (
                <span className="font-mono tabular-nums">{formatPaise(u.amount_paise)}</span>
              )}
            </div>
            {detail && <p className="text-foreground">{u.message}</p>}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <time dateTime={u.updated_at} className="text-muted-foreground">{formatDateTime(u.updated_at)}</time>
              <span className="font-medium underline underline-offset-2">View case →</span>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}
