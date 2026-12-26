import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, UnknownOutcomeError } from "../api/client";
import { useOptimistic } from "./useOptimistic";

const noRead = () => Promise.reject(new Error("must not read"));

function controlled() {
  const calls: { value: string; ok: () => void; fail: (e: unknown) => void }[] = [];
  const save = vi.fn((value: string) => new Promise<void>((ok, fail) => calls.push({ value, ok, fail })));
  return { calls, save };
}

describe("useOptimistic", () => {
  it("shows the choice at once and keeps it when the server agrees", async () => {
    const { calls, save } = controlled();
    const { result } = renderHook(() => useOptimistic<string>("old", save, noRead));
    act(() => result.current.update("new"));
    expect(result.current).toMatchObject({ value: "new", saving: true });
    await waitFor(() => expect(calls).toHaveLength(1));
    await act(async () => calls[0].ok());
    expect(result.current).toMatchObject({ value: "new", saving: false, error: null });
  });

  it("undoes the choice and says why when the server refuses", async () => {
    const refusal = new ApiError(422, "not a valid view");
    const { result } = renderHook(() => useOptimistic<string>("old", () => Promise.reject(refusal), noRead));
    await act(async () => result.current.update("new"));
    await waitFor(() => expect(result.current.value).toBe("old"));
    expect(result.current).toMatchObject({ saving: false, error: refusal });
    act(() => result.current.dismiss());
    expect(result.current.error).toBeNull();
  });

  it("sends quick choices in order; the last one shows, and undoing returns to the last saved", async () => {
    const { calls, save } = controlled();
    const { result } = renderHook(() => useOptimistic<string>("a", save, noRead));
    act(() => { result.current.update("b"); result.current.update("c"); });
    expect(result.current.value).toBe("c");
    await waitFor(() => expect(calls).toHaveLength(1));
    await act(async () => calls[0].ok());
    expect(result.current).toMatchObject({ value: "c", saving: true });
    await waitFor(() => expect(calls.map((c) => c.value)).toEqual(["b", "c"]));
    await act(async () => calls[1].fail(new ApiError(500, null)));
    expect(result.current.value).toBe("b");
  });

  it("does not let an older failure undo a newer choice", async () => {
    const { calls, save } = controlled();
    const { result } = renderHook(() => useOptimistic<string>("a", save, noRead));
    act(() => { result.current.update("b"); result.current.update("c"); });
    await waitFor(() => expect(calls).toHaveLength(1));
    await act(async () => calls[0].fail(new Error("lost")));
    expect(result.current).toMatchObject({ value: "c", error: null });
    await waitFor(() => expect(calls).toHaveLength(2));
    await act(async () => calls[1].ok());
    expect(result.current).toMatchObject({ value: "c", saving: false });
  });

  it("follows a newer saved value from the server", () => {
    const { result, rerender } = renderHook(({ saved }) => useOptimistic(saved, async () => {}, async () => saved), { initialProps: { saved: "a" } });
    rerender({ saved: "z" });
    expect(result.current.value).toBe("z");
  });

  describe("when a save gets no answer", () => {
    const lost = new UnknownOutcomeError();
    const choose = async (read: () => Promise<string>) => {
      const { result } = renderHook(() => useOptimistic<string>("old", () => Promise.reject(lost), read));
      await act(async () => result.current.update("new"));
      await waitFor(() => expect(result.current.saving).toBe(false));
      return result.current;
    };

    it("keeps the choice if a re-read shows it was saved", async () => {
      expect(await choose(async () => "new")).toMatchObject({ value: "new", error: null });
    });

    it("shows what the server has if it was not", async () => {
      expect(await choose(async () => "other")).toMatchObject({ value: "other", error: lost });
    });

    it("goes back to the last saved value, and says why, if the re-read fails too", async () => {
      expect(await choose(() => Promise.reject(new Error("down")))).toMatchObject({ value: "old", error: lost });
    });
  });
});
