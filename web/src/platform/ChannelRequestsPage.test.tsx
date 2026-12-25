import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { mockFetch, renderApp } from "../test/utils";
import { PLATFORM_KEY } from "./session";

const rows = [
  {
    tenant_slug: "alpha", tenant_name: "Alpha Foods", channel_key: "made_up_app", contact_name: "Made-up Person",
    contact_email: "person@example.test", contact_phone: null, note: "Most orders come from there.", requested_at: "2026-12-25T09:00:00Z",
  },
];

beforeEach(() => {
  sessionStorage.clear();
  sessionStorage.setItem(PLATFORM_KEY, JSON.stringify({ token: "plat-tok", expiresAt: null }));
});

describe("platform channel requests", () => {
  it("lists each request with business, channel, contact and date", async () => {
    const { calls } = mockFetch({ "GET /platform/channel-requests": { body: rows } });
    renderApp("/platform/channel-requests");
    const row = (await screen.findByText("Alpha Foods", { selector: "td" })).closest("tr")!;
    expect(within(row).getByText("Made up app")).toBeInTheDocument();
    expect(within(row).getByText("Made-up Person")).toBeInTheDocument();
    expect(within(row).getByText("person@example.test")).toBeInTheDocument();
    expect(within(row).getByText("Most orders come from there.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Channel requests" }).length).toBeGreaterThan(0);
    expect(calls.find((c) => c.path === "/platform/channel-requests")?.headers).toMatchObject({ Authorization: "Bearer plat-tok" });
  });

  it("says so when nobody has asked yet", async () => {
    mockFetch({ "GET /platform/channel-requests": { body: [] } });
    renderApp("/platform/channel-requests");
    expect(await screen.findByText("No channel requests yet")).toBeInTheDocument();
  });
});
