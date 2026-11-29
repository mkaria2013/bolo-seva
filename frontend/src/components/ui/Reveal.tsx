import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import { cx } from "@/lib/cx";

/**
 * Scroll reveals in CSS, triggered by an IntersectionObserver.
 *
 * Why CSS and not Motion here: content must never stay hidden. CSS
 * animations run on the compositor and always finish visible, even where
 * the requestAnimationFrame loop is throttled (background tabs, low-power
 * phones, screenshot tools). Reduced motion makes them instant (globals.css).
 * Motion is used for interactive animation instead (tabs, chat, buttons).
 */
function useInViewOnce<T extends Element>(rootMargin = "0px 0px -12% 0px") {
  const ref = useRef<T>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { rootMargin },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [rootMargin]);
  return { ref, inView };
}

interface BlockProps {
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  id?: string;
}

/** Fades a block up into place the first time it scrolls into view. */
export function Reveal({ delay = 0, className, style, children, id }: BlockProps & { delay?: number }) {
  const { ref, inView } = useInViewOnce<HTMLDivElement>();
  return (
    <div ref={ref} id={id} data-in={inView || undefined} className={cx("reveal", className)} style={{ ...style, animationDelay: `${delay}s` }}>
      {children}
    </div>
  );
}

/** Reveals its <RevealItem> children one after another (stagger set in globals.css). */
export function RevealGroup({ className, style, children, id, as = "div" }: BlockProps & { as?: "div" | "ul" | "ol" }) {
  const { ref, inView } = useInViewOnce<HTMLElement>();
  const Tag = as;
  return (
    <Tag ref={ref as never} id={id} data-in={inView || undefined} className={cx("reveal-group", className)} style={style}>
      {children}
    </Tag>
  );
}

export function RevealItem({ className, style, children, as = "div" }: BlockProps & { as?: "div" | "li" }) {
  const Tag = as;
  return (
    <Tag className={cx("reveal-item", className)} style={style}>
      {children}
    </Tag>
  );
}
