import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";

import { cx } from "@/lib/cx";

/**
 * Small interactive primitives shared by the pages. Each one turns itself off
 * when the user prefers reduced motion, and renders a still, readable version.
 */

/**
 * Cycles through words with a slide-up. The swap is a CSS animation keyed on
 * the word, so the word is always visible even when animation frames are paused.
 */
export function RotatingWord({ words, intervalMs = 2400, className, wordClassName }: { words: string[]; intervalMs?: number; className?: string; wordClassName?: string }) {
  const reduce = useReducedMotion();
  const [i, setI] = useState(0);
  useEffect(() => {
    if (reduce || words.length < 2) return;
    const t = window.setInterval(() => setI((n) => (n + 1) % words.length), intervalMs);
    return () => window.clearInterval(t);
  }, [reduce, words.length, intervalMs]);
  const word = words[i] ?? "";
  const longest = words.reduce((a, b) => (b.length > a.length ? b : a), "");
  return (
    <span className={cx("relative -mt-[0.35em] inline-grid overflow-hidden pb-[0.12em] pt-[0.35em] align-bottom", className)}>
      {/* The longest word sets the width, so the line never jumps. */}
      <span aria-hidden="true" className="invisible col-start-1 row-start-1">{longest}</span>
      <span key={word} className={cx("col-start-1 row-start-1 justify-self-start animate-[wordIn_.55s_var(--ease-out)_both]", wordClassName)}>{word}</span>
    </span>
  );
}

/** Pulls its child gently toward the pointer, like a magnet. */
export function Magnetic({ children, strength = 0.25, className }: { children: ReactNode; strength?: number; className?: string }) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);
  const x = useSpring(0, { stiffness: 220, damping: 18 });
  const y = useSpring(0, { stiffness: 220, damping: 18 });
  const move = (e: PointerEvent) => {
    if (reduce || e.pointerType !== "mouse" || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    x.set((e.clientX - (r.left + r.width / 2)) * strength);
    y.set((e.clientY - (r.top + r.height / 2)) * strength);
  };
  const reset = () => {
    x.set(0);
    y.set(0);
  };
  return (
    <motion.div ref={ref} style={{ x, y }} onPointerMove={move} onPointerLeave={reset} className={cx("inline-block", className)}>
      {children}
    </motion.div>
  );
}

/** Tilts in 3D toward the pointer, with a soft light that follows it. */
export function TiltCard({ children, max = 8, className }: { children: ReactNode; max?: number; className?: string }) {
  const reduce = useReducedMotion();
  const px = useMotionValue(0.5);
  const py = useMotionValue(0.5);
  const rotateX = useSpring(useTransform(py, [0, 1], [max, -max]), { stiffness: 150, damping: 18 });
  const rotateY = useSpring(useTransform(px, [0, 1], [-max, max]), { stiffness: 150, damping: 18 });
  const glowX = useTransform(px, (v) => `${v * 100}%`);
  const glowY = useTransform(py, (v) => `${v * 100}%`);
  const background = useTransform([glowX, glowY], ([gx, gy]) => `radial-gradient(420px circle at ${gx} ${gy}, rgb(255 255 255 / .14), transparent 60%)`);

  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (reduce || e.pointerType !== "mouse") return;
    const r = e.currentTarget.getBoundingClientRect();
    px.set((e.clientX - r.left) / r.width);
    py.set((e.clientY - r.top) / r.height);
  };
  const reset = () => {
    px.set(0.5);
    py.set(0.5);
  };

  return (
    <div style={{ perspective: 1200 }} className={className}>
      <motion.div onPointerMove={move} onPointerLeave={reset} style={reduce ? undefined : { rotateX, rotateY, transformStyle: "preserve-3d" }} className="relative">
        {children}
        {!reduce && <motion.div aria-hidden="true" style={{ background }} className="pointer-events-none absolute inset-0 rounded-[28px]" />}
      </motion.div>
    </div>
  );
}
