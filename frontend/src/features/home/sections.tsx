import {
  BadgeIndianRupee, Building2, FileText, Fingerprint, HandCoins, HandHelping, KeyRound, Landmark,
  Languages, ScanText, Signature, Tractor, type LucideIcon,
} from "lucide-react";
import { AnimatePresence, motion, useScroll, useTransform } from "motion/react";
import { useRef, useState, type CSSProperties, type ReactNode } from "react";

import { useI18n } from "@/i18n";
import { Link } from "@/app/router";
import { cx } from "@/lib/cx";
import { easeOut, spring } from "@/lib/motion";
import { Section } from "@/components/ui/Section";
import { Reveal, RevealGroup, RevealItem } from "@/components/ui/Reveal";
import { Icon } from "@/components/ui/Icon";
import { Marquee } from "@/components/ui/Marquee";
import { Logo } from "@/components/ui/Logo";
import { SetupStatus } from "@/components/status/SetupStatus";
import { DateComb, PartHeader, Perforation, Scribble, Stamp, type StampTone } from "@/components/paper/Paper";
import { part } from "@/features/home/parts";
import { CoralLink, PRINTED, REPO_URL } from "@/features/home/shared";

export { REPO_URL } from "@/features/home/shared";

/** A tilted coral tape: the page's one loud colour moment. */
export function MarqueeBand() {
  const { m } = useI18n();
  return (
    <div className="relative z-10 -my-6 overflow-hidden py-6" aria-hidden="true">
      <div className="-rotate-[1.4deg] scale-[1.03] bg-coral py-4 text-navy shadow-[0_20px_40px_-20px_rgb(var(--c-coral)/.7)]">
        <Marquee items={m.marquee} itemClassName="font-display text-2xl font-bold" separatorClassName="bg-navy" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Part A · The problem: a real-looking form with a customer's notes. */
/* ------------------------------------------------------------------ */

function TinyBoxes({ n }: { n: number }) {
  return (
    <span className="flex max-w-full overflow-hidden">
      {Array.from({ length: n }, (_, i) => (
        <span key={i} className="h-[17px] w-[12px] shrink-0 border border-l-0 border-[#2a2d35] first:border-l" />
      ))}
    </span>
  );
}

function Tick({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      <span className="h-[11px] w-[11px] border border-[#2a2d35]" />
      {label}
    </span>
  );
}

/** A dense English bank form, annotated in red pen the way a first-time customer would see it. */
function AnnotatedForm() {
  const { m } = useI18n();
  const [noteWhat, noteTiny, noteEnglish, noteWhich] = m.paper.annot;
  const row = "relative grid gap-1.5 border-b border-[#2a2d35]/25 py-2.5";
  return (
    <Reveal className="relative">
      <figure className={cx("relative mx-auto max-w-[580px] -rotate-[1.2deg] rounded-sm bg-sheet px-4 pb-5 pt-5 text-[11.5px] sm:px-6 sm:pb-6 leading-tight text-sheet-ink shadow-lift ring-1 ring-black/5", PRINTED)}>
        <div className="relative flex items-start justify-between gap-4 border-b-2 border-[#2a2d35] pb-3">
          <div>
            <p className="relative inline-block text-[13px] font-bold tracking-tight sm:text-[15px]">
              ACCOUNT OPENING FORM FOR INDIVIDUALS
              <Scribble kind="underline" d={0.3} width={2.5} className="absolute -bottom-2 left-0 h-2 w-full text-[#C2281B]" />
            </p>
            <p className="mt-1.5 text-[10px] text-[#555]">(Please fill in BLOCK LETTERS only. Tick ✓ wherever applicable)</p>
          </div>
          <span className="grid h-[64px] w-[52px] shrink-0 place-items-center sm:h-[74px] sm:w-[60px] border border-dashed border-[#2a2d35] p-1 text-center text-[8px] text-[#555]">Affix recent passport size photograph</span>
          <span className="annot annot-out annot-in absolute -top-9 right-14 rotate-[-5deg] text-[17px] sm:right-16 sm:text-[19px]" style={{ "--d": "700ms" } as CSSProperties}>
            {noteEnglish}
          </span>
        </div>

        <div className={row}>
          <span>1. Name of the Applicant (First / Middle / Surname)</span>
          <TinyBoxes n={24} />
        </div>
        <div className={row}>
          <span>2. Father&apos;s / Spouse&apos;s Name</span>
          <TinyBoxes n={24} />
        </div>
        <div className={cx(row, "grid-cols-[auto_1fr] items-center gap-x-4")}>
          <span>3. Date of Birth</span>
          <span className="flex flex-wrap items-center gap-3"><TinyBoxes n={8} /> Gender <Tick label="M" /> <Tick label="F" /> <Tick label="T" /></span>
        </div>
        <div className={cx(row, "grid-cols-[auto_1fr] items-center gap-x-4")}>
          <span>4. Occupation</span>
          <span className="flex flex-wrap gap-x-3 gap-y-1"><Tick label="Salaried" /><Tick label="Self-employed" /><Tick label="Agriculture" /><Tick label="Others" /></span>
        </div>
        <div className={cx(row, "grid-cols-[auto_1fr] items-center gap-x-4")}>
          <span>5. Gross Annual Income</span>
          <span className="flex flex-wrap gap-x-3 gap-y-1"><Tick label="< 1 Lakh" /><Tick label="1–5 Lakh" /><Tick label="5–10 Lakh" /></span>
        </div>
        <div className={cx(row, "grid-cols-[1fr_auto] items-center gap-x-4")}>
          <span className="relative w-fit">
            6. Whether Politically Exposed Person (PEP) / Related to PEP?
            <Scribble kind="circle" d={0.9} width={2.5} className="absolute -inset-x-3 -inset-y-2.5 h-[calc(100%+20px)] w-[calc(100%+24px)] text-[#C2281B]" />
          </span>
          <span className="flex gap-3 max-sm:self-end"><Tick label="Yes" /><Tick label="No" /></span>
          <span className="annot on-sheet annot-in absolute right-0 top-1 rotate-[6deg] text-[17px] sm:-right-3 sm:-top-6 sm:text-[20px]" style={{ "--d": "1500ms" } as CSSProperties}>
            {noteWhat}
          </span>
        </div>
        <div className={cx(row, "grid-cols-[auto_1fr] items-center gap-x-4")}>
          <span>7. CKYC Identifier (KIN)</span>
          <span className="flex flex-wrap items-center gap-2">
            <TinyBoxes n={14} />
            <Scribble kind="arrow" d={1.6} width={2.5} className="h-7 w-12 -scale-x-100 text-[#C2281B]" />
            <span className="annot on-sheet annot-in rotate-[-4deg] text-[18px]" style={{ "--d": "2100ms" } as CSSProperties}>
              {noteTiny}
            </span>
          </span>
        </div>
        <div className={cx(row, "grid-cols-[auto_1fr] items-center gap-x-4")}>
          <span>8. Type of Account</span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Tick label="SB" /><Tick label="SB-Small" /><Tick label="BSBDA" /><Tick label="PMJDY" />
            <span className="annot on-sheet annot-in ml-auto rotate-[5deg] text-[18px]" style={{ "--d": "2600ms" } as CSSProperties}>
              {noteWhich}
            </span>
          </span>
        </div>
        <div className="mt-5 grid grid-cols-[1fr_auto] items-end gap-4 text-[10px] sm:gap-6 text-[#555]">
          <span>Nominee details overleaf (Form DA-1). Declarations on page 4.</span>
          <span className="w-28 border-t border-[#2a2d35] pt-1 text-center sm:w-40">Signature / Thumb impression</span>
        </div>
      </figure>
      <figcaption className="mt-6 text-center text-sm text-ink-3">{m.paper.annotCaption}</figcaption>
    </Reveal>
  );
}

const PROBLEM_ICONS: LucideIcon[] = [Languages, HandCoins, BadgeIndianRupee];

export function Problem() {
  const { m, digits } = useI18n();
  return (
    <Section id="problem" tone="ruled">
      <PartHeader {...part("problem")} kicker={m.problem.kicker} title={m.problem.title} lede={m.problem.lede} />
      <div className="grid grid-cols-1 items-start gap-14 lg:grid-cols-[1.05fr_.95fr] lg:gap-20">
        <div className="lg:sticky lg:top-28">
          <AnnotatedForm />
        </div>
        <RevealGroup as="ol" className="grid">
          {m.problem.items.map((p, i) => {
            const I = PROBLEM_ICONS[i] ?? FileText;
            return (
              <RevealItem as="li" key={i} className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 border-t-[1.5px] sm:gap-5 border-ink py-8 last:border-b-[1.5px]">
                <span className="pt-1 font-mono text-sm font-semibold text-ink-3">{digits(String(i + 1).padStart(2, "0"))}</span>
                <div className="grid gap-3">
                  <div className="flex items-center gap-3">
                    <span className="min-w-0 break-words font-display text-[clamp(2.25rem,5vw,3.8rem)] font-bold leading-none">{p.big}</span>
                    <I size={26} strokeWidth={1.7} aria-hidden="true" className="shrink-0 text-ink-3" />
                  </div>
                  <h3 className="text-[clamp(1.35rem,2.2vw,1.75rem)] font-bold leading-tight">{p.title}</h3>
                  <p className="text-[1.06rem] leading-relaxed text-ink-2">{p.body}</p>
                  {p.stamp && (
                    <Stamp thump d={300 + i * 150} r={-4} className="mt-1 text-[.8rem]">
                      {p.stamp}
                    </Stamp>
                  )}
                </div>
              </RevealItem>
            );
          })}
        </RevealGroup>
      </div>
      <p className="mt-6 text-sm text-ink-3">{m.problem.footnote}</p>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Part D · Safety: six red stamps.                                     */
/* ------------------------------------------------------------------ */

const SAFETY_ICONS: LucideIcon[] = [KeyRound, Building2, Signature, HandCoins, Fingerprint, ScanText];
const STAMP_TILT = [-7, 5, -4, 8, -6, 4];

export function Safety() {
  const { m, digits } = useI18n();
  return (
    <Section id="safety" tone="paper">
      <PartHeader {...part("safety")} kicker={m.safety.kicker} title={m.safety.title} lede={m.safety.lede} />
      <RevealGroup className="grid grid-cols-1 gap-x-10 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
        {m.safety.items.map((s, i) => {
          const I = SAFETY_ICONS[i] ?? KeyRound;
          return (
            <RevealItem key={s.title} className="relative grid content-start gap-3 border-t-[1.5px] border-ink pb-8 pt-5">
              <div className="flex items-center gap-2 text-ink-3">
                <span className="font-mono text-sm font-semibold">{digits(String(i + 1).padStart(2, "0"))}</span>
                <I size={20} strokeWidth={1.8} aria-hidden="true" />
              </div>
              <h3 className="max-w-[16ch] pr-24 text-[clamp(1.5rem,2.4vw,1.9rem)] font-bold leading-[1.1] sm:pr-0">{s.title}</h3>
              <p className="leading-relaxed text-ink-2">{s.body}</p>
              <Stamp thump d={250 + i * 160} r={STAMP_TILT[i] ?? -5} className="absolute right-0 top-4 text-[1.05rem]">
                {m.modern.never}
              </Stamp>
            </RevealItem>
          );
        })}
      </RevealGroup>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Part E · Who it is for, and a ledger of honest numbers.             */
/* ------------------------------------------------------------------ */

const AUDIENCE_ICONS: LucideIcon[] = [Tractor, HandHelping, Landmark];

export function AudienceLedger() {
  const { m, digits } = useI18n();
  return (
    <Section id="who" tone="cream">
      <PartHeader {...part("who")} kicker={m.audience.kicker} title={m.audience.title} />
      <div className="grid grid-cols-1 items-start gap-14 lg:grid-cols-[1.1fr_.9fr] lg:gap-20">
        <RevealGroup className="grid">
          {m.audience.items.map((a, i) => {
            const I = AUDIENCE_ICONS[i] ?? Tractor;
            return (
              <RevealItem key={a.title} className="grid grid-cols-[auto_minmax(0,1fr)] gap-4 border-t-[1.5px] border-ink py-7 sm:gap-5 last:border-b-[1.5px]">
                <span aria-hidden="true" className="grid h-12 w-12 place-items-center rounded-full border-[1.5px] border-ink sm:h-14 sm:w-14">
                  <I size={26} strokeWidth={1.7} />
                </span>
                <div className="grid gap-1.5">
                  <h3 className="text-[clamp(1.375rem,4vw,1.6rem)] font-bold leading-tight">{a.title}</h3>
                  <p className="text-[1.06rem] leading-relaxed text-ink-2">{a.body}</p>
                </div>
              </RevealItem>
            );
          })}
        </RevealGroup>

        <Reveal>
          <div className="relative rounded-2xl bg-surface p-5 shadow-lift ring-1 ring-line sm:p-6 md:p-8">
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b-[1.5px] border-ink pb-3">
              <b className="font-display text-[1.9rem] leading-none">{m.paper.ledger}</b>
              <span className="text-sm text-ink-3">{m.paper.ledgerSub}</span>
            </div>
            <div className="grid grid-cols-[1fr_auto] border-b border-ink/30 py-2">
              <span className="label-caps">{m.paper.particulars}</span>
              <span className="label-caps">{m.paper.count}</span>
            </div>
            <dl className="border-b-4 border-double border-ink">
              {m.modern.stats.map((s) => (
                <div key={s.label} className="grid grid-cols-[1fr_auto] items-baseline gap-4 border-b border-dashed border-ink/25 py-4 last:border-b-0">
                  <dt className="text-[1.05rem] leading-snug text-ink-2">{s.label}</dt>
                  <dd className="font-mono text-[clamp(1.75rem,3.6vw,2.8rem)] font-semibold leading-none text-ink">{digits(s.value)}</dd>
                </div>
              ))}
            </dl>
            <Stamp thump d={500} r={-10} tone="pen" className="absolute -bottom-5 right-6 bg-surface text-[.95rem]">
              ✓ {m.paper.ledgerStamp}
            </Stamp>
          </div>
        </Reveal>
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Part F · Forms as manila folders.                                    */
/* ------------------------------------------------------------------ */

const FOLDER_TAB = ["left-5", "left-[34%]", "right-5", "left-[22%]"];
const STATUS_STAMP: Record<string, StampTone> = { ok: "ok", warn: "warn", neutral: "muted" };

export function Forms() {
  const { m, digits } = useI18n();
  return (
    <Section id="forms" tone="dots">
      <PartHeader {...part("forms")} kicker={m.forms.kicker} title={m.forms.title} lede={m.forms.lede} />
      <RevealGroup as="ul" className="grid grid-cols-1 gap-x-5 gap-y-20 pt-12 sm:grid-cols-2 lg:grid-cols-4">
        {m.forms.rows.map((r, i) => (
          <RevealItem as="li" key={r.name} className="group relative">
            {/* A page sticks out of the folder and rises on hover. */}
            <div aria-hidden="true" className={cx("absolute inset-x-6 -top-12 h-32 rounded-md bg-sheet p-3 shadow-card ring-1 ring-black/5 transition-transform duration-500 ease-out group-hover:-translate-y-4 group-hover:rotate-[-2deg]", PRINTED)}>
              <span className="block h-1.5 w-2/3 rounded bg-[#2a2d35]/70" />
              <span className="mt-1.5 block h-1 w-1/2 rounded bg-[#2a2d35]/25" />
              <span className="mt-2.5 flex">{Array.from({ length: 12 }, (_, k) => <span key={k} className="grid h-4 w-3 place-items-center border border-l-0 border-[#2a2d35]/60 font-mono text-[8px] font-bold text-[#1B3FB0] first:border-l">{i === 0 ? "RAMESHBHAI P"[k] : ""}</span>)}</span>
            </div>
            <span aria-hidden="true" className={cx("absolute -top-7 z-[1] h-8 w-24 rounded-t-xl bg-manila px-3 pt-1.5 font-mono text-[.72rem] font-semibold text-ink-2", FOLDER_TAB[i % FOLDER_TAB.length])}>
              F-{digits(String(i + 1).padStart(2, "0"))}
            </span>
            <div className="relative z-[2] flex min-h-[190px] flex-col gap-2 rounded-2xl bg-manila p-5 pt-8 sm:min-h-[230px] sm:p-6 sm:pt-8 shadow-card transition-shadow duration-500 group-hover:shadow-lift">
              <b className="font-display text-[1.3rem] leading-tight">{r.name}</b>
              <p className="text-[.95rem] leading-snug text-ink-2">{r.note}</p>
              <Stamp thump d={200 + i * 140} r={-6 + i * 3} tone={STATUS_STAMP[r.tone] ?? "muted"} className="mt-auto text-[.95rem]">
                {r.status}
              </Stamp>
            </div>
          </RevealItem>
        ))}
      </RevealGroup>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Part G · About us, signed by the team.                               */
/* ------------------------------------------------------------------ */

export function About() {
  const { m } = useI18n();
  return (
    <Section id="about" tone="cream">
      <PartHeader {...part("about")} kicker={m.about.kicker} title={m.about.title} />
      <div className="grid grid-cols-1 items-start gap-14 lg:grid-cols-[1.15fr_.85fr] lg:gap-20">
        <Reveal className="grid max-w-[62ch] gap-7 text-[1.0625rem] sm:text-[1.12rem] leading-relaxed text-ink-2">
          <p>{m.about.p1}</p>
          <blockquote className="relative pl-10 font-display text-[clamp(1.4rem,2.7vw,2.25rem)] sm:pl-12 font-semibold leading-[1.2] text-ink">
            <span aria-hidden="true" className="absolute -top-4 left-0 font-display text-[5rem] leading-none text-coral">“</span>
            {m.about.p2}
          </blockquote>
          <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 w-fit items-center gap-2 font-semibold text-ink underline decoration-coral decoration-2 underline-offset-4">
            <Icon name="github" size={18} />
            {m.about.code}
          </a>
        </Reveal>
        <div>
          <p className="label-caps mb-2">{m.paper.signedBy}</p>
          <RevealGroup className="grid">
            {m.about.roles.map((r, i) => (
              <RevealItem key={r.tag} className="grid gap-1 pb-6 pt-2">
                <Scribble kind="signature" d={0.2 + i * 0.35} dur={1.6} width={2.6} className={cx("h-14 max-w-full text-now", i === 0 ? "w-52" : i === 1 ? "w-44 -rotate-2" : "w-56 rotate-1")} />
                <div className="border-t-[1.5px] border-ink pt-2">
                  <p className="flex flex-wrap items-baseline gap-x-2">
                    <span className="font-mono text-sm font-semibold text-ink-3">{m.paper.person} {r.tag}</span>
                    <b className="text-lg">{r.title}</b>
                  </p>
                  <p className="text-[.9375rem] text-ink-2">{r.body}</p>
                </div>
              </RevealItem>
            ))}
          </RevealGroup>
        </div>
      </div>
    </Section>
  );
}

/** Questions and answers on ruled lines, one open at a time. */
export function Faq() {
  const { m } = useI18n();
  const [open, setOpen] = useState<number | null>(0);
  return (
    <Section id="faq" tone="paper">
      <div className="grid grid-cols-1 gap-10 lg:grid-cols-[.8fr_1.2fr] lg:gap-20">
        <Reveal className="grid content-start gap-4 lg:sticky lg:top-28 lg:self-start">
          <span className="label-caps">{m.faq.kicker}</span>
          <h2 className="text-[clamp(2.2rem,4.6vw,3.6rem)] font-bold leading-[1.04]">{m.faq.title}</h2>
        </Reveal>
        <ol className="border-t-[1.5px] border-ink">
          {m.faq.items.map((f, i) => {
            const isOpen = open === i;
            const id = `faq-${i}`;
            return (
              <li key={i} className="border-b border-ink/25">
                <h3 className="font-body text-[1.0625rem] font-semibold sm:text-[1.15rem]">
                  <button type="button" aria-expanded={isOpen} aria-controls={id} onClick={() => setOpen(isOpen ? null : i)} className="grid min-h-14 w-full grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-2 py-4 text-left sm:grid-cols-[2.75rem_minmax(0,1fr)_auto] sm:py-5">
                    <span className="font-mono text-sm font-semibold text-now">{m.paper.q}</span>
                    {f.q}
                    <motion.span animate={{ rotate: isOpen ? 45 : 0 }} transition={spring} className={cx("grid h-9 w-9 place-items-center rounded-full transition-colors", isOpen ? "bg-coral text-navy" : "bg-surface-2")}>
                      <Icon name="plus" size={18} />
                    </motion.span>
                  </button>
                </h3>
                <AnimatePresence initial={false}>
                  {isOpen && (
                    <motion.div id={id} initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={easeOut} className="overflow-hidden">
                      <p className="grid grid-cols-[2rem_minmax(0,1fr)] gap-2 pb-6 leading-relaxed text-ink-2 sm:grid-cols-[2.75rem_minmax(0,1fr)] sm:pr-10">
                        <span className="font-mono text-sm font-semibold text-ok">{m.paper.a}</span>
                        {f.a}
                      </p>
                    </motion.div>
                  )}
                </AnimatePresence>
              </li>
            );
          })}
        </ol>
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Closing · the last box is the customer's signature.                  */
/* ------------------------------------------------------------------ */

export function Closing() {
  const { m } = useI18n();
  return (
    <section className="relative isolate overflow-hidden bg-bg py-16 text-ink sm:py-24 md:py-32">
      <div aria-hidden="true" className="cell-grid-ink absolute inset-0 -z-10" />
      <div className="page-x grid grid-cols-1 items-center gap-12 lg:grid-cols-[1fr_1.05fr] lg:gap-20">
        <Reveal className="grid content-start gap-6">
          <span className="label-caps">{m.paper.signKicker}</span>
          <h2 className="max-w-[16ch] text-[clamp(2.1rem,5vw,4.2rem)] font-bold leading-[1.02] tracking-[-0.015em]">{m.paper.signTitle}</h2>
          <p className="max-w-[46ch] text-[1.0625rem] leading-relaxed text-ink-2 sm:text-[1.12rem]">{m.paper.signBody}</p>
          <div className="mt-2">
            <CoralLink big>{m.closing.cta}</CoralLink>
          </div>
        </Reveal>
        <Reveal>
          <div className={cx("relative rotate-[1deg] rounded-xl bg-sheet p-5 text-sheet-ink sm:p-6 shadow-lift ring-1 ring-black/5 md:p-8", PRINTED)}>
            <div className="flex flex-wrap items-end justify-between gap-4 text-[.9rem]">
              <span className="flex items-end gap-2">Place <span className="inline-block w-36 border-b border-[#2a2d35] sm:w-40 pb-0.5 font-display text-[1.05rem] font-semibold text-[#1B3FB0]">Anand, Gujarat</span></span>
              <span className="flex items-center gap-2">Date <DateComb className="text-[#1B3FB0]" /></span>
            </div>
            <div className="relative mt-6 h-48 rounded border-[1.5px] border-dashed border-[#2a2d35]/50 md:h-56">
              <span aria-hidden="true" className="absolute bottom-3 left-4 font-display text-[2.6rem] font-bold leading-none text-[#2a2d35]/30">✕</span>
              <Scribble kind="signature" d={0.5} dur={2.2} width={3.4} className="absolute inset-x-[12%] bottom-[18%] top-[14%] text-[#1B3FB0]" />
              <Stamp thump d={2900} r={-9} tone="pen" className="absolute -top-5 right-0 bg-sheet text-[1.1rem] !text-[#1B3FB0] sm:-right-3">
                {m.paper.stampSign}
              </Stamp>
            </div>
            <p className="mt-3 border-t-[1.5px] border-[#2a2d35] pt-2 text-[.9rem] font-bold">
              Signature of Applicant <span className="font-body font-normal text-[#555]">· {m.paper.signLabel}</span>
            </p>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Footer · a counterfoil you tear off and keep.                        */
/* ------------------------------------------------------------------ */

function Slot({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={cx("grid min-w-0 content-start gap-2 border-b-[1.5px] border-r-[1.5px] border-ink p-4 sm:p-5", className)}>
      <span className="label-caps">{label}</span>
      {children}
    </div>
  );
}

export function Footer() {
  const { m } = useI18n();
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "end end"] });
  const y = useTransform(scrollYProgress, [0, 1], ["35%", "0%"]);
  return (
    <footer ref={ref} className="relative overflow-hidden bg-bg pt-6 text-ink">
      <Perforation label={m.paper.cutHere} />
      <div className="page-x pt-10">
        <div className="flex flex-wrap items-baseline justify-between gap-3 border-b-[1.5px] border-ink pb-3">
          <b className="label-caps !text-ink">{m.paper.counterfoil}</b>
          <span className="font-mono text-[.82rem] text-ink-3">{m.paper.formNo}</span>
        </div>
        <div className="grid grid-cols-2 border-l-[1.5px] border-ink lg:grid-cols-4">
          <Slot label="Bolo Seva" className="col-span-2">
            <Logo />
            <p className="max-w-[44ch] text-ink-2">{m.footer.tagline}</p>
          </Slot>
          <Slot label={m.paper.rows.languages}>
            <p className="font-display text-xl font-semibold">ગુજરાતી · English</p>
          </Slot>
          <Slot label={m.paper.rows.keys}>
            <p className="font-display text-xl font-semibold">{m.paper.rows.keysValue}</p>
          </Slot>
          <Slot label={m.paper.rows.run} className="col-span-2 lg:col-span-1">
            <code className="w-fit rounded-md bg-ink px-2.5 py-1 font-mono text-sm text-bg">docker compose up</code>
          </Slot>
          <Slot label={m.footer.product}>
            <nav aria-label={m.footer.product} className="-my-1.5 grid text-ink-2">
              <Link to="/desk" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.nav.desk}</Link>
              <a href="#safety" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.nav.safety}</a>
              <a href="#forms" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.nav.forms}</a>
            </nav>
          </Slot>
          <Slot label={m.footer.project}>
            <nav aria-label={m.footer.project} className="-my-1.5 grid text-ink-2">
              <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.footer.github}</a>
              <Link to="/admin" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.admin.title}</Link>
              <a href={`${REPO_URL}/blob/main/docs/design-rules.md`} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 w-fit items-center hover:text-ink hover:underline">{m.footer.plan}</a>
            </nav>
          </Slot>
          <Slot label={m.paper.rows.status} className="col-span-2 lg:col-span-1">
            <SetupStatus />
          </Slot>
        </div>
        <p className="mt-4 text-sm text-ink-3">{m.footer.notAffiliated}</p>
      </div>
      <motion.p
        aria-hidden="true"
        style={{ y }}
        className="mt-6 select-none whitespace-nowrap px-2 pb-[env(safe-area-inset-bottom,0px)] text-center font-display text-[clamp(4.5rem,19vw,17rem)] font-bold leading-[1.2] pt-[0.05em] -mb-[0.12em] bg-clip-text text-transparent [background-image:linear-gradient(180deg,rgb(var(--c-ink)/.85),rgb(var(--c-ink)/.06))]"
      >
        બોલો સેવા
      </motion.p>
    </footer>
  );
}
