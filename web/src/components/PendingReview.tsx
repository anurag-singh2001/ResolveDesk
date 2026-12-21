import type { StaffReview } from "../api/types";
import { humanize } from "../lib/format";
import { formatPaise } from "../lib/money";

export function PendingReview({ review, action, amount }: {
  review: StaffReview;
  action: string | null;
  amount: number | null;
}) {
  return (
    <div className="space-y-1 text-sm text-foreground">
      <h2 className="font-semibold">
        {review.customer_chose ? "Customer chose" : "Pending proposal"} · {humanize(action ?? "remedy")} {formatPaise(amount)}
      </h2>
      {review.owner_name && <p>Assigned to {review.owner_name}</p>}
      {review.proposed_by_me ? (
        <p>{review.customer_chose ? "You offered these options." : "You proposed this remedy."} Another authorized team member must approve it. No payment has been made for this proposal.</p>
      ) : (
        <p>Review the order and policy checks before deciding. Approval is still pending.</p>
      )}
    </div>
  );
}
