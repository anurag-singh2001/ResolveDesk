import { describe, expect, it } from "vitest";
import { canOpen } from "./roles";

describe("canOpen: where a person may land after signing in", () => {
  it("keeps customers on their own pages and away from staff pages", () => {
    for (const p of ["/orders", "/orders/abc", "/orders/abc/report", "/privacy", "/privacy/export", "/cases/x", "/policies", "/help"]) {
      expect(canOpen(p, "customer"), p).toBe(true);
    }
    for (const p of ["/queue", "/approvals/x", "/dashboard", "/segments", "/insights", "/demo", "/privacy-requests", "/growth"]) {
      expect(canOpen(p, "customer"), p).toBe(false);
    }
  });

  it("keeps staff away from customer-only pages", () => {
    for (const role of ["location_manager", "franchisee_owner", "hq_owner"]) {
      expect(canOpen("/orders/abc", role)).toBe(false);
      expect(canOpen("/privacy", role)).toBe(false);
      expect(canOpen("/queue", role)).toBe(true);
      expect(canOpen("/cases/x", role)).toBe(true);
    }
  });

  it("follows role and feature rules for HQ, insights and growth pages", () => {
    expect(canOpen("/demo", "hq_owner")).toBe(true);
    expect(canOpen("/demo", "location_manager")).toBe(false);
    expect(canOpen("/privacy-requests", "franchisee_owner")).toBe(false);
    expect(canOpen("/insights", "franchisee_owner")).toBe(true);
    expect(canOpen("/insights", "location_manager")).toBe(false);
    expect(canOpen("/channels", "hq_owner")).toBe(true);
    expect(canOpen("/channels", "franchisee_owner")).toBe(true);
    expect(canOpen("/channels", "location_manager")).toBe(false);
    expect(canOpen("/channels", "customer")).toBe(false);
    expect(canOpen("/growth", "hq_owner", false)).toBe(false);
    expect(canOpen("/growth", "hq_owner", true)).toBe(true);
    expect(canOpen("/growth/brands", "franchisee_owner", true)).toBe(false);
  });

  it("never sends anyone back to the login page, the root or an unknown path", () => {
    expect(canOpen("/login", "customer")).toBe(false);
    expect(canOpen("/", "hq_owner")).toBe(false);
    expect(canOpen("/nowhere", "hq_owner")).toBe(false);
    expect(canOpen("/orders/a/b/c", "customer")).toBe(false);
  });

  it("ignores query strings and trailing slashes", () => {
    expect(canOpen("/queue?reason=awaiting_approval", "location_manager")).toBe(true);
    expect(canOpen("/orders/", "customer")).toBe(true);
  });
});
