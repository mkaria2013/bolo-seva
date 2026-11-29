import { motion } from "motion/react";
import { useEffect, useRef, useState, type PointerEvent } from "react";

import { cx } from "@/lib/cx";
import { speak, stopSpeaking } from "@/lib/speech";
import { CombCells } from "@/components/ui/CombCells";
import { Icon } from "@/components/ui/Icon";
import { useI18n } from "@/i18n";
import { FIELD_INFO, REQUIRED, SCRIPT, type Answer, type CardKind } from "@/features/desk/conversation/script";
import { filledCount, isDone, nextStep, type Action, type ConversationState, type Message } from "@/features/desk/conversation/reducer";

const LABEL: Record<string, { gu: string; en: string }> = {
  full_name: { gu: "પૂરું નામ", en: "Full Name" }, dob: { gu: "જન્મ તારીખ", en: "Date of Birth" },
  gender: { gu: "જાતિ", en: "Gender" }, mobile: { gu: "મોબાઇલ નંબર", en: "Mobile Number" },
};

function shown(field: string, v: string | undefined): string {
  if (!v) return "—";
  if (field === "dob") { const [y, m, d] = v.split("-"); return `${d}/${m}/${y}`; }
  if (field === "gender") return { M: "MALE", F: "FEMALE", T: "THIRD GENDER" }[v] ?? v;
  if (field === "mobile") return `${v.slice(0, 5)} ${v.slice(5)}`;
  return v;
}

function Digits({ value, changedAt = -1 }: { value: string; changedAt?: number }) {
  return (
    <div className="flex flex-nowrap gap-1" aria-label={value}>
      {value.split("").map((d, i) => (
        <span key={i} className={cx("grid h-9 w-7 shrink-0 place-items-center rounded border font-mono text-lg font-semibold text-pen", i === 5 && "ml-1.5", i === changedAt ? "border-warn bg-warn-soft" : "border-sheet-ink/60 bg-sheet")}>{d}</span>
      ))}
    </div>
  );
}

/** The cards that appear inside the conversation. Always light paper, readable on the navy chat. */
function ChatCard({ msg, conv }: { msg: Message; conv: ConversationState }) {
  const { m, pick, lang, digits } = useI18n();
  const d = m.desk;
  const label = (f: string) => (lang === "gu" ? LABEL[f]?.gu : LABEL[f]?.en) ?? f;
  const kind: CardKind | undefined = msg.card;
  const paper = "grid gap-2 rounded-2xl bg-sheet p-4 text-sheet-ink shadow-card ring-1 ring-line";
  const small = "text-xs text-[#6b6f78]";
  switch (kind) {
    case "explain": {
      const info = msg.field ? FIELD_INFO[msg.field] : undefined;
      if (!info || !msg.field) return null;
      return (
        <div className="grid gap-1.5 rounded-2xl bg-[#FFF3EC] p-4 text-navy shadow-card">
          <div className="flex items-center justify-between gap-2">
            <b className="inline-flex items-center gap-1.5"><Icon name="info" size={18} />{label(msg.field)}</b>
            <button type="button" onClick={() => speak(`${label(msg.field!)}. ${pick(info.what)} ${pick(info.why)}`, lang === "gu" ? "gu-IN" : "en-IN")} aria-label={m.common.readAloud} className="grid h-8 w-8 place-items-center rounded-full bg-white text-[#B4432A]"><Icon name="speaker" size={16} /></button>
          </div>
          <p>{pick(info.what)}</p>
          <p className="text-sm text-[#4B4F6B]">{pick(info.why)}</p>
          {info.example && <p className="text-xs"><span className="uppercase tracking-wider text-[#8A6A5E]">{m.common.example}</span> <span className="font-mono font-semibold tracking-wider text-pen">{info.example}</span></p>}
        </div>
      );
    }
    case "name":
      return <div className={paper}><span className={small}>{d.printedAs}</span><CombCells text={conv.values.full_name ?? ""} cells={24} cellClassName="text-[clamp(.5rem,1.5vw,.95rem)]" /><span className={small}>રમેશભાઈ પટેલ → RAMESHBHAI PATEL</span></div>;
    case "dob":
      return <div className={paper}><span className={small}>{d.printedAs}</span><CombCells text="17041991" cells={8} className="max-w-[60%]" cellClassName="text-base" /><span className={small}>DD MM YYYY</span></div>;
    case "mobile":
      return <div className={paper}><span className={small}>{d.checkDigits}</span><Digits value={conv.values.mobile ?? ""} changedAt={conv.corrected ? 9 : -1} /></div>;
    case "pending":
      return msg.field && msg.value ? (
        <div className={paper}>
          <span className={small}>{d.helperChanged} · {label(msg.field)}</span>
          {msg.field === "mobile" ? <Digits value={msg.value} changedAt={9} /> : <span className="font-mono text-xl font-semibold text-pen">{shown(msg.field, msg.value)}</span>}
          <span className={small}>{d.sayYesOnly}</span>
        </div>
      ) : null;
    case "summary":
      return (
        <div className={paper}>
          <span className={small}>{d.yourDetails}</span>
          {REQUIRED.map((f) => (
            <div key={f} className="flex items-baseline justify-between gap-3 border-b border-dashed border-[#e0e2e8] pb-1">
              <span className={small}>{label(f)}</span>
              <b className="font-mono text-pen">{shown(f, conv.values[f])}</b>
            </div>
          ))}
        </div>
      );
    case "req":
      return (
        <div className={paper}>
          <span className={small}>{d.forService}</span>
          <div className="grid grid-cols-4 gap-1.5 text-center">
            {[[4, d.toFill], [2, d.notNeeded], [1, d.ifUnder18], [1, d.youSign]].map(([n, t]) => (
              <div key={String(t)} className="rounded-xl bg-[#f1f2f6] px-1 py-2">
                <b className="block font-display text-2xl leading-none">{digits(n as number)}</b>
                <span className="text-[.7rem] leading-tight text-[#4d515b]">{t}</span>
              </div>
            ))}
          </div>
          <span className={small}>{d.keepReady}</span>
        </div>
      );
    case "facts":
    case "compare":
      return (
        <div className={paper}>
          <span className={small}>{d.facts.title} · {d.facts.interestNote}</span>
          <div className="flex justify-between border-b border-dashed border-[#e0e2e8] pb-1 text-sm"><span>{d.facts.interest}</span><b>{d.facts.interestValue}</b></div>
          <div className="flex justify-between border-b border-dashed border-[#e0e2e8] pb-1 text-sm"><span>{d.facts.minBalance}</span><b>{d.facts.minBalanceValue}</b></div>
          <div className="grid grid-cols-2 gap-2 text-sm">
            <div className="rounded-xl border border-[#e0e2e8] p-2"><b>Global</b><p className={small}>₹125 + GST · ATM ₹40,000/day</p></div>
            <div className="rounded-xl border border-[#e0e2e8] p-2"><b>Platinum</b><p className={small}>₹399 + GST · ATM ₹1,00,000/day</p></div>
          </div>
          <span className={small}>{d.facts.source}</span>
        </div>
      );
    case "done":
      return (
        <div className={cx(paper, "justify-items-center text-center")}>
          <span className="grid h-14 w-14 place-items-center rounded-full bg-ok text-white"><Icon name="check" size={30} /></span>
          <b>{d.formReady}</b>
          <span className={small}>{d.signEmpty}</span>
        </div>
      );
    default:
      return null;
  }
}

/** Push-to-talk for the demo: shows the answer arriving as a live transcript, then sends it. */
function useDemoMic(conv: ConversationState, busy: boolean, onSend: () => void, text: string) {
  const [listening, setListening] = useState(false);
  const [partial, setPartial] = useState("");
  const timer = useRef<number>();
  const downAt = useRef(0);
  const can = !busy && !conv.pending && Boolean(nextStep(conv)?.user) && conv.fetch !== 1 && conv.fetch !== 2;

  const start = (e: PointerEvent) => {
    if (!can) return;
    e.preventDefault();
    stopSpeaking(); // barge-in: the customer speaks, the agent stops
    setListening(true);
    downAt.current = performance.now();
    let i = 0;
    window.clearInterval(timer.current);
    timer.current = window.setInterval(() => {
      i = Math.min(text.length, i + 2);
      setPartial(text.slice(0, i));
      if (i >= text.length) window.clearInterval(timer.current);
    }, 45);
  };
  const stop = () => {
    if (!listening) return;
    const finish = () => {
      window.clearInterval(timer.current);
      setListening(false);
      setPartial("");
      onSend();
    };
    if (performance.now() - downAt.current < 250) window.setTimeout(finish, 1100);
    else finish();
  };
  useEffect(() => () => window.clearInterval(timer.current), []);
  return { can, listening, partial, start, stop };
}

/**
 * The customer's side: the conversation, big answer buttons and one big mic.
 * Built for first-time, non-technical users: one obvious action, large text,
 * every control labelled in words. `centered` keeps a comfortable reading
 * width when the chat fills the screen (before a form is open).
 */
export function ChatPanel({ conv, busy, act, big, centered = false }: { conv: ConversationState; busy: boolean; act: (a: Action) => void; big: boolean; centered?: boolean }) {
  const { m, pick, code, digits } = useI18n();
  const d = m.desk;
  const scroller = useRef<HTMLDivElement>(null);
  const lastAgent = [...conv.messages].reverse().find((x) => x.who === "agent")?.id;
  const nextUser = pick(nextStep(conv)?.user);
  const mic = useDemoMic(conv, busy, () => act({ type: "next", source: "voice" }), nextUser);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [conv.messages.length, busy]);

  const answers: Answer[] = conv.pending ? [] : (SCRIPT[conv.step]?.answers ?? []);
  const showExplainChip = Boolean(conv.current && !conv.explainOn && !conv.pending);
  // Centre the content in a 48rem column when the chat has the whole screen.
  const gutter = centered ? "px-[max(1rem,calc((100%-48rem)/2))]" : "px-4";

  return (
    <section aria-label={d.customerConversation} className="flex h-full min-h-0 flex-1 flex-col bg-band text-band-fg">
      <div className={cx("flex items-center justify-between gap-2 border-b border-band-fg/10 py-3", gutter)}>
        <span className="label-caps !text-band-muted">{d.customerConversation}</span>
        {conv.fetch === 3 && (
          <span className="flex gap-1.5" aria-label={`${filledCount(conv)}/${REQUIRED.length}`}>
            {REQUIRED.map((f) => (
              <i key={f} className={cx("h-2.5 w-2.5 rounded-full border-[1.5px]", conv.values[f] ? "border-ok bg-ok" : f === conv.current ? "border-now bg-now" : "border-band-muted")} />
            ))}
          </span>
        )}
      </div>

      <div ref={scroller} className={cx("flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto py-5", gutter)} aria-live="polite">
        <>
          {conv.messages.map((msg) => (
            <div key={msg.id} className={cx("pop-in grid gap-2", msg.who === "user" ? "justify-items-end" : "justify-items-start")}>
              {msg.who === "user" ? (
                <div className={cx("max-w-[88%] rounded-2xl rounded-tr-sm bg-band-fg px-4 py-2.5 font-medium text-band", big ? "text-xl" : "text-[1.08rem]")}>
                  {pick(msg.text)}
                  <small className="block text-[.7rem] font-normal opacity-60">{msg.source === "helper" ? m.common.typedByHelper : m.common.spoken}</small>
                </div>
              ) : (
                <div className={cx("grid max-w-[92%] grid-cols-[1fr_auto] items-start gap-1.5 rounded-2xl rounded-tl-sm bg-band-2 py-2.5 pl-3.5 pr-2", msg.id === lastAgent && "font-display font-semibold", msg.id === lastAgent && (big ? "text-[1.9rem] leading-tight" : "text-[1.5rem] leading-snug"), msg.id !== lastAgent && !big && "text-[1.05rem]", msg.side && "outline-dashed outline-1 outline-band-fg/25", big && msg.id !== lastAgent && "text-lg")}>
                  <span>{pick(msg.text)}</span>
                  <button type="button" onClick={() => speak(pick(msg.text), code)} aria-label={m.common.play} className="grid h-8 w-8 place-items-center rounded-full text-band-muted hover:bg-band-fg/10 hover:text-band-fg"><Icon name="speaker" size={16} /></button>
                </div>
              )}
              {msg.card && <div className="w-full"><ChatCard msg={msg} conv={conv} /></div>}
            </div>
          ))}
          {centered && conv.fetch === 0 && <HowItGoes />}
          {busy && (
            <div key="typing" className="pop-in flex w-fit gap-1.5 rounded-2xl bg-band-2 px-4 py-3.5" aria-label="…">
              {[0, 1, 2].map((i) => <i key={i} className="h-2 w-2 animate-blink rounded-full bg-band-muted" style={{ animationDelay: `${i * 150}ms` }} />)}
            </div>
          )}
        </>
      </div>

      {!isDone(conv) && (
        <div className={cx("grid gap-3 border-t border-band-fg/10 pb-4 pt-3", gutter)}>
          {!busy && (
            <div className="flex flex-wrap gap-2">
              {conv.pending ? (
                <>
                  <ChipButton primary big={big} onClick={() => act({ type: "answerPending", yes: true })}>{m.common.yes}</ChipButton>
                  <ChipButton big={big} onClick={() => act({ type: "answerPending", yes: false })}>{m.common.no}</ChipButton>
                </>
              ) : (
                answers.map((a, i) => (
                  <ChipButton
                    key={i}
                    big={big}
                    primary={a.act === "next"}
                    dashed={a.act.startsWith("side:")}
                    onClick={() => (a.act === "next" ? act({ type: "next", source: "voice" }) : a.act.startsWith("side:") ? act({ type: "side", key: a.act.slice(5) as never }) : undefined)}
                    disabledLook={a.act === "none"}
                  >
                    {pick(a)}
                  </ChipButton>
                ))
              )}
              {showExplainChip && <ChipButton dashed big={big} onClick={() => act({ type: "side", key: "explain" })}>{d.whatMeans}</ChipButton>}
            </div>
          )}
          <div className="grid justify-items-center gap-2">
            <p className="min-h-[1.25rem] text-center text-base font-semibold text-danger" aria-live="polite">{mic.listening ? mic.partial || d.listening : ""}</p>
            <button
              type="button"
              disabled={!mic.can}
              onPointerDown={mic.start}
              onPointerUp={mic.stop}
              onPointerCancel={mic.stop}
              aria-label={d.holdToSpeak}
              className={cx("relative grid h-[84px] w-[84px] touch-none place-items-center rounded-full shadow-[0_12px_30px_-12px_rgb(var(--c-coral))] transition-[colors,transform] active:scale-95", mic.listening ? "bg-danger text-white" : "bg-coral text-navy", !mic.can && "cursor-not-allowed bg-band-2 text-band-muted")}
            >
              {mic.listening && <span aria-hidden="true" className="absolute -inset-2 animate-ring rounded-full border-[3px] border-danger" />}
              <Icon name="mic" size={38} />
            </button>
            <span className="text-center text-[.95rem] font-semibold leading-snug text-band-fg">{conv.state === "FORM_FETCH" ? d.formOnItsWay : d.holdToSpeak}</span>
          </div>
          <span className="sr-only">{digits(filledCount(conv))}</span>
        </div>
      )}
    </section>
  );
}

function ChipButton({ children, onClick, primary, dashed, big, disabledLook }: { children: string; onClick?: () => void; primary?: boolean; dashed?: boolean; big?: boolean; disabledLook?: boolean }) {
  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.96 }}
      onClick={onClick}
      className={cx(
        "min-h-14 flex-1 basis-auto rounded-2xl border-2 px-5 py-2.5 text-center font-semibold leading-tight transition",
        big ? "text-[1.35rem]" : "text-lg",
        primary ? "border-coral bg-coral text-navy" : "border-band-muted/60 text-band-fg hover:bg-band-fg/10",
        dashed && "border-dashed text-band-muted",
        disabledLook && "opacity-60",
      )}
    >
      {children}
    </motion.button>
  );
}

/** Three pictures that tell a first-time user what will happen. Shown until a form is chosen. */
function HowItGoes() {
  const { m, digits } = useI18n();
  const icons = ["mic", "doc", "check"] as const;
  return (
    <ol aria-label={m.desk.howTitle} className="pop-in mt-3 grid grid-cols-3 gap-2 sm:mt-4 sm:gap-3">
      {m.desk.howSteps.map((step, i) => (
        <li key={step} className="relative grid justify-items-center gap-1.5 rounded-2xl border border-dashed border-band-fg/25 px-2 py-3 text-center sm:gap-2 sm:px-3 sm:py-5">
          <span className="absolute left-2.5 top-1.5 font-mono text-xs text-band-muted sm:left-3 sm:top-2 sm:text-sm">{digits(i + 1)}</span>
          <span className={cx("grid h-11 w-11 place-items-center rounded-full sm:h-14 sm:w-14", i === 0 ? "bg-coral text-navy" : "bg-band-2 text-band-fg")}>
            <Icon name={icons[i] ?? "check"} size={24} />
          </span>
          <b className="font-display text-[1rem] leading-tight sm:text-[1.2rem]">{step}</b>
        </li>
      ))}
    </ol>
  );
}
