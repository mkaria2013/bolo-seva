import { motion } from "motion/react";
import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from "react";

import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { isStale } from "@/lib/freshness";
import { spring } from "@/lib/motion";
import { useAsync } from "@/lib/useAsync";
import { useTheme } from "@/lib/theme";
import { Link, useRouter } from "@/app/router";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Logo } from "@/components/ui/Logo";
import { Pill } from "@/components/ui/Pill";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";
import { LANG_CODE, VISIBLE_LANGS, useI18n } from "@/i18n";
import type { Lang } from "@/lib/contracts";
import { ChatPanel } from "@/features/desk/ChatPanel";
import { FormViewer } from "@/features/desk/FormViewer";
import { useDocPrefill } from "@/features/desk/aadhaarQr";
import { DocCapture } from "@/features/desk/DocCapture";
import { GuidePanel, type GuideTab } from "@/features/desk/GuidePanel";
import { isUploadedForm } from "@/features/desk/upload";
import { DEMO_FORM_ID } from "@/features/desk/conversation/script";
import { filledCount, isDone, requiredCount } from "@/features/desk/conversation/reducer";
import { useDeskConversation } from "@/features/desk/conversation/useConversation";
import { useServerSpeech } from "@/lib/serverSpeech";
import { liveSuggestions } from "@/features/desk/conversation/live";
import { useA11y } from "@/lib/a11y";
import { stopSpeaking } from "@/lib/speech";
import { OfflineBanner } from "@/components/ui/OfflineBanner";
import { isKioskUrl } from "@/features/desk/kiosk";
import { KioskBar, KioskCountdown, useKiosk } from "@/features/desk/useKiosk";

/** True at the laptop breakpoint (Tailwind lg, 1024px), where the guide is its own column. */
/** The form the stage demo (/desk?demo=1) opens on: the bank's real savings form. */
const DEMO_FORM = { form_id: "bob_aof_individual", service_id: "savings_regular" } as const;

function useWide() {
  const query = "(min-width: 1024px)";
  const [wide, setWide] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return wide;
}

/**
 * The height that is really visible. On phones the keyboard covers part of a
 * `fixed inset-0` page (iOS does not resize it), which hid the answer box; the
 * desk follows the visual viewport instead, so the box stays above the keyboard.
 */
function useVisibleHeight() {
  const [h, setH] = useState<number | null>(null);
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;
    const on = () => {
      setH(Math.round(vv.height));
      // iOS scrolls the page up when the keyboard opens; keep the desk pinned to the top.
      if (window.scrollY) window.scrollTo(0, 0);
    };
    on();
    vv.addEventListener("resize", on);
    vv.addEventListener("scroll", on);
    return () => {
      vv.removeEventListener("resize", on);
      vv.removeEventListener("scroll", on);
    };
  }, []);
  return h;
}

/** On phones only one pane shows at a time. */
type Pane = "chat" | "form";

/** Consent before anything starts. The desk stays locked until it is given. */
function ConsentGate({ onAgree }: { onAgree: () => void }) {
  const { m } = useI18n();
  const [checked, setChecked] = useState(false);
  return (
    <div className="fixed inset-0 z-[70] grid place-items-center bg-navy/70 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="consent-title">
      <div className="pop-in grid max-w-md gap-5 rounded-3xl bg-surface p-7 text-ink shadow-lift">
        <span className="grid h-14 w-14 place-items-center rounded-2xl bg-ink text-bg"><Icon name="shield" size={28} /></span>
        <h2 id="consent-title" className="text-2xl font-bold">{m.desk.consentTitle}</h2>
        <label className="flex cursor-pointer gap-3 text-[1.1rem] leading-relaxed">
          <input autoFocus type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} className="mt-1 h-7 w-7 shrink-0 accent-navy" />
          <span>{m.desk.consent}</span>
        </label>
        <Button variant="primary" size="lg" icon="mic" disabled={!checked} onClick={onAgree}>{m.desk.consentStart}</Button>
      </div>
    </div>
  );
}

/** Before leaving a form half filled: stay is the default, leaving is the second choice. */
function ConfirmLeave({ onStay, onLeave }: { onStay: () => void; onLeave: () => void }) {
  const { m } = useI18n();
  return (
    <div className="fixed inset-0 z-[80] grid place-items-center bg-navy/70 p-4 backdrop-blur-sm" role="alertdialog" aria-modal="true" aria-labelledby="leave-title" aria-describedby="leave-body" onKeyDown={(e) => e.key === "Escape" && onStay()}>
      <div className="pop-in grid w-full max-w-md gap-4 rounded-3xl bg-surface p-6 text-ink shadow-lift sm:p-7">
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-warn-soft text-warn"><Icon name="info" size={24} /></span>
        <h2 id="leave-title" className="text-xl font-bold sm:text-2xl">{m.desk.leaveTitle}</h2>
        <p id="leave-body" className="text-[1.05rem] leading-relaxed text-ink-2">{m.desk.leaveBody}</p>
        <div className="grid gap-2 sm:grid-cols-2">
          <Button autoFocus variant="primary" size="lg" onClick={onStay}>{m.desk.leaveStay}</Button>
          <Button size="lg" onClick={onLeave} className="!border-danger !text-danger">{m.desk.leaveGo}</Button>
        </div>
      </div>
    </div>
  );
}

/** Less-used controls (theme, full screen) live here, so the bar stays simple. */
interface PhoneControls {
  explainOn: boolean;
  onExplain: (on: boolean) => void;
  big: boolean;
  onBig: () => void;
  onNextCustomer: () => void;
  onPanel: () => void;
}

function MoreMenu({ onFullScreen, onScan, phone }: { onFullScreen: () => void; onScan: () => void; phone: PhoneControls }) {
  const { m } = useI18n();
  const { theme, toggle } = useTheme();
  const a11y = useA11y();
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <Button variant="onDark" size="sm" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen((o) => !o)}>
        <span aria-hidden="true" className="text-lg leading-none">⋯</span>
        <span className="max-md:sr-only">{m.desk.more}</span>
      </Button>
      {open && (
        <>
          <button type="button" aria-label={m.common.close} className="fixed inset-0 z-40 cursor-default" onClick={() => setOpen(false)} />
          <div role="menu" className="pop-in absolute right-0 top-[calc(100%+8px)] z-50 grid w-64 gap-1 rounded-2xl border border-line bg-surface p-2 text-ink shadow-lift">
            {/* Phones: the bar keeps only the essentials; these move here. */}
            <div className="grid gap-1 border-b border-line pb-1 md:hidden">
              <button role="menuitemcheckbox" aria-checked={phone.explainOn} type="button" onClick={() => { phone.onExplain(!phone.explainOn); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
                <span aria-hidden="true" className={cx("grid h-5 w-5 place-items-center rounded border-2", phone.explainOn ? "border-ok bg-ok text-white" : "border-ink-3")}>{phone.explainOn ? "✓" : ""}</span>
                {m.desk.explainEach}
              </button>
              <button role="menuitemcheckbox" aria-checked={phone.big} type="button" onClick={() => { phone.onBig(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
                <span aria-hidden="true" className="w-5 font-bold">A+</span>
                {m.desk.largerText}
              </button>
              <button role="menuitem" type="button" onClick={() => { phone.onPanel(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
                <Icon name="info" size={18} />
                {m.desk.panelOpen}
              </button>
              <button role="menuitem" type="button" onClick={() => { phone.onNextCustomer(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
                <Icon name="restart" size={18} />
                {m.desk.nextCustomer}
              </button>
            </div>
            {/* Accessibility mode: larger text, stronger contrast, a slower voice. Remembered on this device. */}
            <button role="menuitemcheckbox" aria-checked={a11y.on} type="button" onClick={() => { a11y.toggle(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
              <span aria-hidden="true" className={cx("grid h-5 w-5 shrink-0 place-items-center rounded border-2", a11y.on ? "border-ok bg-ok text-white" : "border-ink-3")}>{a11y.on ? "✓" : ""}</span>
              {m.a11y.toggle}
            </button>
            <button role="menuitem" type="button" onClick={() => { toggle(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
              <span aria-hidden="true" className="text-lg">{theme === "dark" ? "☀" : "☾"}</span>
              {theme === "dark" ? m.theme.toLight : m.theme.toDark}
            </button>
            <button role="menuitem" type="button" onClick={() => { onScan(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
              <Icon name="doc" size={18} />
              {m.capture.open}
            </button>
            <Link role="menuitem" to="/admin" className="flex min-h-12 items-center gap-3 rounded-xl px-3 hover:bg-surface-2">
              <Icon name="info" size={18} />
              {m.admin.title}
            </Link>
            <button role="menuitem" type="button" onClick={() => { onFullScreen(); setOpen(false); }} className="flex min-h-12 items-center gap-3 rounded-xl px-3 text-left hover:bg-surface-2">
              <Icon name="expand" size={18} />
              {m.desk.fullScreen}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

/**
 * The full-screen helper desk, in three stages so a first-time user only ever
 * sees what matters now:
 *  1. Only the chat, full width: one question, big answer buttons, one big mic.
 *  2. When a form is asked for, the form slides in on the right and fills live.
 *  3. Guide, all boxes and the log open in a side panel only when wanted.
 */
export default function DeskPage() {
  const { m, fmt, pick, digits, code, setLang } = useI18n();
  const toast = useToast();
  const { state: conv, busy, act, send, start, mode, setLanguage, sessionRef, applyVoiceTurn } = useDeskConversation();
  // Details read from the Aadhaar QR: each is sent as a typed answer when its box is asked,
  // so the customer still hears it and says yes (plan item F-6).
  const offerFromCard = useDocPrefill(conv, busy, () => (mode === "live" ? sessionRef.current : null), send);
  // Sarvam (or another server provider) when its key is set; the browser otherwise.
  const speech = useServerSpeech();
  // The latest state, for the development-only auto-play below.
  const latest = useRef({ conv, busy });
  latest.current = { conv, busy };
  const [agreed, setAgreed] = useState(false);
  // Chosen on the search page (/forms): the desk opens on that bank's form and service.
  const preset = useMemo(() => {
    const q = new URLSearchParams(window.location.search);
    // /desk?demo=1 (the stage demo): straight to the bank's savings form, no bank
    // or service question. Nothing is pre-filled; every answer is still spoken.
    const demo = q.get("demo") === "1";
    const form = q.get("form") ?? (demo ? DEMO_FORM.form_id : null);
    const service = q.get("service") ?? (demo && !q.get("form") ? DEMO_FORM.service_id : null);
    // An uploaded form (/upload) comes without a service: the engine takes the form's only one, or asks.
    return form ? { form_id: form, ...(service ? { service_id: service } : {}) } : null;
  }, []);
  const [big, setBig] = useState(false);
  // Phones: a page at full width is about 340 px and its letters about 5 px, so
  // the form opens zoomed in and the box being filled is scrolled to the middle.
  const [zoom, setZoom] = useState(() => (typeof window !== "undefined" && window.innerWidth < 640 ? 1.7 : 1));
  const [tab, setTab] = useState<GuideTab>("guide");
  const [picked, setPicked] = useState<string | null>(null);
  const [pane, setPane] = useState<Pane>("chat");
  const [panel, setPanel] = useState(false);
  const [formDot, setFormDot] = useState(false);
  const [scan, setScan] = useState(false);
  const wide = useWide();
  const visibleHeight = useVisibleHeight();

  // The form pane appears as soon as the customer asks for a form.
  const formOpen = conv.fetch > 0;
  const formReady = conv.fetch === 3;
  // Live: the form the engine chose. Demo: the demo form.
  const formId = conv.mode === "live" ? conv.formId : DEMO_FORM_ID;
  const { state: formState, retry } = useAsync((signal) => (formReady && formId ? api.form(formId, signal) : Promise.resolve(null)), [formReady, formId]);
  const form = formState.status === "ok" ? formState.data : null;
  // The explanations name boxes by this form's own labels (any bank's form).
  useEffect(() => {
    if (!form) return;
    const labels = Object.fromEntries(form.fields.map((f) => [f.id, { gu: f.label.gu ?? f.label.en, en: f.label.en, hi: f.label.hi ?? undefined, mr: f.label.mr ?? undefined }]));
    act({ type: "labels", labels });
    // Only when the form changes: `act` is rebuilt with the conversation, and must not re-run this.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form]);

  useEffect(() => {
    document.title = `${m.desk.title} · Bolo Seva`;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = "";
      document.title = "Bolo Seva";
    };
  }, [m.desk.title]);

  // Language badge (C4.3), live mode. The UI language switch also sets the conversation
  // language on the engine (B's POST /language, which locks it); when the engine switches
  // on its own (the customer says "English mein bolo"), the UI follows.
  const engineLang = conv.language;
  useEffect(() => {
    if (mode !== "live" || !engineLang || engineLang === code) return;
    const short = (Object.keys(LANG_CODE) as Lang[]).find((l) => LANG_CODE[l] === engineLang);
    if (short && VISIBLE_LANGS.includes(short)) setLang(short);
    // Only when the engine's language changes.
  }, [engineLang, mode]);
  const uiCode = useRef(code);
  useEffect(() => {
    if (uiCode.current === code) return;
    uiCode.current = code;
    if (mode === "live" && code !== engineLang) void setLanguage(code);
    // Only when the helper changes the UI language.
  }, [code]);

  // Esc closes the side panel.
  useEffect(() => {
    if (!panel) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setPanel(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [panel]);

  // Phones and tablets: as soon as the form is known (named in the chat, or chosen on the
  // search page), open the Form tab by itself, so the customer watches it arrive and fill. The question stays on top of the
  // form with an Answer button; this happens once per form, never against the helper's choice.
  const autoOpened = useRef(false);
  useEffect(() => {
    if (conv.fetch === 0) {
      autoOpened.current = false;
      return;
    }
    if (autoOpened.current || wide) return;
    autoOpened.current = true;
    setPane("form");
    setFormDot(false);
  }, [conv.fetch, wide]);

  // On a phone, mark the Form tab when a value lands while the chat is showing.
  useEffect(() => {
    if (conv.justFilled && pane === "chat") setFormDot(true);
  }, [conv.justFilled, pane]);

  // Development only, for reviews and screenshots:
  //   /desk?auto=6      plays six answers of the scripted demo (forces demo mode)
  //   /desk?livedemo=9  starts a live session and taps the first suggestion nine times
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const params = new URLSearchParams(window.location.search);
    const ids: number[] = [];
    if (params.get("explain") === "1") act({ type: "explainOn", on: true });
    if (params.get("panel") === "1") setPanel(true);
    if (params.get("scan") === "1") setScan(true);
    // /desk?micauto=3000: after the session opens, hold the mic for 3 s (for tests with a fake microphone).
    if (params.has("micauto")) {
      const hold = Number(params.get("micauto")) || 3000;
      setAgreed(true);
      void start(false, code, preset);
      ids.push(window.setTimeout(() => {
        const mic = document.querySelector<HTMLButtonElement>(`button[aria-label="${m.desk.holdToSpeak}"]`);
        mic?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
        ids.push(window.setTimeout(() => mic?.dispatchEvent(new PointerEvent("pointerup", { bubbles: true })), hold));
      }, 2500));
      return () => ids.forEach((t) => clearTimeout(t));
    }
    if (params.has("auto")) {
      const n = Number(params.get("auto")) || 0;
      setAgreed(true);
      void start(true);
      // Two answers first, then wait out the form fetch, then the rest.
      for (let i = 0; i < n; i++) ids.push(window.setTimeout(() => act({ type: "next", source: "voice" }), i < 2 ? 900 * (i + 1) : 5200 + 900 * (i - 2)));
    } else if (params.has("livedemo")) {
      let left = Number(params.get("livedemo")) || 0;
      setAgreed(true);
      void start(false, code, preset);
      const tick = window.setInterval(() => {
        const { conv: c, busy: b } = latest.current;
        if (left <= 0) return window.clearInterval(tick);
        const next = liveSuggestions(c)[0];
        if (c.mode !== "live" || b || !next) return;
        left -= 1;
        send(next, "typed");
      }, 700);
      ids.push(tick);
    }
    return () => ids.forEach((t) => { clearTimeout(t); clearInterval(t); });
    // Runs once when the desk opens.
  }, []);

  const begin = () => {
    setAgreed(true);
    void start(false, code, preset);
  };
  // In the stage demo, three quick taps on the logo start a fresh customer without
  // a dialog: the presenter can recover from anything without leaving the page.
  const logoTaps = useRef<number[]>([]);
  const onLogoTap = (event: ReactMouseEvent) => {
    if (new URLSearchParams(window.location.search).get("demo") !== "1") return;
    event.preventDefault(); // In the demo the logo never leaves the desk.
    const now = Date.now();
    logoTaps.current = [...logoTaps.current.filter((at) => now - at < 1200), now];
    if (logoTaps.current.length < 3 || !agreed) return;
    logoTaps.current = [];
    inProgress.current = false;
    void start(false, code, preset);
    setPicked(null);
    setTab("guide");
    setPanel(false);
  };
  const nextCustomer = () => {
    if (!agreed) return; // the consent dialog decides when a session starts
    if (inProgress.current) {
      setLeaving(() => () => {
        inProgress.current = false;
        nextCustomer();
      });
      return;
    }
    // The last customer's answers leave the server now, as their summary sheet says.
    const finished = mode === "live" ? sessionRef.current : null;
    if (finished) void api.deleteSession(finished);
    void start(false, code, preset);
    setPicked(null);
    setTab("guide");
    setPanel(false);
    setPane("chat");
    toast(m.desk.readyNext);
  };
  const fullScreen = () => {
    const el = document.documentElement;
    if (document.fullscreenElement) void document.exitFullscreen();
    else if (el.requestFullscreen) el.requestFullscreen().catch(() => toast(m.desk.fullScreenBlocked));
    else toast(m.desk.fullScreenBlocked);
  };
  /** Tapping a box on the form opens the side panel with that box explained. */
  const onPick = (id: string) => {
    setPicked(id);
    setTab("guide");
    if (!wide) setPanel(true);
  };
  const openPanel = (t: GuideTab = tab) => {
    setTab(t);
    setPanel(true);
  };

  // The engine moved to another box: follow it again, even if the helper tapped one.
  useEffect(() => setPicked(null), [conv.current]);
  // A conversation with answers and no finished form: ask before anything throws it away.
  const dirty = agreed && conv.messages.some((msg) => msg.who === "user") && !isDone(conv);
  const inProgress = useRef(dirty);
  inProgress.current = dirty;
  const [leaving, setLeaving] = useState<(() => void) | null>(null);
  // Kiosk (/desk?kiosk=1, a shared computer): when a customer is finished and gone, the desk
  // clears itself. The answers leave the server, the screen empties, and the next person is
  // asked for consent again. The rules are in kiosk.ts; a form still being filled is never cleared.
  const kiosk = useMemo(() => isKioskUrl(window.location.search), []);
  const kioskReset = () => {
    const finished = mode === "live" ? sessionRef.current : null;
    if (finished) void api.deleteSession(finished);
    stopSpeaking();
    // Empty the conversation that is on screen, then drop the session and any reply still on
    // its way (start(true) does both, with no call to the server). The next customer's
    // consent opens a new live session.
    act({ type: "reset" });
    void start(true);
    setPicked(null);
    setTab("guide");
    setPanel(false);
    setPane("chat");
    setScan(false);
    setLeaving(null);
    setAgreed(false);
  };
  const kioskStartOver = () => {
    if (!agreed) return;
    if (inProgress.current) setLeaving(() => kioskReset);
    else kioskReset();
  };
  const kioskClock = useKiosk({ kiosk, agreed, finished: isDone(conv), busy, onReset: kioskReset });
  const { setGuard } = useRouter();
  useEffect(() => {
    if (!dirty) return;
    setGuard((go) => {
      setLeaving(() => go);
      return true;
    });
    // Refresh or closing the tab: the browser's own question (it allows no custom text).
    const onUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onUnload);
    return () => {
      setGuard(null);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [dirty, setGuard]);
  const lastQuestion = pick([...conv.messages].reverse().find((msg) => msg.who === "agent")?.text);
  const filled = filledCount(conv);
  const total = requiredCount(conv);
  const subtitle = formReady ? `${pick(form?.source.title)} · ${m.desk.forService}` : conv.fetch > 0 ? m.desk.fetching : m.desk.newConversation;
  const curLabel = conv.current ? pick(form?.fields.find((f) => f.id === conv.current)?.label) : isDone(conv) ? m.desk.formReady : conv.state === "FINAL_CONFIRM" ? m.desk.finalCheck : m.desk.notFillingYet;

  return (
    <div className="fixed inset-x-0 top-0 z-40 grid h-[100dvh] grid-cols-[minmax(0,1fr)] grid-rows-[auto_auto_minmax(0,1fr)_auto] overflow-hidden bg-bg text-ink" style={{ height: visibleHeight ?? undefined, padding: "env(safe-area-inset-top,0px) env(safe-area-inset-right,0px) env(safe-area-inset-bottom,0px) env(safe-area-inset-left,0px)" }}>
      {/* App bar: only what a helper needs, every button with words. The kiosk has its own, smaller one. */}
      {kiosk ? (
        <KioskBar title={m.desk.title} progress={formReady ? fmt(m.desk.filledOf, { n: digits(filled), total: digits(total) }) : null} locked={!agreed} onStartOver={kioskStartOver} />
      ) : (
      <header inert={agreed ? undefined : ""}className="flex items-center gap-x-1.5 border-b border-line bg-band px-3 py-1.5 text-band-fg min-[380px]:gap-x-2 sm:gap-x-2.5 sm:px-4 sm:py-2.5 md:flex-wrap md:gap-y-2">
        <Link to="/" aria-label={m.nav.home} className="shrink-0" onClick={onLogoTap}><Logo withWordmark={false} /></Link>
        <div className="mr-auto grid min-w-0 leading-tight">
          <b className="truncate font-display text-base sm:text-lg">{m.desk.title}</b>
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-band-muted sm:gap-2">
            <span className="truncate max-[359px]:hidden">{subtitle}</span>
            {agreed && (
              <span className={cx("shrink-0 rounded-full px-2 py-0.5 text-[.6875rem] font-semibold sm:text-xs", mode === "live" ? "bg-ok-soft text-ok" : "bg-surface-2 text-ink-2")}>
                {mode === "live" ? m.desk.liveBadge : m.desk.demoBadge}
              </span>
            )}
          </span>
        </div>
        {formReady && (
          <div className="hidden w-40 gap-1 text-sm font-semibold md:grid" aria-live="polite">
            {fmt(m.desk.filledOf, { n: digits(filled), total: digits(total) })}
            <div className="h-2 overflow-hidden rounded-full bg-band-fg/15">
              <motion.div animate={{ width: `${total ? (filled / total) * 100 : 0}%` }} transition={spring} className="h-full rounded-full bg-ok" />
            </div>
          </div>
        )}
        <span className="contents max-md:hidden">
          <Switch checked={conv.explainOn} onChange={(on) => act({ type: "explainOn", on })} label={m.desk.explainEach} hideLabelOnSmall className="text-band-fg" />
          <Button variant="onDark" size="sm" aria-pressed={big} onClick={() => setBig((b) => !b)} title={m.desk.largerText} className={cx(big && "!bg-band-fg !text-band")}>
            <span className="font-bold">A+</span>
            <span className="max-lg:sr-only">{m.desk.largerText}</span>
          </Button>
          <Button variant="onDark" size="sm" icon="info" aria-pressed={panel} onClick={() => (panel ? setPanel(false) : openPanel())} className={cx(panel && "!bg-band-fg !text-band", formOpen && "lg:hidden")}>
            <span className="max-md:sr-only">{m.desk.panelOpen}</span>
          </Button>
          <Button variant="onDark" size="sm" icon="restart" onClick={nextCustomer}><span className="max-md:sr-only">{m.desk.nextCustomer}</span></Button>
        </span>
        <LangSwitch compact />
        <MoreMenu
          onFullScreen={fullScreen}
          onScan={() => setScan(true)}
          phone={{ explainOn: conv.explainOn, onExplain: (on) => act({ type: "explainOn", on }), big, onBig: () => setBig((b) => !b), onNextCustomer: nextCustomer, onPanel: () => openPanel() }}
        />
        <Link to="/" aria-label={m.desk.exit} title={m.desk.exit} className="grid h-10 w-10 shrink-0 place-items-center rounded-lg border border-band-fg/20 hover:bg-band-fg/10"><Icon name="x" size={18} /></Link>
      </header>
      )}

      {/* Always its own row: a warning while the form is an upload nobody has checked, else the way to upload one. */}
      <div>
        <OfflineBanner />
        {isUploadedForm(formId) || (!agreed && isUploadedForm(preset?.form_id)) ? (
          <p role="status" className="flex items-start gap-2 border-b border-warn bg-warn-soft px-3 py-2 text-sm font-semibold leading-snug text-warn sm:px-4 sm:text-[.95rem]">
            <Icon name="info" size={18} className="mt-0.5 shrink-0" />
            <span className="min-w-0">{m.upload.banner}</span>
          </p>
        ) : agreed && mode === "live" && !formOpen && !kiosk ? (
          <Link to="/upload" className="flex min-h-12 items-center justify-center gap-2 border-b border-line bg-surface px-3 py-2 text-center text-[.95rem] font-semibold leading-snug text-ink hover:bg-surface-2 sm:px-4">
            <Icon name="upload" size={18} />
            <span className="min-w-0 underline decoration-ink/30 underline-offset-4">{m.upload.entry}</span>
          </Link>
        ) : null}
      </div>

      {/* Stage 1: chat alone. Stage 2: chat + form. The side panel floats over both. */}
      <div inert={agreed ? undefined : ""} className={cx("relative grid min-h-0 grid-cols-[minmax(0,1fr)]", formReady && "max-md:grid-rows-[auto_minmax(0,1fr)]", formOpen && "lg:grid-cols-[minmax(300px,380px)_minmax(0,1fr)_minmax(290px,370px)]")}>
        {formReady && (
          <div className="flex items-center gap-2 border-b border-line bg-surface px-3 py-1.5 text-xs font-semibold md:hidden" aria-live="polite">
            <span className="shrink-0">{fmt(m.desk.filledOf, { n: digits(filled), total: digits(total) })}</span>
            <div className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-ink/10">
              <motion.div animate={{ width: `${total ? (filled / total) * 100 : 0}%` }} transition={spring} className="h-full rounded-full bg-ok" />
            </div>
          </div>
        )}
        <div className={cx("min-h-0 flex-col", formOpen ? cx("lg:flex", pane === "chat" ? "flex" : "hidden") : "flex")}>
          <ChatPanel conv={conv} busy={busy} act={act} send={send} big={big} centered={!formOpen} form={form} sttProvider={speech.stt} onSttFallback={speech.dropStt} voiceSession={sessionRef} onVoiceTurn={applyVoiceTurn} />
        </div>

        {formOpen && (
          <section aria-label={m.desk.sections.form} className={cx("slide-in-right min-h-0 flex-col border-l border-line bg-surface-2 lg:flex", pane === "form" ? "flex" : "hidden")}>
            {formReady ? (
              <>
                <div className="flex items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-3 py-2 sm:flex-wrap sm:px-4 sm:py-2.5">
                  <span className="mr-auto inline-flex min-w-0 items-center gap-2 text-[1.05rem]">
                    {conv.current && <i className="h-3 w-3 shrink-0 animate-blink rounded-full bg-now" />}
                    <span className="truncate">
                      <span className="max-sm:hidden">{conv.current && `${m.desk.fillingNow}: `}</span>
                      <b>{curLabel}</b>
                    </span>
                  </span>
                  {form && <span className="max-sm:hidden"><SourceChip source={form.form_source} downloadedAt={form.source.downloaded_at} /></span>}
                  <span className="inline-flex items-center gap-1">
                    <Button size="sm" icon="minus" className="max-sm:!min-h-11 max-sm:!min-w-11" aria-label={m.desk.zoomOut} onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))} />
                    <Button size="sm" icon="plus" className="max-sm:!min-h-11 max-sm:!min-w-11" aria-label={m.desk.zoomIn} onClick={() => setZoom((z) => Math.min(2, +(z + 0.2).toFixed(1)))} />
                    <Button size="sm" className="max-sm:!min-h-11" onClick={() => setZoom(1)}>{m.desk.fit}</Button>
                  </span>
                </div>
                {/* Phones: the customer answers in the chat; show the question here and a way back. */}
                {lastQuestion && !isDone(conv) && (
                  <div className="flex items-center gap-2 border-b border-line bg-band px-3 py-2 text-band-fg lg:hidden">
                    <p className="line-clamp-3 min-w-0 flex-1 text-[.9375rem] font-semibold leading-snug">{lastQuestion}</p>
                    <Button size="sm" variant="primary" icon="mic" className="shrink-0 max-sm:!min-h-11" onClick={() => setPane("chat")}>{m.desk.answer}</Button>
                  </div>
                )}
                <div className="min-h-0 flex-1 overflow-auto p-2 sm:p-4 md:p-6">
                  {formState.status === "ok" && form && <FormViewer form={form} conv={conv} zoom={zoom} picked={picked} onPick={onPick} active={wide || pane === "form"} />}
                  {formState.status === "loading" && <p className="p-6 text-center text-ink-3">{m.common.loading}</p>}
                  {formState.status === "error" && (
                    <div className="grid justify-items-center gap-3 p-6 text-center">
                      <p className="text-danger">{m.common.serverDown}</p>
                      <Button size="sm" icon="restart" onClick={retry}>{m.common.retry}</Button>
                    </div>
                  )}
                </div>
                <div className="flex gap-x-5 gap-y-1.5 overflow-x-auto whitespace-nowrap border-t border-line bg-surface px-3 py-2 text-sm text-ink-2 sm:flex-wrap sm:whitespace-normal sm:px-4 sm:py-2.5">
                  <span className="inline-flex items-center gap-1.5"><i className="h-3.5 w-3.5 rounded-sm shadow-[inset_0_0_0_2px_rgb(var(--c-ok)/.6)]" />{m.desk.legend.toFill}</span>
                  <span className="inline-flex items-center gap-1.5"><i className="h-3.5 w-3.5 rounded-sm bg-now/80" />{m.desk.legend.now}</span>
                  <span className="inline-flex items-center gap-1.5"><i className="h-3.5 w-3.5 rounded-sm bg-[repeating-linear-gradient(-45deg,#9a9da6_0_2px,transparent_2px_4px)]" />{m.desk.legend.notNeeded}</span>
                  <span className="inline-flex items-center gap-1.5"><i className="h-3.5 w-3.5 rounded-sm bg-ink/10" />{m.desk.legend.sign}</span>
                  <span className="font-semibold text-ink">{m.desk.legend.tap}</span>
                </div>
              </>
            ) : (
              <FetchSteps phase={conv.fetch} />
            )}
          </section>
        )}

        {/* Laptops: the guide is the third column, always visible next to the form. */}
        {formOpen && (
          <div className="slide-in-right hidden min-h-0 flex-col border-l border-line lg:flex">
            <GuidePanel conv={conv} sessionRef={sessionRef} form={form} tab={tab} setTab={setTab} picked={picked} setPicked={setPicked} act={act} send={send} />
          </div>
        )}

        {/* Phones and tablets, or before a form is open: the guide opens as a side panel when wanted. */}
        {panel && (!formOpen || !wide) && (
          <>
            <button type="button" aria-label={m.common.close} onClick={() => setPanel(false)} className="fade-in absolute inset-0 z-20 cursor-default bg-navy/25 xl:hidden" />
            <aside aria-label={m.desk.panelTitle} className="slide-in-right absolute inset-y-0 right-0 z-30 flex w-full max-w-[420px] flex-col border-l border-line bg-bg shadow-lift">
              <div className="flex items-center justify-between gap-3 border-b border-line bg-surface px-4 py-2.5">
                <b className="font-display text-lg">{m.desk.panelTitle}</b>
                <Button size="sm" icon="x" onClick={() => setPanel(false)}>{m.common.close}</Button>
              </div>
              <GuidePanel conv={conv} sessionRef={sessionRef} form={form} tab={tab} setTab={setTab} picked={picked} setPicked={setPicked} act={act} send={send} />
            </aside>
          </>
        )}
      </div>

      {/* Phones and small tablets: switch between chat and form; the panel opens from here too. */}
      {formOpen && (
        <nav aria-label={m.desk.title} className="grid grid-cols-3 border-t border-line bg-surface pb-[env(safe-area-inset-bottom,0px)] lg:hidden">
          {(["chat", "form"] as const).map((p) => (
            <button
              key={p}
              type="button"
              aria-pressed={pane === p}
              onClick={() => { setPane(p); if (p === "form") setFormDot(false); }}
              className={cx("relative grid min-h-14 content-center justify-items-center gap-0.5 py-1.5 text-[.8125rem] sm:min-h-16 sm:py-2 sm:text-sm", pane === p ? "font-bold text-ink" : "text-ink-3")}
            >
              <Icon name={p === "chat" ? "mic" : "doc"} />
              {m.desk.sections[p]}
              {p === "form" && formDot && <i className="absolute left-[calc(50%+12px)] top-2 h-2.5 w-2.5 rounded-full bg-now" />}
            </button>
          ))}
          <button type="button" aria-pressed={panel} onClick={() => (panel ? setPanel(false) : openPanel())} className={cx("grid min-h-14 content-center justify-items-center gap-0.5 py-1.5 text-[.8125rem] sm:min-h-16 sm:py-2 sm:text-sm", panel ? "font-bold text-ink" : "text-ink-3")}>
            <Icon name="info" />
            {m.desk.sections.guide}
          </button>
        </nav>
      )}

      {scan && <DocCapture onClose={() => setScan(false)} sessionId={mode === "live" ? sessionRef.current : null} onPrefill={offerFromCard} />}
      {leaving && <ConfirmLeave onStay={() => setLeaving(null)} onLeave={() => { const go = leaving; setLeaving(null); go(); }} />}
      {!agreed && <ConsentGate onAgree={begin} />}
      {kiosk && agreed && kioskClock.secondsLeft !== null && <KioskCountdown secondsLeft={kioskClock.secondsLeft} onStay={kioskClock.stay} onClearNow={kioskReset} />}
    </div>
  );
}

/**
 * Where the form came from (C4.4): the bank's official link, or the bundled copy.
 * An amber badge warns when the copy is older than 30 days (C5.2).
 */
function SourceChip({ source, downloadedAt }: { source: string; downloadedAt: string }) {
  const { m, lang } = useI18n();
  const date = new Date(`${downloadedAt}T00:00:00`);
  const when = Number.isNaN(date.getTime()) ? downloadedAt : date.toLocaleDateString(lang === "gu" ? "gu-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" });
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <Pill tone="ok">
        <Icon name="shield" size={14} />
        {source === "live" ? m.desk.liveChip : m.desk.bundledChip}
      </Pill>
      {isStale(downloadedAt) && (
        <Pill tone="warn">
          <Icon name="info" size={14} />
          {m.desk.staleChip.replace("{date}", when)}
        </Pill>
      )}
    </span>
  );
}

/** The form pane while the bank's form is being fetched. */
function FetchSteps({ phase }: { phase: number }) {
  const { m } = useI18n();
  const d = m.desk;
  return (
    <div className="grid flex-1 place-items-center p-6">
      <div className="grid w-full max-w-md gap-3">
        <span className="mx-auto grid h-24 w-20 place-items-center rounded-lg border-2 border-dashed border-ink-3 text-ink-3"><Icon name="doc" size={34} /></span>
        <h2 className="text-center text-2xl font-bold">{d.fetchTitle}</h2>
        <FetchRow state={phase === 1 ? "busy" : "fail"} title={d.officialLink} note={phase === 1 ? d.tryingLink : d.noAnswer} />
        <FetchRow state={phase === 2 ? "busy" : "wait"} title={d.bundledCopy} note={d.bundledNote} />
      </div>
    </div>
  );
}

function FetchRow({ state, title, note }: { state: "busy" | "fail" | "wait"; title: string; note: string }) {
  return (
    <div className={cx("grid grid-cols-[28px_1fr] items-center gap-3 rounded-2xl border border-line bg-surface p-4", state === "wait" && "opacity-50")}>
      {state === "busy" && <span className="h-6 w-6 animate-spin rounded-full border-[3px] border-line border-t-now" aria-hidden="true" />}
      {state === "fail" && <span className="grid h-6 w-6 place-items-center rounded-full bg-danger-soft text-danger"><Icon name="x" size={14} /></span>}
      {state === "wait" && <span className="grid h-6 w-6 place-items-center text-ink-3">·</span>}
      <span><b className="block">{title}</b><small className="text-ink-3">{note}</small></span>
    </div>
  );
}
