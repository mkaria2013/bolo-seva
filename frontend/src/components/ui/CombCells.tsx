import { cx } from "@/lib/cx";

/**
 * A row of character boxes, like the "one letter per box" fields on bank forms.
 * New characters drop in one after another (a CSS animation, so they always end visible).
 */
export function CombCells({
  text,
  cells,
  className,
  cellClassName,
  stepMs = 70,
}: {
  text: string;
  cells: number;
  className?: string;
  cellClassName?: string;
  stepMs?: number;
}) {
  return (
    <div
      className={cx("grid border-l-[1.2px] border-sheet-ink bg-sheet", className)}
      style={{ gridTemplateColumns: `repeat(${cells}, minmax(0, 1fr))` }}
      role="img"
      aria-label={text || "empty boxes"}
    >
      {Array.from({ length: cells }, (_, i) => {
        const ch = text[i] && text[i] !== " " ? text[i] : "";
        return (
          <span
            key={i}
            className={cx("grid aspect-[3/4] min-w-0 place-items-center overflow-hidden border-[1.2px] border-l-0 border-sheet-ink font-mono font-semibold text-pen", cellClassName)}
          >
            {ch && (
              // Keyed on the character, so a new letter re-runs the ink animation.
              <span key={ch + i} className="ink-in" style={{ animationDelay: `${i * stepMs}ms` }}>
                {ch}
              </span>
            )}
          </span>
        );
      })}
    </div>
  );
}
