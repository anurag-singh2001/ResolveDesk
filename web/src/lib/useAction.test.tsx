import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, CHANGED_EVENT, UnknownOutcomeError } from "../api/client";
import { CHECKING, NOT_DONE, NOT_DONE_GUARDED, SENDING, STILL_UNKNOWN, useAction } from "./useAction";
import type { CheckResult } from "./useAction";

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((a, b) => { resolve = a; reject = b; });
  return { promise, resolve, reject };
}

function setup(run: (id: string) => Promise<string>, check: (id: string) => Promise<CheckResult<string>>) {
  return renderHook(() => useAction<[string], string>({ run, check })).result;
}

const neverCheck = () => Promise.reject(new Error("should not check"));

describe("useAction", () => {
  it("shows success only after the server confirms it", async () => {
    const answer = deferred<string>();
    const hook = setup(() => answer.promise, neverCheck);
    act(() => void hook.current.start("a"));
    expect(hook.current).toMatchObject({ status: "sending", busy: true, message: SENDING, result: undefined });
    await act(async () => answer.resolve("approved"));
    expect(hook.current).toMatchObject({ status: "succeeded", busy: false, result: "approved", error: null });
  });

  it("sends once on a double click, and not again after success", async () => {
    const answer = deferred<string>();
    const run = vi.fn(() => answer.promise);
    function Approve() {
      const { start, status } = useAction<[string], string>({ run, check: neverCheck });
      return <button onClick={() => void start("a")}>{status}</button>;
    }
    render(<Approve />);
    const user = userEvent.setup();
    await user.dblClick(screen.getByRole("button"));
    expect(run).toHaveBeenCalledOnce();
    await act(async () => answer.resolve("ok"));
    await user.click(screen.getByRole("button", { name: "succeeded" }));
    expect(run).toHaveBeenCalledOnce();
  });

  it("ignores a second start in the same tick, before React has rendered", async () => {
    const run = vi.fn(async () => "ok");
    const hook = setup(run, neverCheck);
    await act(async () => { await Promise.all([hook.current.start("a"), hook.current.start("a")]); });
    expect(run).toHaveBeenCalledOnce();
  });

  it("treats a 409 as a refusal, keeps its detail and does not check", async () => {
    const refusal = new ApiError(409, "waiting for the customer");
    const check = vi.fn(neverCheck);
    const hook = setup(() => Promise.reject(refusal), check);
    await act(() => hook.current.start("a"));
    expect(hook.current).toMatchObject({ status: "refused", message: "waiting for the customer" });
    expect((hook.current.error as ApiError).detail).toBe("waiting for the customer");
    expect(check).not.toHaveBeenCalled();
  });

  it("reads the status after a lost answer and reports what it finds", async () => {
    const read = deferred<CheckResult<string>>();
    const run = vi.fn(() => Promise.reject(new UnknownOutcomeError()));
    const check = vi.fn(() => read.promise);
    const heard = vi.fn();
    window.addEventListener(CHANGED_EVENT, heard);
    const hook = setup(run, check);
    act(() => void hook.current.start("a"));
    await waitFor(() => expect(hook.current.status).toBe("checking"));
    expect(hook.current).toMatchObject({ busy: true, message: CHECKING });
    expect(check).toHaveBeenCalledWith("a");
    await act(async () => read.resolve({ outcome: "done", result: "approved" }));
    window.removeEventListener(CHANGED_EVENT, heard);
    expect(hook.current).toMatchObject({ status: "succeeded", result: "approved" });
    expect(run).toHaveBeenCalledOnce();
    expect(heard).toHaveBeenCalledOnce();
  });

  it("offers sending again only when the read shows nothing happened", async () => {
    const run = vi.fn<(id: string) => Promise<string>>().mockRejectedValueOnce(new UnknownOutcomeError(503)).mockResolvedValueOnce("ok");
    const hook = setup(run, async () => ({ outcome: "not_done" }));
    await act(() => hook.current.start("a"));
    expect(hook.current).toMatchObject({ status: "idle", message: NOT_DONE });
    expect(run).toHaveBeenCalledOnce();
    await act(() => hook.current.start("a"));
    expect(hook.current.status).toBe("succeeded");
  });

  it("shows someone else's decision found by the read as a refusal", async () => {
    const hook = setup(
      () => Promise.reject(new UnknownOutcomeError()),
      async () => ({ outcome: "refused", error: new ApiError(409, "already rejected") }),
    );
    await act(() => hook.current.start("a"));
    expect(hook.current).toMatchObject({ status: "refused", message: "already rejected" });
  });

  it("stays unknown when the check fails, and then only checks again", async () => {
    const run = vi.fn(() => Promise.reject(new UnknownOutcomeError()));
    const check = vi
      .fn<(id: string) => Promise<CheckResult<string>>>()
      // Even a refusal of the read says nothing about the action.
      .mockRejectedValueOnce(new ApiError(404, "not found"))
      .mockResolvedValueOnce({ outcome: "done", result: "approved" });
    const hook = setup(run, check);
    await act(() => hook.current.start("a"));
    expect(hook.current).toMatchObject({ status: "unknown", busy: false, message: STILL_UNKNOWN });
    expect(hook.current.error).toBeInstanceOf(UnknownOutcomeError);

    await act(() => hook.current.start("a"));
    act(() => hook.current.reset());
    expect(run).toHaveBeenCalledOnce();
    expect(hook.current.status).toBe("unknown");

    await act(() => hook.current.recheck());
    expect(check).toHaveBeenLastCalledWith("a");
    expect(hook.current.status).toBe("succeeded");
    expect(run).toHaveBeenCalledOnce();
  });

  it("checks after an error it does not recognise instead of calling it failed", async () => {
    const check = vi.fn(async (): Promise<CheckResult<string>> => ({ outcome: "done", result: "ok" }));
    const hook = setup(() => Promise.reject(new TypeError("x is undefined")), check);
    await act(() => hook.current.start("a"));
    expect(check).toHaveBeenCalledOnce();
    expect(hook.current.status).toBe("succeeded");
  });

  it("can be reset after success for another go", async () => {
    const hook = setup(async () => "ok", neverCheck);
    await act(() => hook.current.start("a"));
    act(() => hook.current.reset());
    expect(hook.current).toMatchObject({ status: "idle", result: undefined, message: null });
  });
});

it("promises that a second send counts once only where the caller says the server guards it", async () => {
  const lost = () => Promise.reject(new UnknownOutcomeError());
  const check = async () => ({ outcome: "not_done" }) as const;
  const plain = renderHook(() => useAction({ run: lost, check }));
  await act(() => plain.result.current.start());
  expect(plain.result.current.message).toBe(NOT_DONE);
  expect(NOT_DONE).not.toMatch(/once/);
  const guarded = renderHook(() => useAction({ run: lost, check, guarded: true }));
  await act(() => guarded.result.current.start());
  expect(guarded.result.current.message).toBe(NOT_DONE_GUARDED);
});
