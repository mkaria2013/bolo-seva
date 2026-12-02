import { useEffect, useMemo, useRef, useState } from "react";

import { Link, useRouter } from "@/app/router";
import { Icon } from "@/components/ui/Icon";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Logo } from "@/components/ui/Logo";
import { entriesFrom, score, search, UPCOMING_BANKS, type FormEntry } from "@/features/forms/search";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import type { FormSummary, LanguageCode } from "@/lib/contracts";
import { canRecord, startRecording, type Recording } from "@/lib/recorder";
import { useServerSpeech } from "@/lib/serverSpeech";
import { canListen, listen, speak, stopSpeaking, type Listener } from "@/lib/speech";
import { cx } from "@/lib/cx";

/**
 * "Which form?" before the desk: search by typing or by voice, in Gujarati,
 * Hindi or English. Forms we have open the desk with the bank and the service
 * already chosen; banks we have no form for yet show as "coming soon".
 */
export default function FormSearchPage() {
  const { m, pick, code } = useI18n();
  const f = m.finder;
  const { navigate } = useRouter();
  const [forms, setForms] = useState<FormSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  // Said by voice and only one form fits: say so, and open it by itself (with a way to stop).
  const [opening, setOpening] = useState<FormEntry | null>(null);
  const entriesRef = useRef<FormEntry[]>([]);
  const onVoice = (text: string) => {
    const hits = search(text, entriesRef.current);
    const [first, second] = hits;
    if (!first) return;
    // Only a clear answer opens by itself; a tie (two savings accounts) stays a list to tap.
    if (second && score(text, second) >= score(text, first)) return;
    setOpening(first);
    speak(`${f.opening}: ${pick(first.service)}`, code);
  };
  const voice = useVoiceSearch(code, setQuery, onVoice);

  useEffect(() => {
    const ctrl = new AbortController();
    api.forms(ctrl.signal).then(setForms).catch(() => {
      if (!ctrl.signal.aborted) setFailed(true);
    });
    return () => ctrl.abort();
  }, []);

  const entries = useMemo(() => (forms ? entriesFrom(forms) : []), [forms]);
  entriesRef.current = entries;
  const found = search(query, entries);
  const soon = search(query, UPCOMING_BANKS);
  const open = (e: FormEntry) => navigate(`/desk?form=${encodeURIComponent(e.formId)}&service=${encodeURIComponent(e.serviceId)}`);
  useEffect(() => {
    if (!opening) return;
    const t = window.setTimeout(() => open(opening), 2500);
    return () => window.clearTimeout(t);
    // Only when a new form is about to open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opening]);
  const cancelOpening = () => {
    stopSpeaking();
    setOpening(null);
  };

  // Group the available forms by bank, in server order.
  const banks = found.reduce<{ code: string; entries: FormEntry[] }[]>((acc, e) => {
    const group = acc.find((g) => g.code === e.bankCode);
    if (group) group.entries.push(e);
    else acc.push({ code: e.bankCode, entries: [e] });
    return acc;
  }, []);

  return (
    <div className="min-h-dvh bg-bg text-ink">
      <header className="sticky top-0 z-10 border-b border-line bg-band pt-[env(safe-area-inset-top,0px)] text-band-fg">
        <div className="page-x flex min-h-14 max-w-3xl items-center gap-3 py-2">
          <Link to="/" aria-label={m.nav.home} className="shrink-0"><Logo withWordmark={false} /></Link>
          <b className="mr-auto min-w-0 font-display text-lg leading-tight">{f.title}</b>
          <LangSwitch compact />
        </div>
      </header>

      <main className="page-x grid max-w-3xl grid-cols-1 gap-6 pb-[max(1.5rem,env(safe-area-inset-bottom,0px))] pt-6 sm:py-10">
        <div className="grid gap-2">
          <h1 className="font-display text-[clamp(1.5rem,6vw,1.875rem)] font-bold leading-tight">{f.heading}</h1>
          <p className="text-ink-2">{f.lede}</p>
        </div>

        <form role="search" onSubmit={(e) => e.preventDefault()} className="flex items-center gap-2 rounded-2xl border-2 border-line bg-surface p-1.5 focus-within:border-ink">
          <Icon name="search" size={22} className="ml-1.5 shrink-0 text-ink-3 sm:ml-2" />
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setOpening(null);
            }}
            placeholder={f.placeholder}
            aria-label={f.placeholder}
            autoFocus
            enterKeyHint="search"
            className="min-w-0 flex-1 bg-transparent px-1 py-2 text-lg outline-none placeholder:text-ink-3"
          />
          {voice.can && (
            <button
              type="button"
              onClick={voice.toggle}
              aria-pressed={voice.listening}
              aria-label={voice.listening ? f.stopListening : f.speak}
              className={cx("grid h-12 w-12 shrink-0 place-items-center rounded-xl transition", voice.listening ? "bg-danger text-white" : voice.working ? "bg-band-2 text-band-fg" : "bg-coral text-navy")}
            >
              <Icon name="mic" size={24} />
            </button>
          )}
        </form>
        <p className="-mt-3 min-h-[1.25rem] text-sm font-semibold text-now" aria-live="polite">
          {voice.listening ? f.listening : voice.working ? f.understanding : voice.problem ? f.notHeard : voice.can ? f.voiceHint : ""}
        </p>

        {opening && (
          <div role="status" className="pop-in grid gap-3 rounded-2xl border-2 border-ok bg-ok-soft p-4">
            <div className="flex items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-ok text-white"><Icon name="doc" size={20} /></span>
              <span className="grid min-w-0 gap-0.5">
                <span className="text-sm font-semibold text-ok">{f.opening}…</span>
                <b className="text-lg leading-snug">{pick(opening.service)}</b>
                <span className="text-sm text-ink-2">{pick(opening.bank)} · {pick(opening.title)}</span>
              </span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-ink/10"><div className="h-full origin-left animate-[fill_2.5s_linear_forwards] rounded-full bg-ok" /></div>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={() => open(opening)} className="min-h-12 rounded-xl bg-ok px-4 font-semibold text-white">{f.openNow}</button>
              <button type="button" onClick={cancelOpening} className="min-h-12 rounded-xl border-2 border-line bg-surface px-4 font-semibold">{f.cancelOpen}</button>
            </div>
          </div>
        )}

        {forms === null && !failed && <p className="text-ink-3">{m.common.loading}</p>}
        {failed && (
          <div className="grid gap-3 rounded-2xl border border-line bg-surface p-5">
            <p>{f.noServer}</p>
            <Link to="/desk" className="inline-flex min-h-12 w-fit items-center gap-2 rounded-xl bg-coral px-5 font-semibold text-navy">{f.openDemo}</Link>
          </div>
        )}

        {forms !== null && (
          <section aria-label={f.available} className="grid gap-4">
            <h2 className="label-caps">{f.available}</h2>
            {banks.length === 0 && <p className="rounded-2xl border border-dashed border-line p-5 text-ink-2">{f.noMatch}</p>}
            {banks.map((g) => (
              <div key={g.code} className="grid gap-2">
                <div className="flex items-center gap-2 font-semibold">
                  <Icon name="bank" size={20} />
                  {pick(g.entries[0]!.bank)}
                </div>
                <ul className="grid gap-2 sm:grid-cols-2">
                  {g.entries.map((e) => (
                    <li key={`${e.formId}/${e.serviceId}`}>
                      <button
                        type="button"
                        onClick={() => open(e)}
                        className="group grid h-full w-full gap-1 rounded-2xl border border-line bg-surface p-4 text-left shadow-card transition hover:border-ink focus-visible:border-ink"
                      >
                        <span className="flex items-start justify-between gap-2 text-lg font-bold leading-snug">
                          {pick(e.service)}
                          <Icon name="arrowRight" size={20} className="mt-1 shrink-0 text-ink-3 transition group-hover:translate-x-0.5 group-hover:text-ink" />
                        </span>
                        <span className="text-sm text-ink-2">{pick(e.title)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        )}

        {/* A form we do not list: upload its PDF and the boxes are found for you. */}
        <Link to="/upload" className="group flex min-h-16 items-center gap-3 rounded-2xl border-2 border-dashed border-ink-3 bg-surface p-4 transition hover:border-ink focus-visible:border-ink">
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-coral text-navy"><Icon name="upload" size={22} /></span>
          <span className="grid min-w-0 gap-0.5">
            <b className="text-lg leading-snug">{m.upload.entry}</b>
            <span className="text-sm text-ink-2">{m.upload.entryHint}</span>
          </span>
          <Icon name="arrowRight" size={20} className="ml-auto shrink-0 text-ink-3 transition group-hover:translate-x-0.5 group-hover:text-ink" />
        </Link>

        {soon.length > 0 && (
          <section aria-label={f.upcoming} className="grid gap-3">
            <h2 className="label-caps">{f.upcoming}</h2>
            <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {soon.map((b) => (
                <li key={b.bankCode} aria-disabled="true" className="flex items-center justify-between gap-2 rounded-2xl border border-dashed border-line px-4 py-3 text-ink-3">
                  <span className="flex min-w-0 items-center gap-2 font-semibold"><Icon name="bank" size={18} className="shrink-0" />{pick(b.bank)}</span>
                  <span className="shrink-0 rounded-full bg-surface-2 px-2.5 py-0.5 text-xs font-semibold">{f.soonBadge}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>
    </div>
  );
}

/**
 * Tap the mic and say what you need. With a server speech provider (Sarvam) the
 * recording stops by itself when you stop speaking; otherwise the browser listens.
 * The words go into the search box, so the customer sees what was heard.
 */
function useVoiceSearch(lang: LanguageCode, onText: (text: string) => void, onDone: (text: string) => void) {
  const server = useServerSpeech();
  const [listening, setListening] = useState(false);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState(false);
  const rec = useRef<Recording | null>(null);
  const browser = useRef<Listener | null>(null);
  const useServer = Boolean(server.stt) && canRecord();
  const can = useServer || canListen();

  const finish = (text: string) => {
    setListening(false);
    if (text.trim()) {
      onText(text.trim());
      onDone(text.trim());
    } else setProblem(true);
  };

  const sendRecording = (r: Recording) => {
    rec.current = null;
    setListening(false);
    setWorking(true);
    r.stop()
      .then(({ wav }) => api.speechToText(wav, lang))
      .then((res) => (res.useBrowser ? setProblem(true) : finish(res.text ?? "")))
      .catch(() => setProblem(true))
      .finally(() => setWorking(false));
  };

  const toggle = () => {
    if (working) return;
    setProblem(false);
    if (listening) {
      if (rec.current) sendRecording(rec.current);
      browser.current?.stop();
      return;
    }
    setListening(true);
    if (useServer) {
      startRecording({ onSilence: (spoke) => (spoke && rec.current ? sendRecording(rec.current) : (rec.current?.cancel(), (rec.current = null), setListening(false), setProblem(true))) })
        .then((r) => {
          rec.current = r;
        })
        .catch(() => {
          setListening(false);
          setProblem(true);
        });
    } else {
      let partial = "";
      browser.current = listen(lang, {
        onPartial: (t) => {
          partial = t;
          onText(t);
        },
        onFinal: (t) => finish(t || partial),
        onError: () => {
          setListening(false);
          setProblem(true);
        },
      });
      if (!browser.current) {
        setListening(false);
        setProblem(true);
      }
    }
  };

  useEffect(() => () => {
    rec.current?.cancel();
    browser.current?.abort();
  }, []);

  return { can, listening, working, problem, toggle };
}
