import { beforeEach, describe, expect, it, vi } from "vitest";
import { installAxeCheck, runAxe } from "./axeCheck";

const { run } = vi.hoisted(() => ({ run: vi.fn() }));
vi.mock("axe-core", () => ({ default: { run } }));

const contrastRule = {
  id: "color-contrast",
  impact: "serious",
  nodes: [{ impact: "serious", target: ["p.note"], any: [{ data: { contrastRatio: 2.29, expectedContrastRatio: "4.5:1" } }], all: [], none: [] }],
};
const labelRule = { id: "label", impact: "critical", nodes: [{ impact: "critical", target: ["#amt"], any: [{ data: null }], all: [], none: [] }] };

const root = document.documentElement;

beforeEach(() => {
  run.mockReset().mockResolvedValue({ violations: [contrastRule, labelRule], incomplete: [contrastRule], passes: [{}, {}] });
  root.className = "dark";
  localStorage.setItem("resolvedesk.theme", "dark");
});

describe("runAxe", () => {
  it("checks both themes, then puts the page's own back and leaves the saved choice alone", async () => {
    const seen: string[] = [];
    run.mockImplementation(async () => {
      seen.push(root.classList.contains("dark") ? "dark" : "light");
      return { violations: [], incomplete: [], passes: [] };
    });
    const styles = document.head.childElementCount;
    const report = await runAxe();
    expect(seen).toEqual(["light", "dark"]);
    expect(report.themes.map((t) => t.theme)).toEqual(["light", "dark"]);
    expect(root).toHaveClass("dark");
    expect(localStorage.getItem("resolvedesk.theme")).toBe("dark");
    expect(document.head.childElementCount).toBe(styles);
  });

  it("returns compact findings, with the measured contrast", async () => {
    const { themes } = await runAxe({ themes: ["light"] });
    expect(themes[0].violations).toEqual([
      { rule: "color-contrast", impact: "serious", target: "p.note", contrast: 2.29, required: 4.5 },
      { rule: "label", impact: "critical", target: "#amt" },
    ]);
    expect(themes[0].needsReview).toHaveLength(1);
    expect(themes[0].rulesPassed).toBe(2);
  });

  it("puts the theme back when axe fails, and can run again", async () => {
    run.mockRejectedValueOnce(new Error("axe broke"));
    await expect(runAxe({ themes: ["light"] })).rejects.toThrow("axe broke");
    expect(root).toHaveClass("dark");
    await expect(runAxe()).resolves.toBeDefined();
  });

  it("refuses to run twice at once", async () => {
    const first = runAxe();
    await expect(runAxe()).rejects.toThrow("already running");
    await first;
    expect(root).toHaveClass("dark");
  });

  it("is offered on window", () => {
    installAxeCheck();
    expect(window.__axeCheck).toBe(runAxe);
  });
});
