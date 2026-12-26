// The only place the app talks HTTP. Adds the bearer token, parses JSON, turns non-2xx into
// ApiError, and reports a 401 on an authenticated call so the session can end.

export const API_URL: string = (
  (import.meta.env.VITE_API_URL as string | undefined) || "http://localhost:8000"
).replace(/\/+$/, "");

/** Fired on window after any successful signed-in POST/PUT. */
export const CHANGED_EVENT = "resolvedesk:changed";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : `Request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** What a caller that has no better plan may say after an unknown outcome. */
export const UNKNOWN_OUTCOME =
  "We didn't get an answer, so this may or may not have gone through. Refresh to see its current status before you send it again.";

/** A write whose result we do not know: no response, a timeout, or a server error. It may have
 * happened, so nobody may call it failed or send it again before reading the current state
 * (see lib/useAction.ts). `status` is 0 with no response, else the 5xx. `serverDetail`
 * is the server's own 5xx detail, for code to recognise a definite answer. Never show it: it could
 * read as a definite "failed", or be meant for engineers. */
export class UnknownOutcomeError extends ApiError {
  readonly serverDetail: unknown;

  constructor(status = 0, serverDetail: unknown = null) {
    super(status, UNKNOWN_OUTCOME);
    this.name = "UnknownOutcomeError";
    this.serverDetail = serverDetail;
  }
}

/** How long to wait for a whole answer, body included. Generous on purpose: giving up on a
 * valid write creates an "unknown" that a person then has to check.
 * - read: a dashboard query on a database that was asleep takes several seconds.
 * - write (sign-in included): a write also waits for row locks, and sign-in hashes a password.
 * - slow: sends a file of up to 10 MB, reads and indexes PDFs, or runs a job over all outlets. */
export const TIME_LIMIT_MS = { read: 30_000, write: 60_000, slow: 180_000 } as const;

// Policy documents (list, review, upload, publish), the growth signal job and the demo sweep.
const SLOW_PATH = /^\/(policies\/(manage|uploads|[^/?]+\/(review|publish))|growth\/signals\/refresh|admin\/sweep)(\?|$)/;

function timeLimit(path: string, write: boolean): number {
  if (SLOW_PATH.test(path)) return TIME_LIMIT_MS.slow;
  return write ? TIME_LIMIT_MS.write : TIME_LIMIT_MS.read;
}

type TokenGetter = () => string | null;
type UnauthorizedHandler = () => void;

let getToken: TokenGetter = () => null;
let onUnauthorized: UnauthorizedHandler = () => {};

/** Wired once by the AuthProvider. */
export function configureClient(opts: { getToken: TokenGetter; onUnauthorized: UnauthorizedHandler }) {
  getToken = opts.getToken;
  onUnauthorized = opts.onUnauthorized;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT";
  body?: unknown;
  /** Public endpoints (login, businesses): no token, and a 401 is a normal answer. */
  anonymous?: boolean;
  /** The caller's own cancel. It rejects with AbortError, never with a timeout. */
  signal?: AbortSignal;
  /** Replaces the usual time limit (TIME_LIMIT_MS) for this call. */
  timeoutMs?: number;
}

/** Never retries: a write that got no answer may still have happened. */
export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const isFormData = typeof FormData !== "undefined" && opts.body instanceof FormData;
  if (opts.body !== undefined && !isFormData) headers["Content-Type"] = "application/json";
  const token = opts.anonymous ? null : getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const method = opts.method ?? "GET";
  const write = method !== "GET";
  // Signing in changes nothing a person could do twice, so it fails plainly.
  const noAnswer = () =>
    write && !opts.anonymous
      ? new UnknownOutcomeError()
      : new ApiError(0, "Can't reach the server. Check your connection and try again.");

  // One signal for both the caller's cancel and the time limit (AbortSignal.any is too new).
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (opts.signal?.aborted) cancel();
  opts.signal?.addEventListener("abort", cancel);
  const timer = setTimeout(cancel, opts.timeoutMs ?? timeLimit(path, write));

  let res: Response | undefined;
  let text = "";
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: opts.body === undefined ? undefined : isFormData ? (opts.body as FormData) : JSON.stringify(opts.body),
      signal: controller.signal,
    });
    text = await res.text();
  } catch (err) {
    if (opts.signal?.aborted) throw err;
    // The status line of a refusal is a definite answer even if its body got lost.
    if (!res || res.status < 400 || res.status >= 500) throw noAnswer();
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener("abort", cancel);
  }

  if (res.status === 401 && !opts.anonymous) {
    onUnauthorized();
  }

  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in (data as object)
        ? (data as { detail: unknown }).detail
        : data;
    if (res.status >= 500 && write && !opts.anonymous) throw new UnknownOutcomeError(res.status, detail);
    throw new ApiError(res.status, detail);
  }
  // A successful change (POST/PUT) may have moved a case in or out of the staff queue, so
  // anything showing a count of it (the sidebar) can refresh.
  if (write && !opts.anonymous) {
    window.dispatchEvent(new Event(CHANGED_EVENT));
  }
  return data as T;
}

/** A human sentence for an error we have no specific copy for. */
export function errorMessage(err: unknown): string {
  if (err instanceof UnknownOutcomeError) return err.message;
  if (err instanceof ApiError) {
    if (err.status === 0) return err.message;
    if (err.status === 404) return "We couldn't find that. It may not exist or you may not have access.";
    if (err.status === 403) return "You don't have permission to do that.";
    if (err.status >= 500) return "Something went wrong on our side. Please try again.";
    if (Array.isArray(err.detail)) {
      return err.detail
        .map((d) => (typeof d === "string" ? d : ((d as { msg?: string })?.msg ?? "").replace(/^Value error, /, "")))
        .filter(Boolean)
        .join(" ");
    }
    if (typeof err.detail === "string") return err.detail;
    return `Request failed (${err.status}).`;
  }
  return "Something went wrong. Please try again.";
}
