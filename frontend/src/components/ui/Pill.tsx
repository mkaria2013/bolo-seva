import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

export type Tone = "neutral" | "ok" | "warn" | "danger" | "now" | "off";

const TONE: Record<Tone, string> = {
  neutral: "border border-line bg-surface text-ink-2",
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  danger: "bg-danger-soft text-danger",
  now: "bg-now-soft text-now",
  off: "border border-dashed border-line text-ink-3",
};

/** A small status label. Status is shown by tone and text, never by colour alone. */
export function Pill({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[.8rem] font-medium", TONE[tone], className)}>
      {children}
    </span>
  );
}

/** A slightly rotated rubber-stamp label for figures that still need checking. */
export function Stamp({ children }: { children: ReactNode }) {
  return (
    <span className="inline-block w-fit justify-self-start -rotate-2 rounded-[3px] border-[1.5px] border-danger px-1.5 font-mono text-[.68rem] font-semibold uppercase tracking-wider text-danger">
      {children}
    </span>
  );
}
