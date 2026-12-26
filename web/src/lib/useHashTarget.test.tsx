import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { hashId } from "./useHashTarget";

describe("hash targets from home-page links", () => {
  it("reads a plain or encoded id and ignores a malformed one", () => {
    expect(hashId("#signal-s-1")).toBe("signal-s-1");
    expect(hashId("#request-a%20b")).toBe("request-a b");
    expect(hashId("")).toBe("");
    expect(hashId("#%E0%A4")).toBe("");
    expect(hashId("#%")).toBe("");
  });

  it("still renders the page when the hash is malformed", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /data-requests/queue": {
        body: {
          target_days: 30,
          truncated: false,
          items: [
            { id: "r-1", kind: "erasure", customer_ref: "C0****42", status: "pending_approval", stage: "received", received_at: "2026-10-01T10:00:00Z", target_at: "2026-10-31T10:00:00Z", days_left: 4, overdue: false, deferred_until: null, reason_code: null, reason: null },
          ],
        },
      },
    });
    renderApp("/privacy-requests#%E0%A4");
    const row = (await screen.findByText("C0****42")).closest("tr")!;
    expect(row.className).not.toContain("outline");
  });
});
