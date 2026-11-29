import { motion, useReducedMotion } from "motion/react";
import { useState, type PointerEvent, type ReactNode } from "react";

import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";

/**
 * A card with a soft spotlight that follows the pointer.
 * The light is a CSS radial gradient driven by two CSS variables, so it costs
 * no animation frames and simply stays off on touch screens.
 */
export function SpotlightCard({ children, className, dark = false }: { children: ReactNode; className?: string; dark?: boolean }) {
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== "mouse") return;
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
    e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
  };
  return (
    <div
      onPointerMove={move}
      className={cx(
        "group/spot relative overflow-hidden rounded-[22px] border p-6 transition-[transform,box-shadow] duration-300 hover:-translate-y-0.5 hover:shadow-lift",
        dark ? "border-band-fg/10 bg-band text-band-fg" : "border-line bg-surface",
        className,
      )}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover/spot:opacity-100"
        style={{
          background: dark
            ? "radial-gradient(380px circle at var(--mx, 50%) var(--my, 50%), rgb(175 192 255 / .16), transparent 60%)"
            : "radial-gradient(380px circle at var(--mx, 50%) var(--my, 50%), rgb(var(--c-coral) / .10), transparent 60%)",
        }}
      />
      <div className="relative h-full">{children}</div>
    </div>
  );
}

/**
 * A card that flips to show its back on hover (mouse) or on tap (touch and keyboard).
 * Both faces are in the DOM, so screen readers read the full content.
 */
export function FlipCard({ front, back, hint, className }: { front: ReactNode; back: ReactNode; hint: string; className?: string }) {
  const reduce = useReducedMotion();
  const [flipped, setFlipped] = useState(false);
  if (reduce) {
    return (
      <div className={cx("grid gap-3 rounded-[20px] border border-line bg-surface p-6", className)}>
        {front}
        {back}
      </div>
    );
  }
  return (
    <button
      type="button"
      aria-pressed={flipped}
      title={hint}
      onClick={() => setFlipped((f) => !f)}
      onPointerEnter={(e) => e.pointerType === "mouse" && setFlipped(true)}
      onPointerLeave={(e) => e.pointerType === "mouse" && setFlipped(false)}
      className={cx("group/flip relative min-h-[210px] w-full text-left [perspective:1000px]", className)}
    >
      <motion.div animate={{ rotateY: flipped ? 180 : 0 }} transition={spring} className="relative h-full min-h-[210px] [transform-style:preserve-3d]">
        <div className="absolute inset-0 grid content-between rounded-[20px] border border-line bg-bg p-6 shadow-card [backface-visibility:hidden]">{front}</div>
        <div className="absolute inset-0 grid content-center rounded-[20px] bg-ink p-6 text-bg [backface-visibility:hidden] [transform:rotateY(180deg)]">{back}</div>
      </motion.div>
    </button>
  );
}
