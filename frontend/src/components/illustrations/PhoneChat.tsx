import { Mic, Signal, Wifi, BatteryFull } from "lucide-react";

import { cx } from "@/lib/cx";

/**
 * A phone showing a short Gujarati conversation. Drawn in code, so it stays
 * sharp at any size, works offline, and carries no image licence.
 */
export function PhoneChat({ className }: { className?: string }) {
  return (
    <div className={cx("relative mx-auto w-[260px] rounded-[44px] bg-[#070a14] p-2.5 shadow-[0_40px_80px_-30px_rgba(0,0,0,.6)] ring-1 ring-white/10", className)} role="img" aria-label="Bolo Seva on a phone, chatting in Gujarati">
      <div className="relative overflow-hidden rounded-[36px] bg-band text-band-fg">
        <div className="flex items-center justify-between px-6 pb-2 pt-3 text-[.65rem] text-band-muted">
          <span className="font-semibold text-band-fg">9:41</span>
          <span className="absolute left-1/2 top-2 h-5 w-20 -translate-x-1/2 rounded-full bg-black" />
          <span className="flex items-center gap-1"><Signal size={12} /><Wifi size={12} /><BatteryFull size={14} /></span>
        </div>
        <div className="border-b border-band-fg/10 px-4 pb-3 pt-2">
          <p className="font-display text-base font-bold">બોલો સેવા</p>
          <p className="text-[.65rem] text-band-muted">ડેમો બેંક · બચત ખાતું</p>
        </div>
        <div className="grid gap-2 px-3 py-4 text-[.78rem] leading-snug">
          <span className="w-fit max-w-[85%] rounded-2xl rounded-tl-sm bg-band-2 px-3 py-2">તમારી જન્મ તારીખ કહો.</span>
          <span className="w-fit max-w-[85%] justify-self-end rounded-2xl rounded-tr-sm bg-band-fg px-3 py-2 text-band">સત્તર એપ્રિલ ઓગણીસો એકાણું</span>
          <span className="w-fit max-w-[85%] rounded-2xl rounded-tl-sm bg-band-2 px-3 py-2">ફોર્મ પર આમ છપાશે:</span>
          <span className="grid w-fit grid-cols-8 overflow-hidden rounded-md border border-sheet-ink bg-sheet font-mono text-[.7rem] font-semibold text-pen">
            {"17041991".split("").map((d, i) => (
              <span key={i} className="grid h-6 w-5 place-items-center border-r border-sheet-ink last:border-r-0">{d}</span>
            ))}
          </span>
          <span className="w-fit rounded-full bg-coral px-4 py-1.5 font-semibold text-navy">હા</span>
        </div>
        <div className="flex justify-center pb-6 pt-2">
          <span className="relative grid h-14 w-14 place-items-center rounded-full bg-coral text-navy">
            <span aria-hidden="true" className="absolute inset-0 animate-ring rounded-full border-[3px] border-coral" />
            <Mic size={24} />
          </span>
        </div>
      </div>
    </div>
  );
}
