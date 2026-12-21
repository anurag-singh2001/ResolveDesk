import type { CustomerUpdate } from "../api/types";
import { humanize } from "./format";
import { stageMeta } from "./stages";

/** An open offer has multiple options. Escalations may need a new remedy. */
export function hasRemedyStatus(update: CustomerUpdate): boolean {
  return !update.awaiting_choice && !!update.action &&
    ["awaiting_approval", "processing", "confirmed", "declined"].includes(update.stage);
}

export function customerUpdateLabel(update: CustomerUpdate): string {
  if (update.awaiting_choice) return "Choose an option";
  const label = stageMeta(update.stage).label;
  if (hasRemedyStatus(update)) {
    return `${humanize(update.action)} ${label.toLowerCase()}`;
  }
  return label;
}
