import { useReducedMotion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";

import { useI18n } from "@/i18n";
import { cx } from "@/lib/cx";
import { Section } from "@/components/ui/Section";
import { Reveal, RevealGroup, RevealItem } from "@/components/ui/Reveal";
import { Icon } from "@/components/ui/Icon";
import { CombCells } from "@/components/ui/CombCells";
import { Logo } from "@/components/ui/Logo";
import { PartHeader } from "@/components/paper/Paper";
import { CoralLink, PRINTED } from "@/features/home/shared";
import { part } from "@/features/home/parts";

/* Part C · The helper desk as an annotated product drawing. */

type PinKey = "chat" | "form" | "explain" | "fix" | "skip" | "keyless";
const PIN_ORDER: PinKey[] = ["chat", "form", "explain", "fix", "skip", "keyless"];

interface PinCtx {
  active: PinKey;
  pick: (k: PinKey) => void;
}

/**
 * An element of the drawing with its numbered pin. The pin sits on the element
 * itself, so it can never drift; the active one gets a coral outline.
 * Pins are a mouse shortcut: the numbered list below is the accessible control.
 */
function Target({
  k,
  ctx,
  inset = false,
  pin = "-right-[1.2cqw] -top-[1.2cqw]",
  className,
  children,
}: {
  k: PinKey;
  ctx: PinCtx;
  inset?: boolean;
  pin?: string;
  className?: string;
  children: ReactNode;
}) {
  const { digits } = useI18n();
  const on = ctx.active === k;
  return (
    <div
      className={cx(
        "relative transition-shadow duration-300",
        on && (inset ? "shadow-[inset_0_0_0_.3cqw_rgb(var(--c-coral))]" : "shadow-[0_0_0_.3cqw_rgb(var(--c-coral))]"),
        className,
      )}
    >
      {children}
      <span
        aria-hidden="true"
        onMouseEnter={() => ctx.pick(k)}
        onClick={() => ctx.pick(k)}
        className={cx(
          "absolute z-10 grid h-[2.7cqw] min-h-[22px] w-[2.7cqw] min-w-[22px] cursor-pointer place-items-center rounded-full font-mono text-[max(11px,1.15cqw)] font-bold shadow-lift ring-[.3cqw] ring-surface transition-transform",
          on ? "scale-110 bg-coral text-navy" : "bg-ink text-bg hover:scale-110",
          pin,
        )}
      >
        {on && <span className="absolute inset-0 animate-ring rounded-full border-[.3cqw] border-coral" />}
        {digits(PIN_ORDER.indexOf(k) + 1)}
      </span>
    </div>
  );
}

const ROW = "grid grid-cols-[22%_1fr] items-center gap-[1cqw]";
const CELL = "text-[1.15cqw]";
const BUBBLE_AGENT = "w-fit max-w-[90%] rounded-[1cqw] rounded-tl-sm bg-surface-2 px-[1cqw] py-[.6cqw]";
const BUBBLE_USER = "w-fit max-w-[90%] self-end rounded-[1cqw] rounded-tr-sm bg-ink px-[1cqw] py-[.6cqw] text-bg";

/** A miniature of the real desk, sized in container units so it scales as one picture. */
function DeskMiniature({ ctx }: { ctx: PinCtx }) {
  const { m, digits } = useI18n();
  return (
    <div className="grid select-none text-[1.1cqw] leading-snug text-ink">
      {/* App bar */}
      <div className="flex h-[5.4cqw] items-center gap-[1.2cqw] border-b border-line bg-surface px-[1.6cqw]">
        <Logo withWordmark={false} className="origin-left scale-[.8]" />
        <b className="font-display text-[1.45cqw]">{m.desk.title}</b>
        <span className="ml-auto text-[1cqw] text-ink-3">
          {digits(2)} / {digits(4)}
        </span>
        <span className="h-[.5cqw] w-[9cqw] overflow-hidden rounded-full bg-ink/10">
          <span className="block h-full w-1/2 rounded-full bg-ok" />
        </span>
        <Target k="keyless" ctx={ctx} className="rounded-full" pin="-right-[1.4cqw] top-[1.2cqw]">
          <span className="block rounded-full bg-ok-soft px-[.8cqw] py-[.2cqw] text-[.95cqw] font-semibold text-ok">keyless</span>
        </Target>
        <span className="rounded-[.6cqw] border border-line px-[.8cqw] py-[.3cqw] text-[.95cqw]">ગુ · EN</span>
      </div>

      <div className="grid grid-cols-[26%_1fr_26.5%]">
        {/* Chat */}
        <Target k="chat" ctx={ctx} inset pin="right-[1cqw] top-[1cqw]" className="flex flex-col gap-[.9cqw] border-r border-line bg-surface p-[1.3cqw]">
          <span className={BUBBLE_AGENT}>તમારું પૂરું નામ કહો.</span>
          <span className={BUBBLE_USER}>રમેશભાઈ પટેલ</span>
          <span className={BUBBLE_AGENT}>તમારી જન્મ તારીખ?</span>
          <span className={BUBBLE_USER}>૧૭ એપ્રિલ ૧૯૯૧</span>
          <span className={BUBBLE_AGENT}>પુરુષ, સ્ત્રી કે તૃતીય લિંગ?</span>
          <div className="mt-auto flex gap-[.6cqw] pt-[1cqw]">
            <span className="rounded-[.7cqw] bg-coral px-[1cqw] py-[.5cqw] font-semibold text-navy">પુરુષ</span>
            <span className="rounded-[.7cqw] border border-line px-[1cqw] py-[.5cqw]">સ્ત્રી</span>
            <span className="rounded-[.7cqw] border border-line px-[1cqw] py-[.5cqw]">તૃતીય</span>
          </div>
          <span className="mx-auto mt-[.6cqw] grid h-[4.4cqw] w-[4.4cqw] place-items-center rounded-full bg-coral text-navy">
            <Icon name="mic" size={18} />
          </span>
        </Target>

        {/* The bank page */}
        <div className="bg-surface-2 px-[2.4cqw] py-[1.6cqw]">
          <Target k="form" ctx={ctx} className={cx("bg-sheet px-[2.2cqw] py-[1.8cqw] text-sheet-ink shadow-card", PRINTED)}>
            <p className="text-[1.45cqw] font-bold">BOLO SEVA DEMO BANK</p>
            <p className="border-b border-sheet-ink pb-[.6cqw] text-[.85cqw]">Demo Account Opening Form · SPECIMEN</p>
            <div className="mt-[1.4cqw] grid gap-[1.1cqw] text-[.95cqw]">
              <div className={ROW}>
                <span>Full Name</span>
                <CombCells text="RAMESHBHAI PATEL" cells={18} cellClassName={CELL} stepMs={0} />
              </div>
              <div className={ROW}>
                <span>Date of Birth</span>
                <CombCells text="17041991" cells={8} className="w-[45%]" cellClassName={CELL} stepMs={0} />
              </div>
              <div className={ROW}>
                <span>Gender</span>
                <span className="flex w-fit gap-[1.4cqw] rounded-[.4cqw] px-[.6cqw] py-[.35cqw] shadow-[0_0_0_.22cqw_rgb(var(--c-now))]">
                  {["Male", "Female", "Third"].map((g) => (
                    <span key={g} className="flex items-center gap-[.4cqw]">
                      <span className="h-[1.1cqw] w-[1.1cqw] border border-sheet-ink" />
                      {g}
                    </span>
                  ))}
                </span>
              </div>
              <Target k="fix" ctx={ctx} className={cx(ROW, "rounded-[.4cqw]")} pin="left-[80%] top-1/2 -translate-y-1/2">
                <span>Mobile</span>
                <span className="grid w-[55%] grid-cols-10 border-l border-sheet-ink">
                  {"9876543211".split("").map((d, i) => (
                    <span
                      key={i}
                      className={cx(
                        "grid aspect-[3/4] place-items-center border border-l-0 border-sheet-ink font-mono font-semibold text-pen",
                        CELL,
                        i === 9 && "bg-warn-soft shadow-[inset_0_0_0_.2cqw_rgb(var(--c-warn))]",
                      )}
                    >
                      {d}
                    </span>
                  ))}
                </span>
              </Target>
              <Target k="skip" ctx={ctx} className={cx(ROW, "rounded-[.4cqw]")} pin="left-[80%] top-1/2 -translate-y-1/2">
                <span>PAN</span>
                <span className="flex items-center gap-[1cqw]">
                  <span className="hatch h-[2.2cqw] w-[45%] border border-sheet-ink" />
                  <span className="text-[.85cqw] text-[#666]">not needed</span>
                </span>
              </Target>
              <div className={ROW}>
                <span>Signature</span>
                <span className="h-[4.6cqw] w-[55%] border border-dashed border-sheet-ink/60" />
              </div>
            </div>
          </Target>
        </div>

        {/* Guide */}
        <div className="grid content-start gap-[1.2cqw] border-l border-line bg-surface p-[1.3cqw]">
          <Target k="explain" ctx={ctx} className="rounded-[1cqw]" pin="-right-[.6cqw] -top-[1cqw]">
            <div className="grid gap-[.6cqw] rounded-[1cqw] border border-line bg-bg p-[1.2cqw]">
              <span className="w-fit rounded-full bg-now-soft px-[.7cqw] text-[.9cqw] font-semibold text-now">હમણાં · ૩/૪</span>
              <b className="font-display text-[1.6cqw]">જાતિ · Gender</b>
              <span className="text-[.95cqw] text-ink-3">આ શું છે</span>
              <span>પુરુષ, સ્ત્રી કે તૃતીય લિંગ.</span>
              <span className="text-[.95cqw] text-ink-3">ફોર્મ પર કેવી રીતે છપાશે</span>
              <span>સાચા ખાનામાં X નું નિશાન.</span>
            </div>
          </Target>
          <div className="grid gap-[.7cqw] rounded-[1cqw] border border-line bg-bg p-[1.2cqw]">
            {["નમસ્તે", "ફોર્મ લાવવું", "ખાના ભરવા", "અંતિમ હા"].map((st, i) => (
              <span key={st} className="flex items-center gap-[.7cqw]">
                <span
                  className={cx(
                    "grid h-[1.6cqw] w-[1.6cqw] place-items-center rounded-full text-[.8cqw]",
                    i < 2 ? "bg-ok-soft text-ok" : i === 2 ? "bg-now text-white" : "border border-line text-ink-3",
                  )}
                >
                  {i < 2 ? "✓" : digits(i + 1)}
                </span>
                {st}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function DeskDiagram() {
  const { m, digits } = useI18n();
  const reduce = useReducedMotion();
  const c = m.bento.cards;
  const [active, setActive] = useState<PinKey>("chat");
  const [touched, setTouched] = useState(false);

  // Walk through the pins on its own until the visitor points at one.
  useEffect(() => {
    if (touched || reduce) return;
    const t = window.setInterval(() => setActive((k) => PIN_ORDER[(PIN_ORDER.indexOf(k) + 1) % PIN_ORDER.length] ?? "chat"), 2800);
    return () => window.clearInterval(t);
  }, [touched, reduce]);

  const ctx: PinCtx = {
    active,
    pick: (k) => {
      setTouched(true);
      setActive(k);
    },
  };

  return (
    <Section id="desk" tone="cream">
      <PartHeader {...part("desk")} kicker={m.bento.kicker} title={m.bento.title} />
      <Reveal>
        <div className="rounded-[22px] border border-line bg-surface-2 p-2 shadow-lift md:p-3">
          <div className="flex items-center gap-1.5 px-2 pb-2 md:pb-3">
            <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
            <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
            <span className="h-2.5 w-2.5 rounded-full bg-ink/15" />
            <span className="mx-auto rounded-md bg-surface px-3 py-0.5 font-mono text-[.72rem] text-ink-3">localhost:8080/desk</span>
          </div>
          <div className="overflow-x-auto overscroll-x-contain rounded-xl border border-line bg-surface" tabIndex={0} aria-label={m.desk.title}>
            <div className="min-w-[860px] [container-type:inline-size]">
              <DeskMiniature ctx={ctx} />
            </div>
          </div>
        </div>
      </Reveal>
      <p className="mt-4 text-sm text-ink-3">
        {m.paper.pinHint} <span className="lg:hidden">{m.paper.swipe}</span>
      </p>
      <RevealGroup as="ol" className="mt-8 grid gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
        {PIN_ORDER.map((k, i) => (
          <RevealItem as="li" key={k}>
            <button
              type="button"
              onClick={() => ctx.pick(k)}
              onMouseEnter={() => ctx.pick(k)}
              onFocus={() => ctx.pick(k)}
              aria-pressed={active === k}
              className={cx(
                "grid w-full grid-cols-[auto_1fr] gap-4 border-t-[1.5px] py-5 text-left transition-colors",
                active === k ? "border-coral" : "border-ink/25 hover:border-ink",
              )}
            >
              <span className={cx("grid h-8 w-8 place-items-center rounded-full font-mono text-sm font-bold transition-colors", active === k ? "bg-coral text-navy" : "bg-ink text-bg")}>
                {digits(i + 1)}
              </span>
              <span className="grid gap-1">
                <b className="font-display text-[1.25rem] leading-tight">{c[k].title}</b>
                <span className="leading-relaxed text-ink-2">{c[k].body}</span>
              </span>
            </button>
          </RevealItem>
        ))}
      </RevealGroup>
      <Reveal className="mt-10">
        <CoralLink>{m.bento.cta}</CoralLink>
      </Reveal>
    </Section>
  );
}
