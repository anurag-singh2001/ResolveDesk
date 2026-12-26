/** @type {import('tailwindcss').Config} */
// ChaiUI on Tailwind 3: colours come from CSS variables in src/index.css (:root light, .dark).

// Tailwind 3 silently drops `bg-primary/75` when the colour is a bare var(). This keeps the plain
// class as var(--x) and gives the see-through one a real value.
const token = (name) => ({ opacityValue }) =>
  opacityValue === undefined || String(opacityValue).startsWith("var(")
    ? `var(${name})`
    : `color-mix(in oklab, var(${name}) ${Number(opacityValue) * 100}%, transparent)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Manrope", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Noto Sans Devanagari", "Nirmala UI", "Mangal", "sans-serif"],
        montserrat: ["Montserrat", "ui-sans-serif", "system-ui", "sans-serif"],
        brand: ["Onest", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["Geist Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        background: token("--background"),
        foreground: token("--foreground"),
        card: { DEFAULT: token("--card"), foreground: token("--card-foreground") },
        primary: { DEFAULT: token("--primary"), foreground: token("--primary-foreground") },
        secondary: { DEFAULT: token("--secondary"), foreground: token("--secondary-foreground") },
        muted: { DEFAULT: token("--muted"), foreground: token("--muted-foreground") },
        destructive: token("--destructive"),
        border: token("--border"),
        input: token("--input"),
        ring: token("--ring"),
        brand: token("--brand"),
        highlight: token("--highlight"),
        "card-edge": token("--card-edge"),
        skeleton: token("--skeleton"),
      },
      // Named by purpose; the values live in src/index.css.
      spacing: {
        page: "var(--space-page)",
        section: "var(--space-section)",
        card: "var(--space-card)",
        row: "var(--space-row)",
        control: "var(--space-control)",
      },
      fontSize: {
        "page-title": ["var(--text-page-title)", "2rem"],
        "section-title": ["var(--text-section-title)", "1.75rem"],
        body: ["var(--text-body)", "1.25rem"],
        caption: ["var(--text-caption)", "1rem"],
      },
      zIndex: {
        header: "var(--layer-header)",
        popover: "var(--layer-popover)",
        notice: "var(--layer-notice)",
        "skip-link": "var(--layer-skip-link)",
      },
      transitionDuration: {
        fast: "var(--motion-fast)",
        base: "var(--motion-base)",
        slow: "var(--motion-slow)",
      },
      borderColor: { DEFAULT: "var(--border)" },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
        xl: "calc(var(--radius) + 4px)",
      },
    },
  },
  plugins: [],
};
