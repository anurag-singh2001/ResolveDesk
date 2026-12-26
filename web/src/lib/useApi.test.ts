import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { useApi } from "./useApi";

/** A fetch the test answers by hand, one call at a time. */
function manual() {
  const calls: Array<{ resolve: (v: string) => void; reject: (e: unknown) => void }> = [];
  const fn = () => new Promise<string>((resolve, reject) => calls.push({ resolve, reject }));
  return { fn, calls };
}

const OFFLINE = new ApiError(0, "Can't reach the server.");

function setup(keepPrevious?: boolean) {
  const m = manual();
  const hook = renderHook(({ id }) => useApi(m.fn, [id], { keepPrevious }), { initialProps: { id: "a" } });
  return { ...m, ...hook };
}

describe("useApi", () => {
  it("loads, then refreshes without hiding the data", async () => {
    const { calls, result } = setup();
    expect(result.current).toMatchObject({ loading: true, refreshing: false, data: undefined });
    await act(async () => calls[0].resolve("one"));
    expect(result.current).toMatchObject({ loading: false, data: "one", error: null });

    act(() => void result.current.reload());
    expect(result.current).toMatchObject({ loading: false, refreshing: true, data: "one" });
    await act(async () => calls[1].resolve("two"));
    expect(result.current).toMatchObject({ refreshing: false, data: "two" });
  });

  it("keeps the data when a reload fails, and clears the failure when the next one works", async () => {
    const { calls, result } = setup();
    await act(async () => calls[0].resolve("one"));
    act(() => void result.current.reload());
    await act(async () => calls[1].reject(OFFLINE));
    expect(result.current).toMatchObject({ data: "one", error: null, refreshError: OFFLINE, refreshing: false });
    act(() => void result.current.reload());
    await act(async () => calls[2].resolve("two"));
    expect(result.current).toMatchObject({ data: "two", refreshError: null });
  });

  it("reports a failed first load as an error, and recovers on reload", async () => {
    const { calls, result } = setup();
    await act(async () => calls[0].reject(OFFLINE));
    expect(result.current).toMatchObject({ data: undefined, error: OFFLINE, loading: false, refreshError: null });
    act(() => void result.current.reload());
    await act(async () => calls[1].resolve("one"));
    expect(result.current).toMatchObject({ data: "one", error: null });
  });

  it.each([401, 403, 404])("drops the data when a reload answers %i", async (status) => {
    const { calls, result } = setup();
    await act(async () => calls[0].resolve("private"));
    act(() => void result.current.reload());
    const denied = new ApiError(status, "no");
    await act(async () => calls[1].reject(denied));
    expect(result.current).toMatchObject({ data: undefined, error: denied, refreshError: null });
  });

  it("clears the data when deps change", async () => {
    const { calls, result, rerender } = setup();
    await act(async () => calls[0].resolve("record a"));
    rerender({ id: "b" });
    expect(result.current).toMatchObject({ data: undefined, loading: true });
    await act(async () => calls[1].resolve("record b"));
    expect(result.current.data).toBe("record b");
  });

  it("with keepPrevious, keeps the list while the new filter loads", async () => {
    const { calls, result, rerender } = setup(true);
    await act(async () => calls[0].resolve("all"));
    rerender({ id: "b" });
    expect(result.current).toMatchObject({ data: "all", loading: false, refreshing: true });
    await act(async () => calls[1].resolve("some"));
    expect(result.current).toMatchObject({ data: "some", refreshing: false });
  });

  it("with keepPrevious, never leaves another filter's rows behind after a failure", async () => {
    const { calls, result, rerender } = setup(true);
    await act(async () => calls[0].resolve("all"));
    rerender({ id: "b" });
    await act(async () => calls[1].reject(OFFLINE));
    expect(result.current).toMatchObject({ data: undefined, error: OFFLINE });
  });

  it("ignores a slow answer that a newer one has overtaken", async () => {
    const { calls, result } = setup();
    act(() => void result.current.reload());
    await act(async () => calls[1].resolve("new"));
    await act(async () => calls[0].resolve("old"));
    await waitFor(() => expect(result.current.data).toBe("new"));
  });
});
