import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { cx } from "@/lib/cx";
import { isStale } from "@/lib/freshness";
import { spring } from "@/lib/motion";
import { useAsync } from "@/lib/useAsync";
import { useTheme } from "@/lib/theme";
import { Link } from "@/app/router";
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
import { DocCapture } from "@/features/desk/DocCapture";
import { GuidePanel, type GuideTab } from "@/features/desk/GuidePanel";
import { DEMO_FORM_ID } from "@/features/desk/conversation/script";
import { filledCount, isDone, requiredCount } from "@/features/desk/conversation/reducer";
import { useDeskConversation } from "@/features/desk/conversation/useConversation";
import { useServerSpeech } from "@/lib/serverSpeech";
import { liveSuggestions } from "@/features/desk/conversation/live";

/** True at the laptop breakpoint (Tailwind lg, 1024px), where the guide is its own column. */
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

/** On phones only one pane shows at a time. */
type Pane = "chat" | "form";

/** Consent before anything starts (work-orders C1.5). The desk stays locked until it is given. */
function ConsentGate({ onAgree }: { onAgree: () => void }) {
  const { m } = useI18n();
  const [checked, setChecked] = useState(false);
  return (
    <div className="fixed inset-0 z-[70] grid place-items-center bg-navy/70 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="consent-title">
      <div className="pop-in grid max-w-md gap-5 rounded-3xl bg-surface p-7 text-ink shadow-lift">
        <span className="grid h-14 w-14 place-items-center rounded-2xl bg-ink text-bg"><Icon name="shield" size={28} /></span>
        <h2 id="consent-title" className="text-2xl font-bold">{m.desk.consentTitle}</h2>
        <label className="flex cursor-pointer gap-3 text-[1.1rem] leading-relaxed">
          <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} className="mt-1 h-7 w-7 shrink-0 accent-navy" />
          <span>{m.desk.consent}</span>
        </label>
        <Button variant="primary" size="lg" icon="mic" disabled={!checked} onClick={onAgree}>{m.desk.consentStart}</Button>
      </div>
    </div>
  );
}

/** Less-used controls (theme, full screen) live here, so the bar stays simple. */
function MoreMenu({ onFullScreen, onScan }: { onFullScreen: () => void; onScan: () => void }) {
  const { m } = useI18n();
  const { theme, toggle } = useTheme();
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
          <div role="menu" className="pop-in absolute right-0 top-[calc(100%+8px)] z-50 grid w-60 gap-1 rounded-2xl border border-line bg-surface p-2 text-ink shadow-lift">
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
  const { state: conv, busy, act, send, start, mode, setLanguage, sessionRef } = useDeskConversation();
  // Sarvam (or another server provider) when its key is set; the browser otherwise.
  const speech = useServerSpeech();
  // The latest state, for the development-only auto-play below.
  const latest = useRef({ conv, busy });
  latest.current = { conv, busy };
  const [agreed, setAgreed] = useState(false);
  const [big, setBig] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [tab, setTab] = useState<GuideTab>("guide");
  const [picked, setPicked] = useState<string | null>(null);
  const [pane, setPane] = useState<Pane>("chat");
  const [panel, setPanel] = useState(false);
  const [formDot, setFormDot] = useState(false);
  const [scan, setScan] = useState(false);
  const wide = useWide();

  // The form pane appears as soon as the customer asks for a form.
  const formOpen = conv.fetch > 0;
  const formReady = conv.fetch === 3;
  // Live: the form the engine chose. Demo: the demo form.
  const formId = conv.mode === "live" ? conv.formId : DEMO_FORM_ID;
  const { state: formState, retry } = useAsync((signal) => (formReady && formId ? api.form(formId, signal) : Promise.resolve(null)), [formReady, formId]);
  const form = formState.status === "ok" ? formState.data : null;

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
      void start(false, code);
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
      void start(false, code);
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
    void start(false, code);
  };
  const nextCustomer = () => {
    void start(false, code);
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

  const filled = filledCount(conv);
  const total = requiredCount(conv);
  const subtitle = formReady ? `${pick(form?.source.title)} · ${m.desk.forService}` : conv.fetch > 0 ? m.desk.fetching : m.desk.newConversation;
  const curLabel = conv.current ? pick(form?.fields.find((f) => f.id === conv.current)?.label) : isDone(conv) ? m.desk.formReady : conv.state === "FINAL_CONFIRM" ? m.desk.finalCheck : m.desk.notFillingYet;

  return (
    <div className="fixed inset-0 z-40 grid grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)_auto] bg-bg text-ink" style={{ padding: "env(safe-area-inset-top,0px) env(safe-area-inset-right,0px) env(safe-area-inset-bottom,0px) env(safe-area-inset-left,0px)" }}>
      {/* App bar: only what a helper needs, every button with words. */}
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-2 border-b border-line bg-band px-4 py-2.5 text-band-fg">
        <Link to="/" aria-label={m.nav.home} className="shrink-0"><Logo withWordmark={false} /></Link>
        <div className="mr-auto grid min-w-0 leading-tight">
          <b className="font-display text-lg">{m.desk.title}</b>
          <span className="flex min-w-0 items-center gap-2 text-xs text-band-muted">
            <span className="truncate">{subtitle}</span>
            {agreed && (
              <span className={cx("shrink-0 rounded-full px-2 py-0.5 font-semibold", mode === "live" ? "bg-ok-soft text-ok" : "bg-surface-2 text-ink-2")}>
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
        <Switch checked={conv.explainOn} onChange={(on) => act({ type: "explainOn", on })} label={m.desk.explainEach} hideLabelOnSmall className="text-band-fg" />
        <Button variant="onDark" size="sm" aria-pressed={big} onClick={() => setBig((b) => !b)} title={m.desk.largerText} className={cx(big && "!bg-band-fg !text-band")}>
          <span className="font-bold">A+</span>
          <span className="max-lg:sr-only">{m.desk.largerText}</span>
        </Button>
        <Button variant="onDark" size="sm" icon="info" aria-pressed={panel} onClick={() => (panel ? setPanel(false) : openPanel())} className={cx(panel && "!bg-band-fg !text-band", formOpen && "lg:hidden")}>
          <span className="max-md:sr-only">{m.desk.panelOpen}</span>
        </Button>
        <Button variant="onDark" size="sm" icon="restart" onClick={nextCustomer}><span className="max-md:sr-only">{m.desk.nextCustomer}</span></Button>
        <LangSwitch compact />
        <MoreMenu onFullScreen={fullScreen} onScan={() => setScan(true)} />
        <Link to="/" aria-label={m.desk.exit} title={m.desk.exit} className="grid h-9 w-9 place-items-center rounded-lg border border-band-fg/20 hover:bg-band-fg/10"><Icon name="x" size={18} /></Link>
      </header>

      {/* Stage 1: chat alone. Stage 2: chat + form. The side panel floats over both. */}
      <div className={cx("relative grid min-h-0 grid-cols-[minmax(0,1fr)]", formOpen && "lg:grid-cols-[minmax(300px,380px)_minmax(0,1fr)_minmax(290px,370px)]")}>
        <div className={cx("min-h-0 flex-col", formOpen ? cx("lg:flex", pane === "chat" ? "flex" : "hidden") : "flex")}>
          <ChatPanel conv={conv} busy={busy} act={act} send={send} big={big} centered={!formOpen} form={form} sttProvider={speech.stt} onSttFallback={speech.dropStt} />
        </div>

        {formOpen && (
          <section aria-label={m.desk.sections.form} className={cx("slide-in-right min-h-0 flex-col border-l border-line bg-surface-2 lg:flex", pane === "form" ? "flex" : "hidden")}>
            {formReady ? (
              <>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-4 py-2.5">
                  <span className="mr-auto inline-flex items-center gap-2 text-[1.05rem]">
                    {conv.current && <i className="h-3 w-3 animate-blink rounded-full bg-now" />}
                    {conv.current && `${m.desk.fillingNow}: `}<b>{curLabel}</b>
                  </span>
                  {form && <SourceChip source={form.form_source} downloadedAt={form.source.downloaded_at} />}
                  <span className="inline-flex items-center gap-1">
                    <Button size="sm" icon="minus" aria-label={m.desk.zoomOut} onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))} />
                    <Button size="sm" icon="plus" aria-label={m.desk.zoomIn} onClick={() => setZoom((z) => Math.min(2, +(z + 0.2).toFixed(1)))} />
                    <Button size="sm" onClick={() => setZoom(1)}>{m.desk.fit}</Button>
                  </span>
                </div>
                <div className="min-h-0 flex-1 overflow-auto p-4 md:p-6">
                  {formState.status === "ok" && form && <FormViewer form={form} conv={conv} zoom={zoom} picked={picked} onPick={onPick} />}
                  {formState.status === "loading" && <p className="p-6 text-center text-ink-3">{m.common.loading}</p>}
                  {formState.status === "error" && (
                    <div className="grid justify-items-center gap-3 p-6 text-center">
                      <p className="text-danger">{m.common.serverDown}</p>
                      <Button size="sm" icon="restart" onClick={retry}>{m.common.retry}</Button>
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-x-5 gap-y-1.5 border-t border-line bg-surface px-4 py-2.5 text-sm text-ink-2">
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
        <nav aria-label={m.desk.title} className="grid grid-cols-3 border-t border-line bg-surface lg:hidden">
          {(["chat", "form"] as const).map((p) => (
            <button
              key={p}
              type="button"
              aria-pressed={pane === p}
              onClick={() => { setPane(p); if (p === "form") setFormDot(false); }}
              className={cx("relative grid min-h-16 justify-items-center gap-0.5 py-2 text-sm", pane === p ? "font-bold text-ink" : "text-ink-3")}
            >
              <Icon name={p === "chat" ? "mic" : "doc"} />
              {m.desk.sections[p]}
              {p === "form" && formDot && <i className="absolute left-[calc(50%+12px)] top-2 h-2.5 w-2.5 rounded-full bg-now" />}
            </button>
          ))}
          <button type="button" aria-pressed={panel} onClick={() => (panel ? setPanel(false) : openPanel())} className={cx("grid min-h-16 justify-items-center gap-0.5 py-2 text-sm", panel ? "font-bold text-ink" : "text-ink-3")}>
            <Icon name="info" />
            {m.desk.sections.guide}
          </button>
        </nav>
      )}

      {scan && <DocCapture onClose={() => setScan(false)} />}
      {!agreed && <ConsentGate onAgree={begin} />}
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
        <FetchRow state={phase === 2 ? "busy" : "wait"} title={d.bundledCopy} note={d.bundledNote.replace("{date}", "28 Nov 2026")} />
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
