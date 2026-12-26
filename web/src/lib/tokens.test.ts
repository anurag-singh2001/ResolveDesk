import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Greys only: for oklch(L 0 0), relative luminance is L cubed. The colours are checked by axe in a browser.
const css = readFileSync("src/index.css", "utf8");
const block = (from: string) => css.slice(css.indexOf(from), css.indexOf("\n}", css.indexOf(from)));
const themes = { light: block(":root {"), dark: block(".dark {") };

function grey(theme: keyof typeof themes, name: string): number {
  const m = new RegExp(`--${name}: oklch\\(([\\d.]+) 0 0\\);`).exec(themes[theme]);
  if (!m) throw new Error(`--${name} is not a solid grey in ${theme}`);
  return Number(m[1]) ** 3;
}

function contrast(theme: keyof typeof themes, a: string, b: string): number {
  const [hi, lo] = [grey(theme, a), grey(theme, b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe.each(["light", "dark"] as const)("%s tokens", (theme) => {
  it.each(["background", "card"])("form edges and the focus ring stand out from the %s", (surface) => {
    expect(contrast(theme, "input", surface)).toBeGreaterThanOrEqual(3);
    expect(contrast(theme, "ring", surface)).toBeGreaterThanOrEqual(3);
  });
  it.each(["background", "card", "muted"])("text is readable on the %s", (surface) => {
    expect(contrast(theme, "foreground", surface)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(theme, "muted-foreground", surface)).toBeGreaterThanOrEqual(4.5);
  });
});

it("motion lasts 150 to 300 ms", () => {
  const times = [...css.matchAll(/--motion-\w+: (\d+)ms/g)].map((m) => Number(m[1]));
  expect(times).toHaveLength(3);
  expect(times.every((t) => t >= 150 && t <= 300)).toBe(true);
});
