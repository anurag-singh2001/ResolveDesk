import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const zero = {
  timeout_rate: 0,
  transient_error_rate: 0,
  accept_then_timeout_rate: 0,
  error_rate: 0,
  processing_rate: 0,
  settle_after_polls: 2,
  delay_ms: 0,
  seed: 0,
};
const chaos = { payment: zero, vouchers: zero };
const report = { executed: ["a"], reconciled: ["b", "c"], escalated_cases: [], verified: [], pruned_threads: 0, events_published: 3 };

function setup(role: Role, extra: Parameters<typeof mockFetch>[0] = {}) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /approvals": { body: [] },
    ...extra,
  });
}

describe("demo controls", () => {
  it("is hidden from the nav when the API has no admin routes (404)", async () => {
    setup("hq_owner");
    renderApp("/approvals");
    await screen.findByTestId("side-nav");
    expect(within(screen.getByTestId("side-nav")).queryByText("Demo controls")).not.toBeInTheDocument();
  });

  it("is hidden from other roles and never asks the API", async () => {
    const { calls } = setup("location_manager", { "GET /admin/chaos": { body: chaos } });
    renderApp("/demo");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/admin/chaos")).toBe(false);
  });

  it("shows in the nav for hq_owner when the API exposes it", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos } });
    renderApp("/approvals");
    expect(await within(await screen.findByTestId("side-nav")).findByText("Demo controls")).toBeInTheDocument();
  });

  it("posts chaos settings for one service", async () => {
    const { calls } = setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/chaos": { body: chaos } });
    renderApp("/demo");
    const form = await screen.findByRole("form", { name: "Chaos settings for payment" });
    const input = within(form).getByLabelText("Timeout rate");
    await userEvent.clear(input);
    await userEvent.type(input, "0.5");
    await userEvent.click(screen.getByRole("button", { name: "Apply payment" }));
    const post = calls.find((c) => c.method === "POST" && c.path === "/admin/chaos");
    expect(post?.body).toMatchObject({ service: "payment", timeout_rate: 0.5, delay_ms: 0 });
  });

  it("applies a preset and resets a service", async () => {
    const { calls } = setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/chaos": { body: chaos } });
    renderApp("/demo");
    await userEvent.click(await screen.findByRole("button", { name: "Payment times out after accepting" }));
    await userEvent.click(screen.getByRole("button", { name: "Reset vouchers" }));
    const posts = calls.filter((c) => c.method === "POST").map((c) => c.body);
    expect(posts).toEqual([{ service: "payment", accept_then_timeout_rate: 1 }, { service: "vouchers" }]);
  });

  it("runs the sweeper and shows the result", async () => {
    const { calls } = setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/sweep": { body: report } });
    renderApp("/demo");
    await userEvent.click(await screen.findByRole("button", { name: "Run sweeper" }));
    expect(await screen.findByTestId("sweep-result")).toHaveTextContent("Executed 1, reconciled 2, verified 0, escalated 0 case(s).");
    expect(calls.some((c) => c.method === "POST" && c.path === "/admin/sweep")).toBe(true);
  });

  it("shows the simulated clock and moves or resets it", async () => {
    const at = (offset: number) => ({ now: "2026-10-27T10:00:00Z", offset_seconds: offset });
    let offset = 0;
    const { calls } = setup("hq_owner", {
      "GET /admin/chaos": { body: chaos },
      "GET /admin/clock": () => ({ body: at(offset) }),
      "POST /admin/clock": (c) => {
        const b = c.body as { advance_seconds?: number; reset?: boolean };
        offset = b.reset ? 0 : offset + (b.advance_seconds ?? 0);
        return { body: at(offset) };
      },
    });
    renderApp("/demo");
    expect(await screen.findByTestId("clock-offset")).toHaveTextContent("offset 0s");
    await userEvent.click(screen.getByRole("button", { name: "+1h" }));
    await userEvent.click(screen.getByRole("button", { name: "+4h" }));
    await userEvent.click(screen.getByRole("button", { name: "+1 day" }));
    await userEvent.click(screen.getByRole("button", { name: "+15 days" }));
    expect(await screen.findByText(`(offset ${3600 + 4 * 3600 + 86400 + 15 * 86400}s)`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reset clock" }));
    expect(await screen.findByText("(offset 0s)")).toBeInTheDocument();
    const posts = calls.filter((c) => c.method === "POST" && c.path === "/admin/clock").map((c) => c.body);
    expect(posts).toEqual([
      { advance_seconds: 3600, expected_offset_seconds: 0 },
      { advance_seconds: 14400, expected_offset_seconds: 3600 },
      { advance_seconds: 86400, expected_offset_seconds: 18000 },
      { advance_seconds: 1296000, expected_offset_seconds: 104400 },
      { reset: true },
    ]);
  });

  it("is titled Demo controls with help text and old /dev redirects", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "GET /admin/clock": { body: { now: "2026-10-27T10:00:00Z", offset_seconds: 0 } } });
    renderApp("/dev");
    expect(await screen.findByRole("heading", { name: "Demo controls" })).toBeInTheDocument();
    expect((await screen.findAllByText(/no real money or message moves/)).length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText(/changes no money and sends no messages/)).toBeInTheDocument();
  });

  it("shows reset demo as not available (disabled) and a platform portal placeholder", async () => {
    const { calls } = setup("hq_owner", { "GET /admin/chaos": { body: chaos } });
    renderApp("/demo");
    const btn = await screen.findByRole("button", { name: "Reset demo (not available yet)" });
    expect(btn).toBeDisabled();
    await userEvent.click(btn);
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.getByRole("link", { name: "Open the platform portal" })).toHaveAttribute("href", "/platform");
  });
});

it("says the settings are not updated when the re-read after a preset fails", async () => {
  let down = false;
  setup("hq_owner", {
    "GET /admin/chaos": () => (down ? { status: 503 } : { body: chaos }),
    "POST /admin/chaos": () => {
      down = true;
      return { body: chaos };
    },
  });
  renderApp("/demo");
  await userEvent.click(await screen.findByRole("button", { name: "Payment times out after accepting" }));
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByRole("form", { name: "Chaos settings for payment" })).toBeInTheDocument();
});

describe("demo clock and sweep after a lost answer", () => {
  const clockAt = (offset_seconds: number) => ({ now: "2026-10-27T10:00:00Z", offset_seconds });
  function clock(post: (move: (to: number) => void) => { status?: number; body?: unknown }) {
    let offset = 0;
    return setup("hq_owner", {
      "GET /admin/chaos": { body: chaos },
      "GET /admin/clock": () => ({ body: clockAt(offset) }),
      "POST /admin/clock": () => post((to) => (offset = to)),
    });
  }

  it("moves once when the step arrived but its answer was lost", async () => {
    const { calls } = clock((move) => {
      move(3600);
      return { status: 502 };
    });
    renderApp("/demo");
    await userEvent.click(await screen.findByRole("button", { name: "+1h" }));
    expect(await screen.findByText("(offset 3600s)")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("shows where the clock is when someone else moved it first", async () => {
    clock((move) => {
      move(86400);
      return { status: 409, body: { detail: "The clock has moved since you last looked." } };
    });
    renderApp("/demo");
    await userEvent.click(await screen.findByRole("button", { name: "+1h" }));
    expect(await screen.findByText("The clock has moved since you last looked.")).toBeInTheDocument();
    expect(await screen.findByText("(offset 86400s)")).toBeInTheDocument();
  });

  it("does not claim a sweep finished without an answer", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/sweep": { status: 502 } });
    renderApp("/demo");
    await userEvent.click(await screen.findByRole("button", { name: "Run sweeper" }));
    expect(await screen.findByText(/can't say what the sweep did/)).toBeInTheDocument();
    expect(screen.queryByTestId("sweep-result")).not.toBeInTheDocument();
  });

  it("keeps the typed value when an answer is lost and nothing was saved", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/chaos": { status: 502 } });
    renderApp("/demo");
    const input = within(await screen.findByRole("form", { name: "Chaos settings for payment" })).getByLabelText("Error rate");
    await userEvent.clear(input);
    await userEvent.type(input, "0.5");
    await userEvent.click(screen.getByRole("button", { name: "Apply payment" }));
    expect(await screen.findByText(/has not gone through so far/)).toBeInTheDocument();
    expect(input).toHaveValue(0.5);
  });

  it("clears a typed value on Reset even when nothing was saved before", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/chaos": { body: chaos } });
    renderApp("/demo");
    const input = within(await screen.findByRole("form", { name: "Chaos settings for payment" })).getByLabelText("Timeout rate");
    await userEvent.clear(input);
    await userEvent.type(input, "0.5");
    await userEvent.click(screen.getByRole("button", { name: "Reset payment" }));
    await waitFor(() => expect(input).toHaveValue(0));
  });

  it("keeps what is typed for one provider when another one is saved", async () => {
    setup("hq_owner", { "GET /admin/chaos": { body: chaos }, "POST /admin/chaos": { body: chaos } });
    renderApp("/demo");
    const input = within(await screen.findByRole("form", { name: "Chaos settings for vouchers" })).getByLabelText("Timeout rate");
    await userEvent.clear(input);
    await userEvent.type(input, "0.5");
    await userEvent.click(screen.getByRole("button", { name: "Apply payment" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(input).toHaveValue(0.5);
  });
});
