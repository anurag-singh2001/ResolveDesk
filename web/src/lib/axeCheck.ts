// Development only (S25.0). main.tsx loads this behind import.meta.env.DEV, so neither this file nor
// axe-core reaches the production build. In the browser console: await __axeCheck()
import axe from "axe-core";
import type { ContextObject, NodeResult, Result } from "axe-core";

export type AxeTheme = "light" | "dark";

export interface AxeFinding {
  rule: string;
  impact: string;
  target: string;
  /** Contrast rules only: what was measured, and what is needed. */
  contrast?: number;
  required?: number;
}

export interface AxeThemeReport {
  theme: AxeTheme;
  violations: AxeFinding[];
  /** axe could not decide, for example text over a blurred background. Check these by eye. */
  needsReview: AxeFinding[];
  rulesPassed: number;
}

export interface AxeReport {
  path: string;
  width: number;
  themes: AxeThemeReport[];
}

export interface AxeCheckOptions {
  /** Default: both. */
  themes?: AxeTheme[];
  /** CSS selector for one part of the page. Default: the whole page. */
  include?: string;
}

declare global {
  interface Window {
    __axeCheck?: (options?: AxeCheckOptions) => Promise<AxeReport>;
  }
}

function finding(rule: Result, node: NodeResult): AxeFinding {
  const data = [...node.any, ...node.all, ...node.none].find((c) => c.data?.contrastRatio !== undefined)?.data;
  return {
    rule: rule.id,
    impact: node.impact ?? rule.impact ?? "unknown",
    target: node.target.flat().join(" "),
    ...(data && { contrast: data.contrastRatio, required: parseFloat(data.expectedContrastRatio) }),
  };
}

const flatten = (results: Result[]) => results.flatMap((r) => r.nodes.map((n) => finding(r, n)));

let running = false;

/** Checks the page as it is now, in each theme. Only the class on <html> changes, and it is put back:
 * the saved theme choice is never touched. */
export async function runAxe({ themes = ["light", "dark"], include }: AxeCheckOptions = {}): Promise<AxeReport> {
  if (running) throw new Error("An axe check is already running on this page.");
  running = true;
  const root = document.documentElement;
  const wasDark = root.classList.contains("dark");
  // Colours fade between themes; a half-finished fade would give a wrong contrast.
  const still = document.createElement("style");
  still.textContent = "*, *::before, *::after { transition: none !important; animation: none !important; }";
  document.head.append(still);
  try {
    const reports: AxeThemeReport[] = [];
    for (const theme of themes) {
      root.classList.toggle("dark", theme === "dark");
      await new Promise((done) => setTimeout(done, 50)); // not a frame: those stop in a background tab
      const context: ContextObject | Document = include ? { include: [include] } : document;
      const result = await axe.run(context, { resultTypes: ["violations", "incomplete"] });
      reports.push({
        theme,
        violations: flatten(result.violations),
        needsReview: flatten(result.incomplete),
        rulesPassed: result.passes.length,
      });
    }
    return { path: location.pathname + location.search, width: window.innerWidth, themes: reports };
  } finally {
    root.classList.toggle("dark", wasDark);
    still.remove();
    running = false;
  }
}

export function installAxeCheck(): void {
  window.__axeCheck = runAxe;
}
