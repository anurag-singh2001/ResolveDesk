import { ApiError, UnknownOutcomeError, errorMessage } from "../api/client";
import type { LabRun } from "./types";

/** What one paid run asks for. */
export interface RunRequest {
  tenant: string;
  ids: string[];
  pipeline: string;
}

/** A run request that has not been answered. The server starts one run per `key`, however often it
 * is sent. `before` is the run the server showed just before it was sent. */
export interface SentRun extends RunRequest {
  key: string;
  before: string;
  /** An earlier send of this same request got no answer, so a refusal of this one proves nothing. */
  resent?: boolean;
  /** The person hid the message about it. The key is still kept. */
  hidden?: boolean;
}

export const sameChoices = (a: RunRequest, b: RunRequest) =>
  a.tenant === b.tenant && a.pipeline === b.pipeline && a.ids.length === b.ids.length && a.ids.every((id) => b.ids.includes(id));

/** What the server's one run says about a request we got no answer for. */
export function whatHappened(now: LabRun, sent: SentRun): "started" | "not_seen" | "unclear" {
  if (now.run_id !== "" && now.request_key === sent.key) return "started";
  // Otherwise another run took its place, or the server restarted and shows none.
  return now.run_id === sent.before ? "not_seen" : "unclear";
}

/** An open scenario. `saved` is the text it was opened with or last saved as. */
export interface Draft {
  tenant: string;
  /** "" for a new scenario. */
  id: string;
  name: string;
  text: string;
  saved: string;
}

// In this tab only, so that leaving the page, a refresh or signing in again loses neither.
const DRAFT_KEY = "resolvedesk.platform.lab-draft";
const SENT_KEY = "resolvedesk.platform.lab-unanswered";

function readKey<T>(key: string, ok: (v: Partial<T>) => boolean): T | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null") as Partial<T> | null;
    return value && typeof value === "object" && ok(value) ? (value as T) : null;
  } catch {
    return null;
  }
}

function writeKey(key: string, value: unknown) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Storage blocked: it lasts as long as the page. */
  }
}

const texts = (...values: unknown[]) => values.every((v) => typeof v === "string");

export const readDraft = () => readKey<Draft>(DRAFT_KEY, (d) => texts(d.tenant, d.id, d.name, d.text, d.saved));
export const writeDraft = (draft: Draft | null) => writeKey(DRAFT_KEY, draft);
/** Every request without an answer, oldest first: forgetting one could let it be paid for twice. */
export const readSent = () =>
  readKey<SentRun[]>(SENT_KEY, (list) => Array.isArray(list) && list.every((s) => s && texts(s.tenant, s.pipeline, s.before, s.key) && Array.isArray(s.ids))) ?? [];
export const writeSent = (list: SentRun[]) => writeKey(SENT_KEY, list.length ? list : null);

/** The server's readable problems for a refusal, else a general line. Scenario text is shown as text only. */
export function problemsOf(err: unknown): string[] {
  if (err instanceof ApiError && !(err instanceof UnknownOutcomeError) && err.status < 500) {
    const d = err.detail as { problems?: unknown } | string | null;
    if (d && typeof d === "object" && Array.isArray(d.problems)) return d.problems.map(String);
    if (typeof d === "string") return [d];
  }
  return [errorMessage(err)];
}
