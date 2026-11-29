import type { Config } from "tailwindcss";

/** A colour backed by a CSS variable in src/styles/tokens.css, with opacity support. */
const token = (name: string) => `rgb(var(--c-${name}) / <alpha-value>)`;

const colors = [
  "navy", "cream", "coral",
  "bg", "surface", "surface-2", "ink", "ink-2", "ink-3", "line", "ink-deep", "sky", "sky-ink", "manila",
  "band", "band-2", "band-fg", "band-muted",
  "now", "now-soft", "ok", "ok-soft", "warn", "warn-soft", "danger", "danger-soft",
  "sheet", "sheet-ink", "pen",
] as const;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: Object.fromEntries(colors.map((c) => [c, token(c)])),
      fontFamily: {
        display: ['"Baloo Bhai 2"', '"Mukta Vaani"', '"Noto Sans Devanagari"', "system-ui", "sans-serif"],
        body: ['"Mukta Vaani"', '"Noto Sans Devanagari"', "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "Consolas", "monospace"],
      },
      borderRadius: { card: "var(--radius)" },
      boxShadow: {
        card: "0 1px 2px rgb(var(--c-navy) / .06), 0 12px 32px rgb(var(--c-navy) / .08)",
        lift: "0 2px 4px rgb(var(--c-navy) / .08), 0 24px 48px rgb(var(--c-navy) / .14)",
      },
      maxWidth: { page: "1200px" },
      transitionTimingFunction: { out: "var(--ease-out)" },
      keyframes: {
        marquee: { from: { transform: "translateX(0)" }, to: { transform: "translateX(-50%)" } },
        ring: { from: { transform: "scale(.9)", opacity: ".9" }, to: { transform: "scale(1.3)", opacity: "0" } },
        blink: { "50%": { opacity: ".25" } },
      },
      animation: {
        marquee: "marquee 38s linear infinite",
        ring: "ring 1.1s ease-out infinite",
        blink: "blink 1.2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
