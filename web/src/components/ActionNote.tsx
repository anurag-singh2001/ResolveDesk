import type { ActionState } from "../lib/useAction";
import { Alert } from "./ui";

/** What is known about an action after it was sent, next to its button. `text` replaces the general
 * words. The button itself becomes "Check again" while the outcome is unknown, so focus stays put. */
export function ActionNote({ action, text }: { action: Pick<ActionState<never, unknown>, "status" | "message">; text?: string | null }) {
  const words = text ?? action.message;
  if (action.status === "sending" || action.status === "succeeded" || !words) return null;
  return <Alert tone={action.status === "refused" ? "danger" : "warning"}>{words}</Alert>;
}

export const busyWords = (status: string) => (status === "checking" ? "Checking…" : "Sending…");
