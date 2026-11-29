import { cx } from "@/lib/cx";

/**
 * A slow, endless row of labels. The list is drawn twice and the track moves
 * by half its width, so the loop is seamless. It pauses on hover, and the
 * global reduced-motion rule stops it. The copy is hidden from screen readers.
 */
export function Marquee({
  items,
  className,
  itemClassName = "font-display text-xl font-semibold",
  separator = true,
  separatorClassName = "bg-coral",
}: {
  items: string[];
  className?: string;
  itemClassName?: string;
  separator?: boolean;
  separatorClassName?: string;
}) {
  const row = (hidden: boolean) => (
    <ul aria-hidden={hidden || undefined} className="flex shrink-0 items-center gap-10 pr-10">
      {items.map((t, i) => (
        <li key={i} className={cx("flex items-center gap-10 whitespace-nowrap", itemClassName)}>
          {t}
          {separator && <span aria-hidden="true" className={cx("inline-block h-2.5 w-2.5 rotate-45", separatorClassName)} />}
        </li>
      ))}
    </ul>
  );
  return (
    <div className={cx("group overflow-hidden [mask-image:linear-gradient(90deg,transparent,#000_8%,#000_92%,transparent)]", className)}>
      <div className="flex w-max animate-marquee group-hover:[animation-play-state:paused]">
        {row(false)}
        {row(true)}
      </div>
    </div>
  );
}
