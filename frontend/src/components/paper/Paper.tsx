import type { CSSProperties, ReactNode } from "react";
import { Scissors } from "lucide-react";

import { cx } from "@/lib/cx";
import { useI18n } from "@/i18n";
import { Reveal } from "@/components/ui/Reveal";

/*
 * Paperwork primitives: the materials of a bank form, used as the page's
 * design language. Styles live in styles/paper.css.
 */

/** SVG filters used by .stamp. Render once per page. */
export function PaperDefs() {
  return (
    <svg aria-hidden="true" width="0" height="0" className="absolute">
      <filter id="bs-ink" x="-5%" y="-10%" width="110%" height="120%">
        {/* Speckled ink: knock small holes out of the stamp, like a worn rubber face. */}
        <feTurbulence type="fractalNoise" baseFrequency="1.1" numOctaves="2" seed="4" result="grain" />
        <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -2.6 0 0 0 2.05" result="speckle" />
        <feComposite in="SourceGraphic" in2="speckle" operator="in" result="inked" />
        {/* Slightly uneven edges. */}
        <feTurbulence type="fractalNoise" baseFrequency="0.045" numOctaves="2" seed="9" result="warp" />
        <feDisplacementMap in="inked" in2="warp" scale="2.5" xChannelSelector="R" yChannelSelector="G" />
      </filter>
    </svg>
  );
}

export type StampTone = "danger" | "ok" | "pen" | "warn" | "muted";

/**
 * A rubber stamp. With `thump`, it lands when its section scrolls into view
 * (or at once with `now`). `r` is the rotation in degrees, `d` the delay in ms.
 */
export function Stamp({
  children,
  tone = "danger",
  r = -6,
  d = 0,
  thump = false,
  now = false,
  className,
  style,
}: {
  children: ReactNode;
  tone?: StampTone;
  r?: number;
  d?: number;
  thump?: boolean;
  now?: boolean;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <span
      className={cx("stamp", tone !== "danger" && `stamp-${tone}`, thump && "thump", thump && now && "now", className)}
      style={{ ...style, "--r": `${r}deg`, "--d": `${d}ms` } as CSSProperties}
    >
      {children}
    </span>
  );
}

/* Hand-drawn pen strokes. Each path uses pathLength="1" so .draw can animate it. */
const SCRIBBLES = {
  underline: { box: "0 0 300 28", paths: ["M4 18 C 70 6, 150 4, 220 9 S 286 16, 296 10", "M18 24 C 100 15, 200 15, 284 19"] },
  circle: { box: "0 0 220 90", paths: ["M168 12 C 92 -2, 10 14, 8 44 C 6 74, 96 90, 170 76 C 214 66, 220 30, 150 14 C 120 8, 98 9, 80 12"] },
  arrow: { box: "0 0 120 60", paths: ["M8 52 C 30 16, 70 6, 108 18", "M92 6 L110 18 L94 32"] },
  signature: {
    box: "0 0 340 120",
    paths: [
      "M14 84 C 26 30, 48 12, 56 38 C 64 66, 42 100, 36 84 C 30 64, 70 34, 92 54 C 104 66, 96 86, 114 74 C 130 62, 132 42, 146 54 C 158 64, 154 82, 172 70 C 190 56, 198 30, 210 46 C 222 62, 214 86, 234 72 C 252 58, 262 50, 276 62 C 286 70, 298 76, 320 48",
      "M62 100 C 140 90, 236 92, 330 86",
    ],
  },
  check: { box: "0 0 60 50", paths: ["M6 26 L22 42 L54 6"] },
} as const;

export type ScribbleKind = keyof typeof SCRIBBLES;

/**
 * A pen stroke. Add `draw` to draw it when its section scrolls into view,
 * or `draw now` to draw it at once. It stretches to its box.
 */
export function Scribble({
  kind,
  className,
  width = 3,
  draw = true,
  now = false,
  d = 0,
  dur = 1,
}: {
  kind: ScribbleKind;
  className?: string;
  width?: number;
  draw?: boolean;
  now?: boolean;
  d?: number;
  dur?: number;
}) {
  const s = SCRIBBLES[kind];
  return (
    <svg
      aria-hidden="true"
      viewBox={s.box}
      preserveAspectRatio="none"
      className={cx("pointer-events-none overflow-visible", draw && "draw", draw && now && "now", className)}
      style={{ "--d": `${d}s`, "--dur": `${dur}s` } as CSSProperties}
      fill="none"
      stroke="currentColor"
      strokeWidth={width}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {s.paths.map((p) => (
        <path key={p} d={p} pathLength={1} vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  );
}

/** Bars of a voice waveform. `on` sets them moving. */
export function Waveform({ on, bars = 28, className }: { on: boolean; bars?: number; className?: string }) {
  return (
    <span aria-hidden="true" data-on={on || undefined} className={cx("wave", className)}>
      {Array.from({ length: bars }, (_, i) => {
        // A fixed, natural-looking height pattern (no randomness, so renders are stable).
        const h = 0.35 + 0.65 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.6));
        return <i key={i} style={{ "--i": i, "--h": h.toFixed(2) } as CSSProperties} />;
      })}
    </span>
  );
}

/**
 * Section header styled as a part of a bank form: a solid bar with
 * "PART A", the topic, a dotted leader and the part number, then a big title.
 */
export function PartHeader({
  part,
  index,
  total,
  kicker,
  title,
  lede,
  compact = false,
  className,
}: {
  part: string;
  index: number;
  total: number;
  kicker: string;
  title: string;
  lede?: string;
  compact?: boolean;
  className?: string;
}) {
  const { m, digits } = useI18n();
  return (
    <Reveal className={cx(compact ? "mb-8" : "mb-14 md:mb-20", className)}>
      <div className="flex items-stretch border-y-[1.5px] border-ink text-[.82rem]">
        <span className="flex items-center gap-1.5 bg-ink px-3 py-1.5 font-semibold text-bg">
          {m.paper.part} <span className="font-mono">{part}</span>
        </span>
        <span className="flex items-center px-3 font-semibold">{kicker}</span>
        <span aria-hidden="true" className="mx-1 flex-1 self-center border-b-[1.5px] border-dotted border-ink/35" />
        <span className="flex items-center px-1 font-mono text-ink-3">
          {digits(String(index).padStart(2, "0"))}/{digits(String(total).padStart(2, "0"))}
        </span>
      </div>
      <div className={cx("grid gap-6", compact ? "mt-5" : "mt-8 lg:grid-cols-[1.35fr_1fr] lg:items-end lg:gap-12")}>
        <h2 className={cx("font-bold leading-[1.02] tracking-[-0.015em]", compact ? "text-[clamp(2rem,3.8vw,3.1rem)]" : "max-w-[17ch] text-[clamp(2.4rem,5.4vw,4.6rem)]")}>{title}</h2>
        {lede && <p className={cx("max-w-[46ch] text-[1.12rem] leading-relaxed text-ink-2", !compact && "lg:justify-self-end")}>{lede}</p>}
      </div>
    </Reveal>
  );
}

/** A dashed tear line with scissors, as on a counterfoil. */
export function Perforation({ label, className }: { label?: string; className?: string }) {
  return (
    <div className={cx("page-x flex items-center gap-3 text-ink-3", className)}>
      <Scissors size={18} aria-hidden="true" className="-scale-x-100" />
      <span aria-hidden="true" className="h-0 flex-1 border-t-2 border-dashed border-ink/30" />
      {label && <span className="label-caps">{label}</span>}
    </div>
  );
}

/** Today's date in little comb boxes: DD MM YYYY. */
export function DateComb({ className }: { className?: string }) {
  const d = new Date();
  const s = `${String(d.getDate()).padStart(2, "0")}${String(d.getMonth() + 1).padStart(2, "0")}${d.getFullYear()}`;
  return (
    <span className={cx("inline-flex items-center gap-1 font-mono text-[.78rem] font-semibold text-ink", className)} aria-label={`${s.slice(0, 2)}/${s.slice(2, 4)}/${s.slice(4)}`}>
      {[s.slice(0, 2), s.slice(2, 4), s.slice(4)].map((g, gi) => (
        <span key={gi} className="flex">
          {g.split("").map((c, i) => (
            <span key={i} className="grid h-6 w-[1.1rem] place-items-center border-[1.2px] border-l-0 border-current first:border-l-[1.2px]">{c}</span>
          ))}
        </span>
      ))}
    </span>
  );
}
