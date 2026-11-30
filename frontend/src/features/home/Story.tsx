import { motion, useMotionValueEvent, useReducedMotion, useScroll, useTransform, type MotionValue } from "motion/react";
import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/i18n";
import { cx } from "@/lib/cx";
import { CombCells } from "@/components/ui/CombCells";
import { Icon } from "@/components/ui/Icon";
import { PartHeader, Stamp, Waveform } from "@/components/paper/Paper";
import { part } from "@/features/home/parts";

/* ------------------------------------------------------------------ */
/* Statement: a paragraph whose words light up as it scrolls through.  */
/* ------------------------------------------------------------------ */

function Word({ word, range, progress }: { word: string; range: [number, number]; progress: MotionValue<number> }) {
  const opacity = useTransform(progress, range, [0.16, 1]);
  return (
    <motion.span style={{ opacity }} className="inline-block">
      {word}&nbsp;
    </motion.span>
  );
}

export function Statement() {
  const { m } = useI18n();
  const reduce = useReducedMotion();
  const ref = useRef<HTMLParagraphElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 0.85", "end 0.45"] });
  const words = m.modern.statement.split(" ");
  return (
    <section id="statement" className="scroll-mt-20 bg-bg py-24 md:py-40">
      <div className="page-x relative">
        <span aria-hidden="true" className="absolute -top-14 left-2 font-display text-[5rem] sm:-top-16 sm:text-[6rem] font-bold leading-none text-coral/80 md:-left-6 md:-top-10 md:text-[9rem]">“</span>
        <p ref={ref} className="max-w-[26ch] font-display text-[clamp(1.9rem,4.2vw,3.6rem)] font-semibold leading-[1.15] text-ink">
          {reduce
            ? m.modern.statement
            : words.map((w, i) => <Word key={i} word={w} progress={scrollYProgress} range={[i / words.length, (i + 1) / words.length]} />)}
        </p>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Fill story: a pinned scene. Scrolling plays the chat and fills the */
/* form, one box per step. Reduced motion shows the finished form.     */
/* ------------------------------------------------------------------ */

const VALUES = { name: "RAMESHBHAI PATEL", dob: "17041991", gender: "M", mobile: "9876543210" };
const STEPS = 5; // four boxes, then the final yes

function MiniForm({ step }: { step: number }) {
  const field = (n: number) => cx("rounded-md p-1.5 transition-[box-shadow,background-color] duration-300", step === n && "bg-now/10 shadow-[0_0_0_3px_rgb(var(--c-now)/.65)]");
  return (
    <div className="relative rotate-[.6deg] rounded-xl bg-sheet p-5 font-[Arial,Helvetica,sans-serif] text-sheet-ink shadow-lift ring-1 ring-black/5 md:p-7">
      <div className="flex items-baseline justify-between border-b border-sheet-ink pb-2">
        <b className="font-sans text-lg tracking-tight">BOLO SEVA DEMO BANK</b>
        <span className="text-[.7rem] text-[#6b6f78]">SPECIMEN</span>
      </div>
      <p className="mt-1 text-[.7rem] text-[#6b6f78]">Account Opening Form · fill in BLOCK CAPITALS</p>
      <div className="mt-4 grid gap-3 text-[.78rem]">
        <div className={field(0)}>
          <p className="mb-1">Full Name</p>
          <CombCells text={step >= 1 ? VALUES.name : ""} cells={20} cellClassName="text-[clamp(.55rem,1.2vw,.9rem)]" />
        </div>
        <div className={field(1)}>
          <p className="mb-1">Date of Birth <span className="text-[#6b6f78]">(DD MM YYYY)</span></p>
          <CombCells text={step >= 2 ? VALUES.dob : ""} cells={8} className="max-w-[42%]" cellClassName="text-[clamp(.55rem,1.2vw,.9rem)]" />
        </div>
        <div className={cx(field(2), "flex flex-wrap items-center gap-4")}>
          <span>Gender</span>
          {(["M", "F", "T"] as const).map((g) => (
            <span key={g} className="inline-flex items-center gap-1.5">
              <span className="grid h-4 w-4 place-items-center border-[1.2px] border-sheet-ink font-bold text-pen">
                {step >= 3 && VALUES.gender === g && <span className="ink-in">X</span>}
              </span>
              {g === "M" ? "Male" : g === "F" ? "Female" : "Third Gender"}
            </span>
          ))}
        </div>
        <div className={field(3)}>
          <p className="mb-1">Mobile Number</p>
          <CombCells text={step >= 4 ? VALUES.mobile : ""} cells={10} className="max-w-[52%]" cellClassName="text-[clamp(.55rem,1.2vw,.9rem)]" />
        </div>
        <div className="grid grid-cols-[1fr_1.2fr] items-end gap-3 pt-1">
          <span>PAN <span className="text-[#6b6f78]">· not needed</span></span>
          <div className="h-14 rounded-sm border-[1.2px] border-dashed border-[#9a9da6] p-1.5 text-[.65rem] text-[#6b6f78]">Signature · you sign at the bank</div>
        </div>
      </div>
      {step >= STEPS - 1 && (
        <Stamp tone="ok" thump now r={-8} className="absolute right-5 top-16 text-xl">
          ✓ Ready
        </Stamp>
      )}
    </div>
  );
}

function StoryChat({ step }: { step: number }) {
  const { m, fmt } = useI18n();
  const done = step >= STEPS - 1;
  const agent = m.modern.storyAgent;
  const user = m.modern.storyUser;
  const shown = Array.from({ length: Math.min(step + 1, STEPS) }, (_, i) => i);
  return (
    <div className="rounded-2xl border border-line bg-surface/90 p-5 shadow-card backdrop-blur md:p-6">
      <div className="flex items-center justify-between border-b border-line pb-3">
        <span className="label-caps">{m.paper.transcript}</span>
        <Waveform on={!done} bars={18} className="h-5 text-now" />
      </div>
      {/* On phones the scene is not pinned, so the chat keeps one height and the form below does not jump; older lines slide up out of view. */}
      <div className="flex h-[19rem] flex-col justify-end gap-3 overflow-hidden pt-4 [mask-image:linear-gradient(to_bottom,transparent,#000_2.5rem)] lg:h-auto lg:min-h-[210px] lg:overflow-visible lg:[mask-image:none]" aria-live="polite">
        {shown.slice(-3).map((i) => (
          <div key={i} className="pop-in grid gap-2.5">
            <p className="grid grid-cols-[5rem_1fr] gap-2 sm:grid-cols-[6.5rem_1fr] sm:gap-3">
              <span className="pt-1 text-[.875rem] font-semibold text-ink-3">{m.paper.agent}</span>
              <span className="font-display text-[1.125rem] font-semibold leading-snug sm:text-[1.2rem]">{agent[i]}</span>
            </p>
            {i < step && (
              <p className="grid grid-cols-[5rem_1fr] gap-2 sm:grid-cols-[6.5rem_1fr] sm:gap-3">
                <span className="pt-1 text-[.875rem] font-semibold text-now">{m.paper.customer}</span>
                <span className="text-[1.0625rem] leading-snug text-ink-2 sm:text-[1.1rem]">“{user[i]}”</span>
              </p>
            )}
          </div>
        ))}
      </div>
      {done && (
        <p className="pop-in mt-2 inline-flex items-center gap-2 text-sm font-semibold text-ok">
          <Icon name="check" size={18} />
          {m.modern.storyDone}
        </p>
      )}
      <p className="sr-only">{fmt(m.modern.storyStep, { n: Math.min(step + 1, 4), total: 4 })}</p>
    </div>
  );
}

/** Pin the scene only where all of it fits on one screen: wide and tall enough. */
const PIN_QUERY = "(min-width: 1024px) and (min-height: 700px)";

function usePinnable() {
  const [ok, setOk] = useState(() => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(PIN_QUERY).matches);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(PIN_QUERY);
    const on = () => setOk(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return ok;
}

export function FillStory() {
  const { m, digits } = useI18n();
  const reduce = useReducedMotion();
  const ref = useRef<HTMLElement>(null);
  const [step, setStep] = useState(0);
  // Phones and short screens: no pin (the stacked chat and form are taller
  // than the screen and would be clipped). The steps then play as the
  // section itself scrolls past, ending when the form's bottom is in view.
  const pin = usePinnable() && !reduce;
  const { scrollYProgress } = useScroll({ target: ref, offset: pin ? ["start start", "end end"] : ["start 0.3", "end end"] });
  const bar = useTransform(scrollYProgress, [0, 1], ["0%", "100%"]);
  useMotionValueEvent(scrollYProgress, "change", (p) => setStep(Math.min(STEPS - 1, Math.floor(p * STEPS))));

  const current = reduce ? STEPS - 1 : step;

  return (
    <section id="story" ref={ref} className={cx("relative scroll-mt-0 bg-bg text-ink", pin && "h-[calc(100svh+2600px)]")}>
      <div className={cx("relative overflow-hidden", pin && "sticky top-0 flex h-[min(100svh,960px)] items-center")}>
        <div aria-hidden="true" className="cell-grid-ink absolute inset-0" />
        <div className="page-x relative grid w-full grid-cols-1 items-center gap-10 py-16 lg:grid-cols-[.95fr_1.05fr] lg:gap-16">
          <div className="grid gap-6">
            <PartHeader {...part("story")} compact kicker={m.modern.storyKicker} title={m.modern.storyTitle} className="!mb-0" />
            <StoryChat step={current} />
            <div className="flex items-center gap-3">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink/10">
                <motion.div style={{ width: reduce ? "100%" : bar }} className="h-full rounded-full bg-ok" />
              </div>
              <span className="font-mono text-sm text-ink-3">{digits(Math.min(current + 1, 4))}/{digits(4)}</span>
            </div>
          </div>
          <MiniForm step={current} />
        </div>
      </div>
    </section>
  );
}
