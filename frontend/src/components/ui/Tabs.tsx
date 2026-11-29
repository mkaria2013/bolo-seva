import { motion } from "motion/react";
import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";

export interface TabItem<K extends string> {
  key: K;
  label: ReactNode;
  badge?: boolean;
}

/**
 * Accessible tabs (role=tablist, arrow-key navigation) with an underline
 * that slides between tabs using a shared Motion layoutId.
 */
export function Tabs<K extends string>({
  items,
  value,
  onChange,
  className,
}: {
  items: TabItem<K>[];
  value: K;
  onChange: (key: K) => void;
  className?: string;
}) {
  const layoutId = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  const onKey = (e: KeyboardEvent, i: number) => {
    const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!dir) return;
    e.preventDefault();
    const next = (i + dir + items.length) % items.length;
    refs.current[next]?.focus();
    onChange(items[next]!.key);
  };

  return (
    <div role="tablist" className={cx("flex border-b border-line bg-surface", className)}>
      {items.map((it, i) => {
        const active = it.key === value;
        return (
          <button
            key={it.key}
            ref={(el) => (refs.current[i] = el)}
            role="tab"
            type="button"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(it.key)}
            onKeyDown={(e) => onKey(e, i)}
            className={cx("relative flex-1 px-2 py-3 text-sm font-semibold transition-colors", active ? "text-ink" : "text-ink-3 hover:text-ink-2")}
          >
            {it.label}
            {it.badge && <span className="ml-1.5 inline-block h-2 w-2 rounded-full bg-warn align-middle" aria-label="!" />}
            {active && <motion.span layoutId={layoutId} transition={spring} className="absolute inset-x-0 -bottom-px h-[3px] bg-now" />}
          </button>
        );
      })}
    </div>
  );
}
