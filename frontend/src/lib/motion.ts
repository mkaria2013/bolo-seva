import type { Transition, Variants } from "motion/react";

/**
 * Shared motion presets, so every page moves the same way.
 * Physical properties (x, y, scale) use springs; opacity uses short tweens.
 * Motion honours prefers-reduced-motion through <MotionConfig reducedMotion="user"> in App.
 */

export const spring: Transition = { type: "spring", stiffness: 260, damping: 30, mass: 0.9 };
export const springSoft: Transition = { type: "spring", stiffness: 140, damping: 22 };
export const easeOut: Transition = { duration: 0.5, ease: [0.22, 1, 0.36, 1] };

/** Fade and rise into place. Use with whileInView for scroll reveals. */
export const fadeUp: Variants = {
  hidden: { opacity: 0, y: 24 },
  show: { opacity: 1, y: 0, transition: { ...easeOut, duration: 0.6 } },
};

/** A parent that reveals its children one after another. */
export const stagger = (gap = 0.08, delay = 0): Variants => ({
  hidden: {},
  show: { transition: { staggerChildren: gap, delayChildren: delay } },
});

/** One character dropping into a form box, like ink. */
export const inkIn: Variants = {
  hidden: { opacity: 0, scale: 1.6 },
  show: { opacity: 1, scale: 1, transition: { duration: 0.22, ease: [0.22, 1, 0.36, 1] } },
};

/** Chat bubbles and cards entering the conversation. */
export const bubbleIn: Variants = {
  hidden: { opacity: 0, y: 10, scale: 0.98 },
  show: { opacity: 1, y: 0, scale: 1, transition: spring },
  exit: { opacity: 0, transition: { duration: 0.15 } },
};

/** Viewport options for scroll reveals: trigger once, a little before fully visible. */
export const inViewOnce = { once: true, amount: 0.2 } as const;
