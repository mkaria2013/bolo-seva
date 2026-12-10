import { motion } from "motion/react";
import { useEffect, useRef, useState, type FormEvent, type PointerEvent } from "react";

import { cx } from "@/lib/cx";
import { canListen, listen, speak, stopSpeaking, type Listener } from "@/lib/speech";
import { startRecording, type RecordError, type Recording } from "@/lib/recorder";
import { api } from "@/lib/api";
import type { FormDetail, LanguageCode, TurnResponse } from "@/lib/contracts";
import { readVoiceTransport } from "@/lib/voiceSocket";
import { useWsMic } from "@/features/desk/useWsMic";
import { CombCells } from "@/components/ui/CombCells";
import { Icon } from "@/components/ui/Icon";
import { useI18n } from "@/i18n";
import { REQUIRED, SCRIPT, type Answer, type CardKind } from "@/features/desk/conversation/script";
import { speaksAloud } from "@/features/desk/conversation/speakAloud";
import { fieldInfo } from "@/features/desk/conversation/fieldInfo";
import { filledCount, isDone, nextStep, type Action, type ConversationState, type Message, type Source } from "@/features/desk/conversation/reducer";
import { liveSuggestions } from "@/features/desk/conversation/live";
import { DownloadPdf } from "@/features/desk/DownloadPdf";

/** Each language in its own script, so the badge reads correctly for anyone. */
const LANGUAGE_NAME: Record<LanguageCode, string> = { "gu-IN": "ગુજરાતી", "en-IN": "English", "hi-IN": "हिन्दी", "mr-IN": "मराठी" };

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

/** The boxes this conversation fills: the chosen service's list when live, the demo's four otherwise. */
function planOf(conv: ConversationState, form?: FormDetail | null): readonly string[] {
  if (conv.mode === "live" && form && conv.serviceId) return form.services[conv.serviceId]?.require ?? REQUIRED;
  return REQUIRED;
}

/** The cards that appear inside the conversation. Always light paper, readable on the navy chat. */
function ChatCard({ msg, conv, form }: { msg: Message; conv: ConversationState; form?: FormDetail | null }) {
  const { m, pick, lang, digits } = useI18n();
  const d = m.desk;
  const def = (f: string) => form?.fields.find((x) => x.id === f);
  const label = (f: string) => {
    const field = def(f);
    return field ? pick(field.label) : ((lang === "gu" ? LABEL[f]?.gu : LABEL[f]?.en) ?? f);
  };
  const kind: CardKind | undefined = msg.card;
  const paper = "grid gap-2 rounded-2xl bg-sheet p-4 text-sheet-ink shadow-card ring-1 ring-line";
  const small = "text-xs text-[#6b6f78]";
  switch (kind) {
    case "explain": {
      const info = msg.field ? fieldInfo(msg.field, def(msg.field), form?.form_id) : undefined;
      if (!info || !msg.field) return null;
      return (
        <div className="grid gap-1.5 rounded-2xl bg-[#FFF3EC] p-4 text-navy shadow-card">
          <div className="flex items-center justify-between gap-2">
            <b className="inline-flex items-center gap-1.5"><Icon name="info" size={18} />{label(msg.field)}</b>
            <button type="button" onClick={() => speak(`${label(msg.field!)}. ${pick(info.what)} ${pick(info.why)}`, lang === "gu" ? "gu-IN" : lang === "hi" ? "hi-IN" : lang === "mr" ? "mr-IN" : "en-IN")} aria-label={m.common.readAloud} className="grid h-8 w-8 place-items-center rounded-full bg-white text-[#B4432A]"><Icon name="speaker" size={16} /></button>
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
          {planOf(conv, form).map((f) => (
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
          <DownloadPdf conv={conv} className="mt-1 w-full" />
        </div>
      );
    default:
      return null;
  }
}

/** "paused" and "dropped" come only from the opt-in socket microphone (`?voice=ws`, useWsMic.ts). */
type MicProblem = "nosupport" | "denied" | "nospeech" | "fallback" | "paused" | "dropped" | null;

/** A press shorter than this is a tap: the mic keeps listening and stops by itself. */
const TAP_MS = 350;

/**
 * Real push-to-talk (live mode): the browser's speech engine (Chrome, Edge),
 * the keyless path of docs/design-rules.md Hold to speak, release to send.
 * The partial transcript shows while speaking; the agent stops talking at once.
 */
function useLiveMic(enabled: boolean, lang: LanguageCode, onFinal: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [partial, setPartial] = useState("");
  const [problem, setProblem] = useState<MicProblem>(null);
  const rec = useRef<Listener | null>(null);
  const last = useRef("");
  const done = useRef(true);
  const downAt = useRef(0);
  const supported = canListen();

  const finish = (text: string, why: MicProblem = null) => {
    if (done.current) return; // onerror and onend can both arrive
    done.current = true;
    rec.current = null;
    setListening(false);
    setPartial("");
    const said = text.trim() || last.current.trim();
    if (said && why !== "denied") onFinal(said);
    else setProblem(why ?? "nospeech");
  };

  const start = (e: PointerEvent) => {
    if (!enabled) return;
    e.preventDefault();
    if (rec.current) {
      rec.current.stop(); // a second tap while listening: done now
      return;
    }
    downAt.current = performance.now();
    if (!supported) {
      setProblem("nosupport");
      return;
    }
    stopSpeaking(); // barge-in
    setProblem(null);
    setPartial("");
    last.current = "";
    done.current = false;
    setListening(true);
    rec.current = listen(lang, {
      onPartial: (t) => {
        last.current = t;
        setPartial(t);
      },
      onFinal: (t) => finish(t),
      onError: (code) => finish("", code === "not-allowed" || code === "service-not-allowed" ? "denied" : code === "no-speech" ? "nospeech" : null),
    });
    if (!rec.current) {
      done.current = true;
      setListening(false);
      setProblem("nosupport");
    }
  };
  // A quick tap keeps listening: the browser's engine ends by itself when the customer stops (C3.3).
  const stop = () => {
    if (performance.now() - downAt.current >= TAP_MS) rec.current?.stop();
  };
  useEffect(() => () => rec.current?.abort(), []);
  return { can: enabled, listening, partial, problem, start, stop };
}

/**
 * Push-to-talk with the server's speech provider (Sarvam). Hold to record,
 * release to send the recording (16 kHz WAV) to POST /api/speech/stt.
 * If the server has no provider after all, `onFallback` switches the desk to
 * the browser's speech engine for the rest of the session.
 */
function useServerMic(enabled: boolean, lang: LanguageCode, onFinal: (text: string) => void, onFallback: () => void) {
  const [listening, setListening] = useState(false);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<MicProblem>(null);
  const rec = useRef<Recording | null>(null);
  const released = useRef(false);
  const tapped = useRef(false); // a quick tap: the silence detector ends the recording
  const opening = useRef(false);
  const gone = useRef(false);
  const downAt = useRef(0);

  const send = (r: Recording) => {
    rec.current = null;
    setListening(false);
    setWorking(true);
    r.stop()
      .then(({ wav }) => api.speechToText(wav, lang))
      .then((res) => {
        if (res.useBrowser) {
          setProblem("fallback");
          onFallback();
        } else if (res.text?.trim()) onFinal(res.text);
        else setProblem("nospeech");
      })
      .catch((err: unknown) => setProblem(err === "denied" ? "denied" : err === "empty" ? "nospeech" : "nosupport"))
      .finally(() => setWorking(false));
  };

  const onSilence = (spoke: boolean) => {
    const r = rec.current;
    if (!tapped.current || !r) return; // held: the customer decides when to stop
    if (spoke) send(r);
    else {
      rec.current = null;
      r.cancel();
      setListening(false);
      setProblem("nospeech");
    }
  };

  const start = (e: PointerEvent) => {
    if (!enabled || working) return;
    e.preventDefault();
    if (rec.current) {
      send(rec.current); // a second tap while listening: done now
      return;
    }
    if (opening.current) return; // the microphone is still opening (a permission prompt): one at a time
    stopSpeaking(); // barge-in
    setProblem(null);
    released.current = false;
    tapped.current = false;
    downAt.current = performance.now();
    opening.current = true;
    setListening(true);
    startRecording({ onSilence })
      .then((r) => {
        opening.current = false;
        if (gone.current) return r.cancel(); // the desk closed while the mic opened: release it
        rec.current = r;
        if (released.current && !tapped.current) send(r); // released (held long) before the mic opened
      })
      .catch((err: RecordError) => {
        opening.current = false;
        setListening(false);
        setProblem(err === "denied" ? "denied" : "nosupport");
      });
  };
  const stop = () => {
    if (released.current) return;
    released.current = true;
    if (performance.now() - downAt.current < TAP_MS) {
      tapped.current = true; // tap and speak: it stops by itself (C3.3)
      return;
    }
    if (rec.current) send(rec.current);
  };
  useEffect(() => {
    // Set on every mount: React's development mode mounts, unmounts and mounts again,
    // and a "gone" left true by the first unmount would cancel every recording.
    gone.current = false;
    return () => {
      gone.current = true;
      rec.current?.cancel();
    };
  }, []);
  return { can: enabled && !working, listening, working, partial: "", problem, start, stop };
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
export function ChatPanel({
  conv,
  busy,
  act,
  send,
  big,
  centered = false,
  form,
  sttProvider = null,
  onSttFallback,
  voiceSession,
  onVoiceTurn,
}: {
  conv: ConversationState;
  busy: boolean;
  act: (a: Action) => void;
  /** Live mode: send an answer to the engine. */
  send?: (text: string, source: Source) => void;
  /** The form on screen, for its labels and its list of boxes. */
  form?: FormDetail | null;
  /** The server's speech-to-text provider ("sarvam"), or null for the browser's engine. */
  sttProvider?: string | null;
  /** The server could not listen after all: use the browser from now on. */
  onSttFallback?: () => void;
  /** Only with `?voice=ws`: the live session id, for the voice socket. */
  voiceSession?: { readonly current: string | null };
  /** Only with `?voice=ws`: a turn that ran on the voice socket, to show and apply. */
  onVoiceTurn?: (heard: string, res: TurnResponse) => void;
  big: boolean;
  centered?: boolean;
}) {
  const { m, pick, code, digits } = useI18n();
  const d = m.desk;
  const scroller = useRef<HTMLDivElement>(null);
  const lastAgent = [...conv.messages].reverse().find((x) => x.who === "agent")?.id;
  const nextUser = pick(nextStep(conv)?.user);
  const live = conv.mode === "live";
  const demoMic = useDemoMic(conv, busy, () => act({ type: "next", source: "voice" }), nextUser);
  // The form being made ends the questions, except the last one: "shall I send it to your
  // WhatsApp?". While the agent waits for that answer the box and the microphone stay.
  const answering = !isDone(conv) || conv.deliveryOpen;
  const micOn = live && !busy && answering;
  const lang = conv.language ?? code;
  const browserMic = useLiveMic(micOn && !sttProvider, lang, (t) => send?.(t, "voice"));
  // Opt-in (`?voice=ws`): the microphone over /ws/voice. Without the flag `wsMic` is inert
  // (active, working and dropped stay false), so every line below gives what it gave before.
  const [wsFlag] = useState(() => readVoiceTransport() === "ws");
  const wsSpoken = useRef(false);
  const wsMic = useWsMic({
    enabled: wsFlag && live && !!sttProvider && answering,
    busy,
    lang,
    session: voiceSession,
    onTurn: (heard, res, spokenBySocket) => {
      wsSpoken.current = spokenBySocket; // the socket's audio speaks this reply: not a second time below
      onVoiceTurn?.(heard, res);
    },
  });
  const serverMic = useServerMic(micOn && !!sttProvider && !wsMic.active && !wsMic.working, lang, (t) => send?.(t, "voice"), () => onSttFallback?.());
  const restMic = sttProvider ? serverMic : { ...browserMic, working: false };
  // The socket path was given up a moment ago: say so once, on the microphone that took over.
  const saysDropped = wsMic.dropped && !restMic.listening && !restMic.working && !restMic.problem;
  const liveMic = wsMic.active ? wsMic : saysDropped ? { ...restMic, problem: "dropped" as MicProblem } : restMic;
  const mic = live ? liveMic : { ...demoMic, problem: null as MicProblem, working: false };
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLInputElement>(null);
  // Spelling mode: the box opens with the spelling the agent heard, so only the
  // wrong letters need changing (by typing, or by tapping a letter tile).
  useEffect(() => {
    if (!conv.spelling) return;
    setDraft(conv.lastHeard ?? "");
    window.setTimeout(() => input.current?.focus(), 50);
  }, [conv.spelling, conv.lastHeard]);
  /** Tap a letter: select it in the box, so the next key replaces it. */
  const pickLetter = (i: number) => {
    const el = input.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(i, i + 1);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!draft.trim() || busy) return;
    send?.(draft, "typed");
    setDraft("");
  };
  // Live: read each new reply aloud in the conversation language. The mic cuts it off (barge-in).
  const spoken = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!live || lastAgent === undefined || lastAgent === spoken.current) return;
    spoken.current = lastAgent;
    const msg = conv.messages.find((x) => x.id === lastAgent);
    const bySocket = wsSpoken.current; // true only for a reply the voice socket speaks itself (`?voice=ws`)
    wsSpoken.current = false;
    if (msg && speaksAloud(msg.card) && !bySocket) speak(pick(msg.text), conv.language ?? code);
  }, [live, lastAgent, conv.messages, conv.language, code, pick]);

  // The engine offers typing after two failed answers: bring the keyboard up.
  useEffect(() => {
    if (conv.offerTyping) input.current?.focus();
  }, [conv.offerTyping]);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [conv.messages.length, busy]);
  // A hidden list cannot scroll. When it shows again (the Chat tab on a phone) or gets
  // shorter (the keyboard opens), jump back to the newest question.
  useEffect(() => {
    const el = scroller.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let last = el.clientHeight;
    const ro = new ResizeObserver(() => {
      const h = el.clientHeight;
      if (h !== last && h > 0) el.scrollTop = el.scrollHeight;
      last = h;
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const answers: Answer[] = live || conv.pending ? [] : (SCRIPT[conv.step]?.answers ?? []);
  const suggestions = live ? liveSuggestions(conv, form) : [];
  const showExplainChip = Boolean(conv.current && !conv.explainOn && !conv.pending);
  // Centre the content in a 48rem column when the chat has the whole screen.
  const gutter = centered ? "px-[max(1rem,calc((100%-48rem)/2))]" : "px-4";

  const micStatus = mic.listening || mic.working || Boolean(mic.problem);
  /** The one big mic. `inline` is the smaller one inside the answer box on phones. */
  const micButton = (className: string, inline = false) => (
    <button
      type="button"
      disabled={!mic.can}
      onPointerDown={mic.start}
      onPointerUp={mic.stop}
      onPointerCancel={mic.stop}
      onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if ((e.key === "Enter" || e.key === " ") && !e.repeat) {
          e.preventDefault();
          mic.start({ preventDefault: () => undefined } as unknown as PointerEvent);
          mic.stop();
        }
      }}
      aria-label={d.holdToSpeak}
      data-mic={inline ? "inline" : "big"}
      className={cx(
        "relative grid shrink-0 touch-none select-none place-items-center rounded-full transition-[colors,transform] active:scale-95",
        inline ? "h-11 w-11" : "h-14 w-14 shadow-[0_12px_30px_-12px_rgb(var(--c-coral))] sm:h-[84px] sm:w-[84px]",
        mic.listening ? "bg-danger text-white" : "bg-coral text-navy",
        !mic.can && "cursor-not-allowed bg-band-2 text-band-muted",
        className,
      )}
    >
      {mic.listening && <span aria-hidden="true" className={cx("absolute animate-ring rounded-full border-[3px] border-danger", inline ? "-inset-1" : "-inset-2")} />}
      <Icon name="mic" size={inline ? 22 : 30} />
    </button>
  );

  return (
    <section aria-label={d.customerConversation} className="flex h-full min-h-0 flex-1 flex-col bg-band text-band-fg">
      <div className={cx("flex flex-wrap items-center justify-between gap-2 border-b border-band-fg/10 py-2 sm:py-3", gutter, !live && "max-md:hidden")}>
        <span className="flex min-w-0 items-center gap-2">
          <span className="label-caps !text-band-muted max-sm:sr-only">{d.customerConversation}</span>
          {live && (
            <span className="rounded-full bg-band-2 px-2 py-0.5 text-xs font-semibold" title={d.listenedBy}>
              🎙 {sttProvider === "sarvam" || sttProvider === "hosted" ? "Sarvam" : sttProvider ?? d.micBrowser}
            </span>
          )}
          {live && conv.language && (
            <span className="rounded-full border border-band-fg/20 px-2 py-0.5 text-xs font-semibold" title={d.conversationLanguage}>
              {LANGUAGE_NAME[conv.language]}
            </span>
          )}
        </span>
        {conv.fetch === 3 && (
          <span className="flex flex-wrap gap-1.5 max-md:hidden" aria-label={`${filledCount(conv)}/${planOf(conv, form).length}`}>
            {planOf(conv, form).map((f) => (
              <i key={f} className={cx("h-2.5 w-2.5 rounded-full border-[1.5px]", conv.values[f] != null && conv.heard !== f ? "border-ok bg-ok" : f === conv.current ? "border-now bg-now" : "border-band-muted")} />
            ))}
          </span>
        )}
      </div>

      <div ref={scroller} className={cx("flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto overscroll-contain py-3 sm:gap-3 sm:py-5", gutter)} aria-live="polite">
        <>
          {conv.messages.map((msg) => (
            <div key={msg.id} className={cx("pop-in grid gap-2", msg.who === "user" ? "justify-items-end" : "justify-items-start")}>
              {msg.who === "user" ? (
                <div className={cx("max-w-[85%] break-words rounded-2xl rounded-tr-sm bg-band-fg px-3.5 py-2 font-medium text-band sm:px-4 sm:py-2.5", big ? "text-lg sm:text-xl" : "text-base sm:text-[1.08rem]")}>
                  {pick(msg.text)}
                  <small className="block text-[.7rem] font-normal opacity-60">{msg.source === "helper" ? m.common.typedByHelper : msg.source === "typed" ? m.common.typed : m.common.spoken}</small>
                </div>
              ) : (
                <div className={cx("grid max-w-[92%] grid-cols-[minmax(0,1fr)_auto] items-start gap-1 break-words rounded-2xl rounded-tl-sm bg-band-2 py-2 pl-3.5 pr-1.5 sm:gap-1.5 sm:py-2.5 sm:pr-2", msg.id === lastAgent && "font-display font-semibold", msg.id === lastAgent && (big ? "text-[1.5rem] leading-tight sm:text-[1.9rem]" : "text-[1.2rem] leading-snug sm:text-[1.5rem]"), msg.id !== lastAgent && !big && "text-base sm:text-[1.05rem]", msg.side && "outline-dashed outline-1 outline-band-fg/25", big && msg.id !== lastAgent && "text-lg")}>
                  <span>{pick(msg.text)}</span>
                  <button type="button" onClick={() => speak(pick(msg.text), live && conv.language ? conv.language : code)} aria-label={m.common.play} className="-my-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-full text-band-muted hover:bg-band-fg/10 hover:text-band-fg"><Icon name="speaker" size={16} /></button>
                </div>
              )}
              {msg.card && <div className="w-full"><ChatCard msg={msg} conv={conv} form={form} /></div>}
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

      {answering && (
        <div className={cx("grid grid-cols-[minmax(0,1fr)] gap-2 border-t border-band-fg/10 pb-2.5 pt-2 sm:gap-3 sm:pb-4 sm:pt-3", gutter)}>
          {!busy && (
            // Phones: one row that scrolls sideways, so many answers never push the chat off screen.
            <div className="no-scrollbar flex gap-2 max-sm:-mx-4 max-sm:overflow-x-auto max-sm:px-4 sm:flex-wrap">
              {live ? (
                suggestions.map((t, i) => (
                  <ChipButton key={t} big={big} primary={i === 0} onClick={() => send?.(t, "typed")}>
                    {t}
                  </ChipButton>
                ))
              ) : conv.pending ? (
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
          {live && (
            <form onSubmit={submit} className="grid grid-cols-[minmax(0,1fr)] gap-2">
              {conv.offerTyping && !conv.spelling && <p className="pop-in text-center text-[.95rem] font-semibold text-now">{d.typingOffer}</p>}
              {conv.spelling && (
                <div className="pop-in grid gap-2 rounded-2xl bg-band-2 p-3">
                  <p className="text-center text-[.95rem] font-semibold text-now">{d.spellHint}</p>
                  {draft.trim() && (
                    <div className="flex flex-wrap justify-center gap-1" aria-label={d.spellTiles}>
                      {[...draft.toUpperCase()].map((ch, i) =>
                        ch === " " ? (
                          <span key={i} className="w-3" aria-hidden="true" />
                        ) : (
                          <button
                            key={i}
                            type="button"
                            onClick={() => pickLetter(i)}
                            aria-label={`${d.spellFix} ${i + 1}: ${ch}`}
                            className="grid h-11 w-9 place-items-center rounded-lg border-2 border-band-fg/30 bg-surface font-mono text-lg font-bold text-ink hover:border-now focus-visible:border-now"
                          >
                            {ch}
                          </button>
                        ),
                      )}
                    </div>
                  )}
                </div>
              )}
              <div className={cx("flex items-center gap-1.5 rounded-2xl border-2 bg-surface p-1 transition-colors sm:gap-2 sm:p-1.5", conv.offerTyping || conv.spelling ? "border-now" : "border-line focus-within:border-ink")}>
                <input
                  ref={input}
                  maxLength={500}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder={d.typeAnswer}
                  aria-label={d.typeAnswer}
                  enterKeyHint="send"
                  autoComplete="off"
                  className={cx("min-h-11 min-w-0 flex-1 bg-transparent px-2.5 text-ink outline-none placeholder:text-ink-3 sm:px-3", big ? "text-xl" : "text-[1.0625rem] sm:text-lg")}
                />
                <button type="submit" disabled={!draft.trim() || busy} aria-label={d.send} className={cx("inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-ink px-4 font-semibold text-bg transition disabled:opacity-40 sm:min-h-12 sm:px-5", !draft.trim() && "max-sm:hidden")}>
                  <Icon name="send" size={18} />
                  <span className="max-[359px]:sr-only">{d.send}</span>
                </button>
                {/* Phones: the mic sits in the answer box (as in WhatsApp) and gives way to Send while typing. */}
                {!draft.trim() && micButton("sm:hidden", true)}
              </div>
            </form>
          )}
          <div className={cx("grid grid-cols-[minmax(0,1fr)] justify-items-center gap-1.5 sm:gap-2", live && !micStatus && "max-sm:hidden")}>
            <p className={cx("text-center text-sm font-semibold sm:min-h-[1.25rem] sm:text-base", mic.listening ? "text-now" : "text-danger", !micStatus && "max-sm:hidden")} aria-live="polite">{mic.listening ? mic.partial || d.listening : mic.working ? d.micWorking : mic.problem === "nosupport" ? d.micNoSupport : mic.problem === "denied" ? d.micDenied : mic.problem === "nospeech" ? d.micNoSpeech : mic.problem === "fallback" ? d.micFallback : mic.problem === "paused" ? m.voiceWs.paused : mic.problem === "dropped" ? m.voiceWs.dropped : ""}</p>
            {micButton(live ? "max-sm:hidden" : "")}
            <span className={cx("text-center text-[.8125rem] font-semibold leading-snug text-band-fg sm:text-[.95rem]", live && "max-sm:hidden")}>{conv.state === "FORM_FETCH" ? d.formOnItsWay : d.holdToSpeak}</span>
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
        "min-h-12 flex-1 basis-auto rounded-2xl border-2 px-4 py-2 text-center font-semibold leading-tight transition max-sm:shrink-0 max-sm:whitespace-nowrap sm:min-h-14 sm:px-5 sm:py-2.5",
        big ? "text-[1.25rem] sm:text-[1.35rem]" : "text-[1.0625rem] sm:text-lg",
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
    <ol aria-label={m.desk.howTitle} className="pop-in mt-2 grid grid-cols-3 gap-2 sm:mt-4 sm:gap-3">
      {m.desk.howSteps.map((step, i) => (
        <li key={step} className="relative grid content-start justify-items-center gap-1.5 rounded-2xl border border-dashed border-band-fg/25 px-1.5 py-2.5 text-center sm:gap-2 sm:px-3 sm:py-5">
          <span className="absolute left-2.5 top-1.5 font-mono text-xs text-band-muted sm:left-3 sm:top-2 sm:text-sm">{digits(i + 1)}</span>
          <span className={cx("grid h-9 w-9 place-items-center rounded-full sm:h-14 sm:w-14", i === 0 ? "bg-coral text-navy" : "bg-band-2 text-band-fg")}>
            <Icon name={icons[i] ?? "check"} size={20} />
          </span>
          <b className="font-display text-[.875rem] leading-tight min-[380px]:text-[.9375rem] sm:text-[1.2rem]">{step}</b>
        </li>
      ))}
    </ol>
  );
}
