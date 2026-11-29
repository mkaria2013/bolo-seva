import { cx } from "@/lib/cx";

/** The Bolo Seva mark: two form boxes, the second one filled. */
export function Logo({ withWordmark = true, className }: { withWordmark?: boolean; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-2.5", className)}>
      <span aria-hidden="true" className="grid grid-cols-2 gap-0.5">
        <span className="grid h-5 w-4 place-items-center border-[1.5px] border-current font-mono text-[10px] font-bold">B</span>
        <span className="grid h-5 w-4 place-items-center border-[1.5px] border-coral bg-coral font-mono text-[10px] font-bold text-navy">S</span>
      </span>
      {withWordmark && <b className="font-display text-[1.45rem] leading-none">બોલો સેવા</b>}
    </span>
  );
}
