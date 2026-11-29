import { PenLine } from "lucide-react";

import { cx } from "@/lib/cx";

/** One sheet in the stack: a title rule and rows of form boxes. */
function Sheet({ className, filled = false }: { className?: string; filled?: boolean }) {
  const rows = [16, 8, 10, 12];
  const text = ["RAMESHBHAI PATEL", "17041991", "9876543210", ""];
  return (
    <div className={cx("absolute inset-0 rounded-lg bg-sheet p-4 shadow-lift ring-1 ring-black/5", className)}>
      <div className="mb-3 h-2.5 w-2/3 rounded bg-sheet-ink/80" />
      <div className="mb-4 h-1.5 w-1/2 rounded bg-sheet-ink/25" />
      <div className="grid gap-3">
        {rows.map((n, r) => (
          <div key={r} className="grid gap-1">
            <div className="h-1.5 w-1/4 rounded bg-sheet-ink/30" />
            <div className="flex">
              {Array.from({ length: n }, (_, i) => (
                <span key={i} className="grid h-5 w-4 place-items-center border border-l-0 border-sheet-ink/70 font-mono text-[.55rem] font-semibold text-pen first:border-l">
                  {filled ? (text[r]?.[i] ?? "").replace(" ", "") : ""}
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-4 h-10 w-1/2 rounded border border-dashed border-sheet-ink/40" />
    </div>
  );
}

/** A small stack of bank forms: two blank behind, the front one filled and stamped. */
export function FormStack({ className }: { className?: string }) {
  return (
    <div className={cx("relative aspect-[4/5] w-[300px] shrink-0", className)} role="img" aria-label="A stack of bank forms; the top one is filled in block capitals">
      <Sheet className="rotate-[-8deg] translate-x-[-6%] opacity-70" />
      <Sheet className="rotate-[5deg] translate-x-[5%] opacity-85" />
      <Sheet filled className="rotate-[-1.5deg]" />
      <span className="absolute right-4 top-1/3 rotate-[-10deg] rounded-md border-[3px] border-ok px-2.5 py-0.5 font-mono text-sm font-bold uppercase tracking-wider text-ok">✓ Ready</span>
      <span className="absolute -bottom-4 -right-4 grid h-14 w-14 rotate-12 place-items-center rounded-2xl bg-coral text-navy shadow-lift">
        <PenLine size={26} />
      </span>
    </div>
  );
}
