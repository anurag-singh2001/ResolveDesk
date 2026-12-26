import { afterEach, describe, expect, it, vi } from "vitest";
import { mockFetch } from "../test/utils";
import { ApiError, CHANGED_EVENT, TIME_LIMIT_MS, UNKNOWN_OUTCOME, UnknownOutcomeError, configureClient, errorMessage, request } from "./client";

describe("api client", () => {
  it("sends the bearer token on authenticated calls", async () => {
    const { calls } = mockFetch({ "GET /me": { body: { ok: 1 } } });
    configureClient({ getToken: () => "abc", onUnauthorized: () => {} });
    await request("/me");
    expect(calls[0].headers.Authorization).toBe("Bearer abc");
  });

  it("sends no token on anonymous calls", async () => {
    const { calls } = mockFetch({ "POST /auth/login": { body: { access_token: "x" } } });
    configureClient({ getToken: () => "abc", onUnauthorized: () => {} });
    await request("/auth/login", { method: "POST", body: { a: 1 }, anonymous: true });
    expect(calls[0].headers.Authorization).toBeUndefined();
    expect(calls[0].headers["Content-Type"]).toBe("application/json");
    expect(calls[0].body).toEqual({ a: 1 });
  });

  it("reports a 401 on an authenticated call and throws ApiError", async () => {
    mockFetch({ "GET /cases": { status: 401, body: { detail: "not authenticated" } } });
    const onUnauthorized = vi.fn();
    configureClient({ getToken: () => "abc", onUnauthorized });
    await expect(request("/cases")).rejects.toMatchObject({ status: 401 });
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("does not end the session on a 401 from login", async () => {
    mockFetch({ "POST /auth/login": { status: 401, body: { detail: "invalid credentials" } } });
    const onUnauthorized = vi.fn();
    configureClient({ getToken: () => null, onUnauthorized });
    await expect(request("/auth/login", { method: "POST", body: {}, anonymous: true })).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("exposes the API detail and turns 422 lists into a sentence", async () => {
    mockFetch({ "POST /approvals/p/decision": { status: 422, body: { detail: ["amount over cap", "order not yours"] } } });
    configureClient({ getToken: () => "abc", onUnauthorized: () => {} });
    const err = await request("/approvals/p/decision", { method: "POST", body: {} }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorMessage(err)).toBe("amount over cap order not yours");
  });

  it("maps a network failure to status 0 with a readable message", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const err = (await request("/me").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(errorMessage(err)).toMatch(/can't reach the server/i);
  });
});

/** A server that accepts the request and never answers; it ends only when aborted. */
function silentServer() {
  const fn = vi.fn((_url: string, init: RequestInit) =>
    new Promise<Response>((_, reject) => {
      init.signal!.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
    }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

const caught = (p: Promise<unknown>) => p.then(() => { throw new Error("should have failed"); }, (e: unknown) => e as ApiError);

describe("a write whose outcome is not known", () => {
  afterEach(() => vi.useRealTimers());

  it("is unknown when the response is lost, and is sent only once", async () => {
    const fetch = vi.fn(async () => Promise.reject(new TypeError("Failed to fetch")));
    vi.stubGlobal("fetch", fetch);
    const err = await caught(request("/approvals/p/decision", { method: "POST", body: {} }));
    expect(err).toBeInstanceOf(UnknownOutcomeError);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(errorMessage(err)).toBe(UNKNOWN_OUTCOME);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it.each([500, 502, 503, 504])("is unknown on a %i, without the server's own wording", async (status) => {
    mockFetch({ "PUT /me/preferences": { status, body: { detail: "it failed" } } });
    const err = await caught(request("/me/preferences", { method: "PUT", body: {} }));
    expect(err).toBeInstanceOf(UnknownOutcomeError);
    expect(err.status).toBe(status);
    expect(errorMessage(err)).toBe(UNKNOWN_OUTCOME);
    expect(err).toMatchObject({ serverDetail: "it failed", detail: UNKNOWN_OUTCOME });
  });

  it("is unknown when a success loses its body, but a refusal stays a refusal", async () => {
    const broken = (status: number) =>
      vi.stubGlobal("fetch", vi.fn(async () => ({ status, ok: status < 400, text: () => Promise.reject(new TypeError("terminated")) })));
    broken(200);
    expect(await caught(request("/cases", { method: "POST", body: {} }))).toBeInstanceOf(UnknownOutcomeError);
    broken(409);
    const refused = await caught(request("/cases", { method: "POST", body: {} }));
    expect(refused).not.toBeInstanceOf(UnknownOutcomeError);
    expect(refused.status).toBe(409);
  });

  it("does not announce a change it did not see succeed", async () => {
    mockFetch({ "POST /cases": { status: 500 } });
    const heard = vi.fn();
    window.addEventListener(CHANGED_EVENT, heard);
    await caught(request("/cases", { method: "POST", body: {} }));
    window.removeEventListener(CHANGED_EVENT, heard);
    expect(heard).not.toHaveBeenCalled();
  });

  it("keeps a definite 409 and its detail", async () => {
    mockFetch({ "POST /approvals/p/decision": { status: 409, body: { detail: "waiting for the customer" } } });
    const err = await caught(request("/approvals/p/decision", { method: "POST", body: {} }));
    expect(err).not.toBeInstanceOf(UnknownOutcomeError);
    expect(err.detail).toBe("waiting for the customer");
  });

  it("leaves failed reads and failed sign-ins as they were", async () => {
    mockFetch({ "GET /cases": { status: 500 }, "POST /auth/login": { status: 500 } });
    const read = await caught(request("/cases"));
    const signIn = await caught(request("/auth/login", { method: "POST", body: {}, anonymous: true }));
    for (const err of [read, signIn]) {
      expect(err).not.toBeInstanceOf(UnknownOutcomeError);
      expect(errorMessage(err)).toBe("Something went wrong on our side. Please try again.");
    }
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const offline = await caught(request("/auth/login", { method: "POST", body: {}, anonymous: true }));
    expect(errorMessage(offline)).toMatch(/can't reach the server/i);
  });
});

describe("time limit", () => {
  afterEach(() => vi.useRealTimers());

  it.each([
    ["GET", "/cases", undefined, TIME_LIMIT_MS.read],
    ["POST", "/cases", {}, TIME_LIMIT_MS.write],
    ["POST", "/policies/uploads", new FormData(), TIME_LIMIT_MS.slow],
    ["GET", "/policies/p-1/review", undefined, TIME_LIMIT_MS.slow],
    ["POST", "/policies/p-1/publish?replaces=p-0", {}, TIME_LIMIT_MS.slow],
    ["GET", "/policies/late/2.1", undefined, TIME_LIMIT_MS.read],
  ] as const)("%s %s gives up at its own limit and not before", async (method, path, body, limit) => {
    vi.useFakeTimers();
    const fetch = silentServer();
    const settled = vi.fn();
    const failure = caught(request(path, { method, body }));
    void failure.then(settled);
    await vi.advanceTimersByTimeAsync(limit - 1);
    expect(settled).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    const err = await failure;
    expect(err).toBeInstanceOf(ApiError);
    expect(err instanceof UnknownOutcomeError).toBe(method !== "GET");
    expect(err.status).toBe(0);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it("covers a body that never finishes", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => ({
      status: 200, ok: true,
      text: () => new Promise((_, reject) => init.signal!.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")))),
    })));
    const failure = caught(request("/cases", { method: "POST", body: {}, timeoutMs: 10 }));
    await vi.advanceTimersByTimeAsync(10);
    expect(await failure).toBeInstanceOf(UnknownOutcomeError);
  });

  it("leaves no timer behind after an answer", async () => {
    vi.useFakeTimers();
    mockFetch({ "GET /cases": { body: [] } });
    await request("/cases");
    expect(vi.getTimerCount()).toBe(0);
  });

  it("tells the caller's own cancel apart from a timeout", async () => {
    silentServer();
    const controller = new AbortController();
    const failure = caught(request("/cases/c/questions", { method: "POST", body: {}, signal: controller.signal }));
    controller.abort();
    expect((await failure).name).toBe("AbortError");
  });
});
