import { describe, expect, it } from "vitest";
import { CHECK_LABELS, EXPIRED_TEXT, checkLabel, durationLabel, isExpired, isPassFailCheck, orderSourceLabel } from "./approvalLabels";
import { channelLabel } from "./format";

describe("approval labels", () => {
  it("maps every key the server sends to plain words", () => {
    for (const key of [
      "fair_use_ok", "needs_hq", "voucher_uplifted", "amount_paise", "value_paise", "order_total_paise",
      "max_by_percent_paise", "refundable_paise", "voucher_max_paise", "replaces_refund_paise",
      "voucher_replacement_cap_paise", "voucher_uplifts_90d", "fair_use_grants_30d", "fair_use_max_grants_30d", "points",
    ]) {
      const label = checkLabel(key);
      expect(label).not.toContain("_");
      expect(Object.keys(CHECK_LABELS)).toContain(key); // a written label, not the fallback
    }
    expect(checkLabel("needs_hq")).toBe("Needs HQ approval");
  });

  it("title-cases an unknown key and drops a paise suffix", () => {
    expect(checkLabel("refund_cap_ok")).toBe("Refund Cap Ok");
    expect(checkLabel("some_new_limit_paise")).toBe("Some New Limit");
  });

  it("treats needs_* and descriptive flags as facts, not pass/fail", () => {
    expect(isPassFailCheck("fair_use_ok", true)).toBe(true);
    expect(isPassFailCheck("needs_hq", false)).toBe(false);
    expect(isPassFailCheck("voucher_uplifted", false)).toBe(false);
    expect(isPassFailCheck("amount_paise", 100)).toBe(false);
  });

  it("names the order channel, with a fallback", () => {
    expect(orderSourceLabel("delivery_app")).toBe("Own delivery app");
    expect(orderSourceLabel("pos")).toBe("In store");
    expect(orderSourceLabel("zomato")).toBe("Zomato");
    expect(channelLabel("ondc")).toBe("ONDC"); // an acronym, not "Ondc"
    expect(orderSourceLabel("new_channel")).toBe(channelLabel("new_channel"));
    expect(orderSourceLabel(null)).toBeNull();
  });

  it("formats the configured validity", () => {
    expect(durationLabel(240)).toBe("4 hours");
    expect(durationLabel(60)).toBe("1 hour");
    expect(durationLabel(90)).toBe("1 hour 30 minutes");
    expect(durationLabel(45)).toBe("45 minutes");
  });

  it("says expired only once the server's time has passed", () => {
    const now = Date.parse("2026-12-25T10:00:00Z");
    expect(isExpired("2026-12-25T09:59:59Z", now)).toBe(true);
    expect(isExpired("2026-12-25T10:00:01Z", now)).toBe(false);
    expect(isExpired(null, now)).toBe(false);
    expect(EXPIRED_TEXT).toBe("Expired, needs a fresh decision");
  });
});
