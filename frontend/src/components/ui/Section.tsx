import type { ReactNode } from "react";

import { cx } from "@/lib/cx";
import { Reveal } from "@/components/ui/Reveal";

/** Background worlds for sections. Alternate them so the page has rhythm. */
export type SectionTone = "cream" | "paper" | "ruled" | "dots" | "mesh" | "sky" | "navy" | "ink";

const TONE: Record<SectionTone, string> = {
  cream: "bg-bg text-ink",
  paper: "bg-surface text-ink",
  ruled: "bg-ruled text-ink",
  dots: "bg-dots text-ink",
  mesh: "bg-mesh text-ink",
  sky: "bg-sky text-ink",
  navy: "bg-band text-band-fg",
  ink: "bg-glow-ink text-band-fg",
};
export const isDarkTone = (t: SectionTone) => t === "navy" || t === "ink";

/** A page section with the standard width, gutter and vertical rhythm. */
export function Section({ id, tone = "cream", className, children }: { id?: string; tone?: SectionTone; className?: string; children: ReactNode }) {
  return (
    <section id={id} className={cx("relative scroll-mt-24 overflow-hidden py-16 sm:py-24 md:py-32", TONE[tone], className)}>
      <div className="page-x relative">{children}</div>
    </section>
  );
}

/** Kicker, title and lede. The kicker carries a small form-box mark. */
export function SectionHeader({
  kicker,
  title,
  lede,
  dark = false,
  align = "left",
  className,
}: {
  kicker: string;
  title: string;
  lede?: string;
  dark?: boolean;
  align?: "left" | "center";
  className?: string;
}) {
  return (
    <Reveal className={cx("mb-10 grid max-w-[60ch] gap-4 md:mb-14", align === "center" && "mx-auto justify-items-center text-center", className)}>
      <span className={cx("label-caps inline-flex w-fit items-center gap-2.5 rounded-full border px-3 py-1", align === "left" && "justify-self-start", dark ? "border-band-fg/15 !text-band-muted" : "border-line bg-surface/70")}>
        <span aria-hidden="true" className="inline-block h-3 w-4 border-[1.5px] border-current" />
        {kicker}
      </span>
      <h2 className="text-[clamp(2.1rem,4.6vw,3.6rem)] font-bold leading-[1.04] tracking-[-0.01em]">{title}</h2>
      {lede && <p className={cx("text-[1.0625rem] leading-relaxed sm:text-[1.12rem]", dark ? "text-band-muted" : "text-ink-2")}>{lede}</p>}
    </Reveal>
  );
}

/** A plain card surface. Use it for one object on a page, not for every block. */
export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx("rounded-card border border-line bg-surface", className)}>{children}</div>;
}
