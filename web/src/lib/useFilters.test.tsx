import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { FilterBar } from "../components/FilterBar";
import { useFilters } from "./useFilters";

const DEFAULTS = { reason: "", sort: "oldest", mine: false, page: 1 };
const ALLOWED = { reason: ["", "escalated"], sort: ["oldest", "newest"], page: (n: number) => n >= 1 };

function setup(url: string, history: string[] = []) {
  const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[...history, url]}>{children}</MemoryRouter>;
  return renderHook(
    () => ({ f: useFilters(DEFAULTS, ALLOWED), at: useLocation(), go: useNavigate() }),
    { wrapper },
  ).result;
}

describe("useFilters", () => {
  it("reads the address, so a refresh or a link shows the same view", () => {
    const hook = setup("/list?reason=escalated&sort=newest&mine=1&page=3");
    expect(hook.current.f.values).toEqual({ reason: "escalated", sort: "newest", mine: true, page: 3 });
    expect(hook.current.f.active).toBe(true);
  });

  it.each(["/list", "/list?reason=nonsense&sort=&mine=yes&page=0", "/list?page=1.5", "/list?page=abc"])(
    "falls back to the defaults for %s",
    (url) => {
      const hook = setup(url);
      expect(hook.current.f.values).toEqual(DEFAULTS);
      expect(hook.current.f.active).toBe(false);
    },
  );

  it("replaces the history entry and keeps other parameters, the hash and the state", () => {
    const hook = setup("/list?client=1#row-2", ["/before"]);
    act(() => hook.current.f.set({ reason: "escalated" }));
    expect(hook.current.at).toMatchObject({ pathname: "/list", search: "?client=1&reason=escalated", hash: "#row-2" });
    act(() => hook.current.go(-1));
    expect(hook.current.at.pathname).toBe("/before");
  });

  it("does not write defaults, and clears only its own parameters", () => {
    const hook = setup("/list?client=1&reason=escalated&mine=1");
    act(() => hook.current.f.set({ mine: false }));
    expect(hook.current.at.search).toBe("?client=1&reason=escalated");
    act(() => hook.current.f.clear());
    expect(hook.current.at.search).toBe("?client=1");
    expect(hook.current.f.active).toBe(false);
  });

  it("keeps both changes when two are made in one event", () => {
    const hook = setup("/list");
    act(() => { hook.current.f.set({ reason: "escalated" }); hook.current.f.set({ page: 2 }); });
    expect(hook.current.f.values).toMatchObject({ reason: "escalated", page: 2 });
  });

  it("keeps the same values object while nothing changed", () => {
    const hook = setup("/list?sort=newest");
    const before = hook.current.f.values;
    act(() => hook.current.go("/list?sort=newest&client=1"));
    expect(hook.current.f.values).toBe(before);
  });
});

describe("FilterBar", () => {
  function Demo() {
    const { values, set, clear, active } = useFilters(DEFAULTS, ALLOWED);
    return (
      <FilterBar label="Filter list" active={active} onClear={clear}>
        <select aria-label="Reason" value={values.reason} onChange={(e) => set({ reason: e.target.value })}>
          <option value="">All</option>
          <option value="escalated">Escalated</option>
        </select>
      </FilterBar>
    );
  }

  it("offers Clear filters only while one is active, and keeps focus in the bar", async () => {
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={["/list"]}><Demo /></MemoryRouter>);
    expect(screen.getByRole("group", { name: "Filter list" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    await user.selectOptions(screen.getByLabelText("Reason"), "escalated");
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByLabelText("Reason")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    expect(screen.getByLabelText("Reason")).toHaveFocus();
  });
});
