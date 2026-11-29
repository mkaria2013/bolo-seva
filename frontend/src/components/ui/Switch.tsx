import { motion } from "motion/react";
import { useId } from "react";

import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";

/** An on/off switch built on a real checkbox, so it works with keyboard and screen readers. */
export function Switch({
  checked,
  onChange,
  label,
  hideLabelOnSmall = false,
  className,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  hideLabelOnSmall?: boolean;
  className?: string;
}) {
  const id = useId();
  return (
    <label htmlFor={id} className={cx("relative inline-flex cursor-pointer items-center gap-2 text-sm", className)} title={label}>
      <input id={id} type="checkbox" role="switch" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span
        aria-hidden="true"
        className={cx(
          "flex h-[22px] w-10 items-center rounded-full p-[3px] transition-colors peer-focus-visible:outline peer-focus-visible:outline-[3px] peer-focus-visible:outline-offset-2 peer-focus-visible:outline-now",
          checked ? "justify-end bg-ok" : "justify-start bg-ink-3/40",
        )}
      >
        <motion.span layout transition={spring} className="h-4 w-4 rounded-full bg-white shadow" />
      </span>
      <span className={cx(hideLabelOnSmall && "max-md:sr-only")}>{label}</span>
    </label>
  );
}
