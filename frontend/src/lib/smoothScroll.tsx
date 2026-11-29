import Lenis from "lenis";
import { createContext, useCallback, useContext, useEffect, useRef, type ReactNode } from "react";

/**
 * Smooth page scrolling with Lenis, for long pages such as Home.
 *
 * - Off when the user prefers reduced motion: the page scrolls natively.
 * - Nested scroll areas (chat, form preview) opt out with data-lenis-prevent.
 * - scrollTo() works with or without Lenis, so callers do not care.
 */

interface SmoothScroll {
  scrollTo: (target: string | HTMLElement | number, offset?: number, immediate?: boolean) => void;
}

const SmoothScrollContext = createContext<SmoothScroll>({
  scrollTo: (target) => {
    if (typeof target === "number") window.scrollTo({ top: target });
    else (typeof target === "string" ? document.querySelector(target) : target)?.scrollIntoView();
  },
});

export function SmoothScrollProvider({ children, enabled = true }: { children: ReactNode; enabled?: boolean }) {
  const lenisRef = useRef<Lenis | null>(null);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (!enabled || reduce.matches) return;
    const lenis = new Lenis({ lerp: 0.1, smoothWheel: true, autoRaf: true });
    lenisRef.current = lenis;
    return () => {
      lenis.destroy();
      lenisRef.current = null;
    };
  }, [enabled]);

  const scrollTo = useCallback<SmoothScroll["scrollTo"]>((target, offset = -72, immediate = false) => {
    const lenis = lenisRef.current;
    if (lenis) {
      lenis.scrollTo(target, { offset, immediate });
      return;
    }
    if (typeof target === "number") {
      window.scrollTo({ top: target });
      return;
    }
    const el = typeof target === "string" ? document.querySelector<HTMLElement>(target) : target;
    if (el) window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY + offset });
  }, []);

  return <SmoothScrollContext.Provider value={{ scrollTo }}>{children}</SmoothScrollContext.Provider>;
}

export const useSmoothScroll = () => useContext(SmoothScrollContext);
