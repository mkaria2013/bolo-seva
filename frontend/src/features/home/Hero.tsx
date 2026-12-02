import { useReducedMotion } from "motion/react";
import { ArrowDown } from "lucide-react";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n";
import { Link } from "@/app/router";
import { cx } from "@/lib/cx";
import { useSmoothScroll } from "@/lib/smoothScroll";
import { Icon } from "@/components/ui/Icon";
import { CombCells } from "@/components/ui/CombCells";
import { Magnetic, RotatingWord } from "@/components/ui/Interactive";
import { DateComb, Scribble, Stamp, Waveform } from "@/components/paper/Paper";

/* ------------------------------------------------------------------ */
/* Voice → ink: the product in one picture. A spoken Gujarati answer  */
/* becomes block capitals in the bank's boxes, then gets its "yes".   */
/* ------------------------------------------------------------------ */

/** Sample answers. The form is always English; the customer speaks Gujarati. */
const FIELDS = [
  { no: "1", label: "Full Name (in BLOCK CAPITALS)", spoken: "રમેશભાઈ પટેલ", value: "RAMESHBHAI PATEL", cells: 18 },
  { no: "2", label: "Date of Birth (DD MM YYYY)", spoken: "સત્તર એપ્રિલ ઓગણીસો એકાણું", value: "17041991", cells: 8 },
  { no: "3", label: "Mobile Number", spoken: "નવ આઠ સાત છ પાંચ, ચાર ત્રણ બે એક શૂન્ય", value: "9876543210", cells: 10 },
] as const;

type Phase = "listen" | "write" | "done";

/** listen (waveform) → write (letters drop into boxes) → done (yes stamp) → next field. */
function useVoiceToInk(reduce: boolean) {
  const [i, setI] = useState(0);
  const [phase, setPhase] = useState<Phase>(reduce ? "done" : "listen");
  const [n, setN] = useState(reduce ? FIELDS[0].value.length : 0);
  const field = FIELDS[i] ?? FIELDS[0];

  useEffect(() => {
    if (reduce) return;
    let t: number;
    if (phase === "listen") t = window.setTimeout(() => setPhase("write"), 1800);
    else if (phase === "write") t = n < field.value.length ? window.setTimeout(() => setN(n + 1), 80) : window.setTimeout(() => setPhase("done"), 250);
    else t = window.setTimeout(() => go((i + 1) % FIELDS.length), 2600);
    return () => window.clearTimeout(t);
    // `go` only reads `reduce` and the index passed to it, so these deps are complete.
  }, [reduce, phase, n, i]);

  function go(next: number) {
    const f = FIELDS[next] ?? FIELDS[0];
    setI(next);
    setN(reduce ? f.value.length : 0);
    setPhase(reduce ? "done" : "listen");
  }

  return { i, field, phase, typed: field.value.slice(0, n), next: () => go((i + 1) % FIELDS.length) };
}

function VoiceToInk() {
  const { m, fmt, digits } = useI18n();
  const reduce = !!useReducedMotion();
  const { i, field, phase, typed, next } = useVoiceToInk(reduce);
  const status = phase === "listen" ? m.paper.listening : phase === "write" ? m.paper.writing : m.paper.written;

  return (
    <div className="ticket relative grid rounded-2xl bg-sheet text-sheet-ink shadow-lift md:grid-cols-[260px_1fr] md:[--nx:260px] lg:grid-cols-[320px_1fr] lg:[--nx:320px]">
      {/* The voice stub */}
      <div className="grid content-between gap-4 rounded-t-2xl border-b-2 border-dashed border-black/15 bg-[#FBF7EE] p-5 md:rounded-l-2xl md:rounded-tr-none md:border-b-0 md:border-r-2 lg:p-6">
        <div className="flex items-center justify-between text-[.82rem] text-[#575b68]">
          <span>{m.paper.customerSaid}</span>
          <span className="font-mono">{fmt(m.paper.fieldOf, { n: digits(i + 1), total: digits(FIELDS.length) })}</span>
        </div>
        <p key={i} className="pop-in min-h-[3.4rem] font-display text-[1.4rem] font-semibold leading-snug text-[#17234D]">“{field.spoken}”</p>
        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={next}
            aria-label={m.paper.nextAnswer}
            title={m.paper.nextAnswer}
            className="relative grid h-14 w-14 shrink-0 place-items-center rounded-full bg-coral text-navy shadow-[0_10px_24px_-10px_rgb(var(--c-coral))] transition-transform hover:scale-105 active:scale-95"
          >
            {phase === "listen" && <span aria-hidden="true" className="absolute inset-0 animate-ring rounded-full border-[3px] border-coral" />}
            <Icon name="mic" size={24} />
          </button>
          <Waveform on={phase === "listen"} bars={30} className="h-11 flex-1 text-[#17234D]" />
        </div>
      </div>

      {/* The bank's form box */}
      <div className="relative grid content-center gap-4 p-5 md:p-7 md:pl-8 lg:pl-10">
        <p className="pr-24">
          <span className="font-[Arial,Helvetica,sans-serif] text-[.98rem] font-bold tracking-tight">
            {field.no}. {field.label}
          </span>
          <span className="text-[.88rem] text-[#575b68]"> · {m.paper.heroHints[i]}</span>
        </p>
        <div style={{ width: `min(100%, ${field.cells * 3}rem)` }}>
          <CombCells text={typed} cells={field.cells} stepMs={0} cellClassName="text-[clamp(.85rem,2vw,1.65rem)]" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 text-[.88rem]">
          <span aria-live="polite" className={cx("inline-flex items-center gap-2 font-semibold", phase === "done" ? "text-[#1D7A4C]" : "text-[#2F6FD6]")}>
            {phase === "done" ? <Icon name="check" size={18} /> : <span className="h-2 w-2 animate-blink rounded-full bg-current" />}
            {status}
          </span>
          <ol className="flex gap-1.5" aria-hidden="true">
            {FIELDS.map((f, k) => (
              <li
                key={f.no}
                className={cx(
                  "h-1.5 w-8 rounded-full transition-colors duration-500",
                  k < i || (k === i && phase === "done") ? "bg-[#1D7A4C]" : k === i ? "bg-[#2F6FD6]" : "bg-black/10",
                )}
              />
            ))}
          </ol>
        </div>
        {phase === "done" && (
          <Stamp key={i} tone="ok" thump now r={-9} className="absolute right-5 top-3 text-[1.05rem] !mix-blend-multiply md:right-8 md:top-5">
            ✓ {m.common.yes}
          </Stamp>
        )}
      </div>
    </div>
  );
}

export function Hero() {
  const { m } = useI18n();
  const { scrollTo } = useSmoothScroll();

  return (
    <section className="relative isolate overflow-hidden bg-bg text-ink">
      <div aria-hidden="true" className="cell-grid-ink absolute inset-0 -z-10 opacity-70" />
      <div aria-hidden="true" className="absolute -right-32 top-24 -z-10 h-[460px] w-[460px] rounded-full bg-coral/10 blur-[110px]" />

      <div className="page-x pb-16 pt-[calc(6rem+env(safe-area-inset-top,0px))] sm:pb-20 md:pt-[calc(7rem+env(safe-area-inset-top,0px))]">
        {/* The form's own top line: form number, purpose, today's date in boxes. */}
        <div className="rise-on-load">
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b-[1.5px] border-ink pb-3 text-[.85rem]">
            <span className="flex flex-wrap items-center gap-x-3">
              <b className="font-mono tracking-wide">{m.paper.formNo}</b>
              <span className="text-ink-3">{m.paper.formLine}</span>
            </span>
            <span className="hidden items-center gap-2 text-ink-3 sm:flex">
              {m.paper.date}
              <DateComb />
            </span>
          </div>
        </div>

        <div className="relative mt-8 sm:mt-10 md:mt-12">
          <h1 className="rise-on-load text-[clamp(3.1rem,8.2vw,7.6rem)] font-bold leading-[1.06] tracking-[-0.02em]">
            <span className="block">
              {m.hero.title1}{" "}
              <span className="relative inline-block align-bottom">
                <RotatingWord words={m.modern.rotate} />
                <Scribble kind="underline" now d={0.55} dur={0.9} width={6} className="absolute bottom-[0.2em] left-[-3%] h-[0.18em] w-[106%] text-coral" />
              </span>
            </span>
            <span className="block">{m.hero.title2}</span>
          </h1>

          {/* Two stamps, as if the form had already been checked. */}
          <div aria-hidden="true" className="pointer-events-none absolute right-0 top-2 hidden flex-col items-end gap-6 lg:flex">
            <Stamp thump now d={900} r={8} className="text-[1.6rem]">{m.paper.stampOtp}</Stamp>
            <Stamp thump now d={1250} r={-5} tone="pen" className="mr-10 text-[1.25rem]">{m.paper.stampSign}</Stamp>
          </div>
        </div>

        <div className="rise-on-load mt-8 grid grid-cols-1 gap-8 lg:grid-cols-[1fr_auto] lg:items-end">
          <p className="max-w-[44ch] text-[1.125rem] leading-relaxed text-ink-2 sm:text-[1.2rem]">{m.hero.lede}</p>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <Magnetic>
              <Link
                to="/forms"
                className="inline-flex min-h-[58px] items-center gap-2.5 rounded-2xl bg-coral px-6 text-lg sm:px-7 font-semibold text-navy shadow-[0_16px_40px_-14px_rgb(var(--c-coral))] transition hover:brightness-105"
              >
                <Icon name="mic" />
                {m.hero.primary}
                <Icon name="arrowRight" size={18} />
              </Link>
            </Magnetic>
            <button
              type="button"
              onClick={() => scrollTo("#story")}
              className="group inline-flex min-h-[48px] items-center gap-2 text-lg font-semibold underline decoration-ink/30 decoration-2 underline-offset-[6px] transition hover:decoration-coral"
            >
              {m.hero.secondary}
              <ArrowDown size={18} aria-hidden="true" className="transition-transform group-hover:translate-y-0.5" />
            </button>
            <Link
              to="/upload"
              className="inline-flex min-h-[48px] items-center gap-2 text-lg font-semibold underline decoration-ink/30 decoration-2 underline-offset-[6px] transition hover:decoration-coral"
            >
              <Icon name="upload" size={18} />
              {m.upload.entry}
            </Link>
          </div>
        </div>

        <div className="rise-on-load mt-10 sm:mt-12 [&>*]:![animation-delay:250ms]">
          <div>
            <VoiceToInk />
          </div>
        </div>

        {/* Proof points as ticked form boxes. */}
        <ul aria-label={m.paper.proofTitle} className="mt-7 flex flex-wrap gap-x-7 gap-y-2 text-[.98rem] text-ink-2">
          {m.hero.proof.map((p) => (
            <li key={p} className="inline-flex items-center gap-2">
              <span aria-hidden="true" className="grid h-5 w-5 place-items-center border-[1.5px] border-ink font-mono text-[.8rem] font-bold leading-none text-now">X</span>
              {p}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
