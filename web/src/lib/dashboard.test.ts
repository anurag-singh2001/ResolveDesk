import { describe, expect, it } from "vitest";
import { bucketRateText, formatTenths, plottedRate, sampleMetricText, tooFewText } from "./dashboard";

describe("sample-size helpers", () => {
  it("formats tenths of a percent with integer maths", () => {
    expect(formatTenths(0)).toBe("0.0%");
    expect(formatTenths(23)).toBe("2.3%");
    expect(formatTenths(1000)).toBe("100.0%");
  });

  it("follows the quality view's states and never shows a percentage under the floor", () => {
    expect(sampleMetricText({ state: "measured", numerator: 38, denominator: 42, percent_tenths: 905, label: "" })).toBe("90.5% (n = 42)");
    expect(sampleMetricText({ state: "zero", numerator: 0, denominator: 40, percent_tenths: 0, label: "" })).toBe("0.0% (n = 40)");
    expect(sampleMetricText({ state: "low_sample", numerator: 12, denominator: 12, percent_tenths: null, label: "" })).toBe(tooFewText(12));
    expect(tooFewText(12)).toBe("Too few cases to judge (n = 12)");
    expect(sampleMetricText({ state: "unknown", numerator: null, denominator: null, percent_tenths: null, label: "" })).toBe("No data");
    expect(sampleMetricText({ state: "not_applicable", numerator: null, denominator: null, percent_tenths: null, label: "" })).toBe("N/A");
  });

  it("treats a bucket under the floor as a gap and as too few", () => {
    expect(bucketRateText(10000, 12, 30)).toBe("Too few cases to judge (n = 12)");
    expect(bucketRateText(9048, 42, 30)).toBe("90.48% (n = 42)");
    expect(bucketRateText(null, 0, 30)).toBe("No data");
    expect(plottedRate(10000, 12, 30)).toBeNull();
    expect(plottedRate(9048, 30, 30)).toBe(9048);
    expect(plottedRate(null, 50, 30)).toBeNull();
  });
});
