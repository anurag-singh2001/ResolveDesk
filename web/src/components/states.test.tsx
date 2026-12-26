import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { AsyncState } from "../lib/useApi";
import { useApi } from "../lib/useApi";
import { NoMatch, OfflineNotice, Section, Skeleton, SkeletonCard, SkeletonGroup, SkeletonRows, Updating } from "./states";
import { EmptyState } from "./ui";

afterEach(() => vi.useRealTimers());

const OFFLINE = new ApiError(0, "Can't reach the server.");

function stateOf<T>(over: Partial<AsyncState<T>>): AsyncState<T> {
  return { data: undefined, error: null, loading: false, refreshing: false, refreshError: null, reload: async () => {}, ...over };
}

function section(state: AsyncState<string[]>) {
  return (
    <Section state={state} what="the orders" skeleton={<SkeletonRows rows={2} label="Loading orders…" />} empty={<EmptyState title="No orders yet" />}>
      {(rows) => <ul>{rows.map((r) => <li key={r}>{r}</li>)}</ul>}
    </Section>
  );
}

describe("skeletons", () => {
  it("hold their space at once but are seen and announced only after 200 ms", () => {
    vi.useFakeTimers();
    render(<SkeletonRows rows={3} label="Loading orders…" />);
    expect(screen.getByTestId("skeleton")).toHaveClass("invisible");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    act(() => void vi.advanceTimersByTime(199));
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    act(() => void vi.advanceTimersByTime(1));
    expect(screen.getByRole("status")).toHaveTextContent("Loading orders…");
    expect(screen.getByTestId("skeleton")).not.toHaveClass("invisible");
  });

  it("announce a group of shapes once", () => {
    render(
      <SkeletonGroup>
        <Skeleton className="h-8 w-40" />
        <SkeletonCard />
        <SkeletonRows />
      </SkeletonGroup>,
    );
    expect(screen.getAllByRole("status")).toHaveLength(1);
  });
});

describe("<Updating>", () => {
  it("says nothing for a quick refresh, then says it is updating", () => {
    vi.useFakeTimers();
    const { rerender } = render(<Updating active />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    act(() => void vi.advanceTimersByTime(200));
    expect(screen.getByRole("status")).toHaveTextContent("Updating…");
    rerender(<Updating active={false} />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("offers one more try after a failure, and one at a time", () => {
    const onRetry = vi.fn(() => new Promise<void>(() => {}));
    render(<Updating active={false} error={OFFLINE} onRetry={onRetry} />);
    expect(screen.getByRole("status")).toHaveTextContent("Couldn't update");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status")).toHaveTextContent("Updating…");
  });
});

describe("<OfflineNotice>", () => {
  it("appears when the connection drops and goes when it returns", () => {
    const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
    render(<OfflineNotice />);
    expect(screen.queryByText(/You're offline/)).not.toBeInTheDocument();
    online.mockReturnValue(false);
    act(() => void window.dispatchEvent(new Event("offline")));
    expect(screen.getByText(/You're offline/).closest('[aria-live="polite"]')).not.toBeNull();
    online.mockReturnValue(true);
    act(() => void window.dispatchEvent(new Event("online")));
    expect(screen.queryByText(/You're offline/)).not.toBeInTheDocument();
  });
});

describe("<NoMatch>", () => {
  it("offers to clear the filters", async () => {
    const onClear = vi.fn();
    render(<NoMatch onClear={onClear} level={2} />);
    expect(screen.getByRole("heading", { level: 2, name: "Nothing matches these filters" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });
});

describe("<Section>", () => {
  it("shows the skeleton, then empty, then content", () => {
    const { rerender } = render(section(stateOf<string[]>({ loading: true })));
    expect(screen.getByTestId("skeleton")).toBeInTheDocument();
    rerender(section(stateOf({ data: [] })));
    expect(screen.getByText("No orders yet")).toBeInTheDocument();
    rerender(section(stateOf({ data: ["Order 1"] })));
    expect(screen.getByText("Order 1")).toBeInTheDocument();
    expect(screen.queryByTestId("skeleton")).not.toBeInTheDocument();
  });

  it("keeps the content when a refresh fails", () => {
    render(section(stateOf({ data: ["Order 1"], refreshError: OFFLINE })));
    expect(screen.getByText("Order 1")).toBeInTheDocument();
    expect(screen.getByText(/Couldn't update/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("fails alone, reads again on request, and keeps the keyboard's place", async () => {
    let answers = 0;
    const load = vi.fn(async () => {
      if (++answers === 1) throw OFFLINE;
      return ["Order 1"];
    });
    function Page() {
      return (
        <>
          <p>Rest of the page</p>
          {section(useApi(load))}
        </>
      );
    }
    render(<Page />);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't load the orders.");
    expect(screen.getByText("Rest of the page")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    const row = await screen.findByText("Order 1");
    expect(load).toHaveBeenCalledTimes(2);
    expect(document.activeElement).not.toBe(document.body);
    expect(document.activeElement).toContainElement(row);
  });

  it.each([403, 404])("gives a %i no retry and no hint", (status) => {
    render(section(stateOf<string[]>({ error: new ApiError(status, "secret detail") })));
    expect(screen.getByRole("alert")).not.toHaveTextContent("secret detail");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("contains a crash while drawing and recovers after a re-read", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let broken = true;
    const reload = vi.fn(async () => void (broken = false));
    render(
      <>
        <p>Rest of the page</p>
        <Section state={stateOf({ data: ["x"], reload })} what="the chart" skeleton={null}>
          {() => {
            if (broken) throw new Error("bad row");
            return <p>Chart</p>;
          }}
        </Section>
      </>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("We couldn't load the chart.");
    expect(screen.getByText("Rest of the page")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Chart")).toBeInTheDocument();
  });
});
