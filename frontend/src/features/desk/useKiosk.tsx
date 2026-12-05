import { useCallback, useEffect, useRef, useState } from "react";

import { cx } from "@/lib/cx";
import { useA11y } from "@/lib/a11y";
import { speak, stopSpeaking } from "@/lib/speech";
import { Button } from "@/components/ui/Button";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Logo } from "@/components/ui/Logo";
import { useI18n } from "@/i18n";
import { DELIVERED_EVENT, freshClock, kioskDecision, onActivity, onDelivered, onStay, type KioskClock } from "@/features/desk/kiosk";

const TICK_MS = 500;
const ACTIVITY = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/**
 * Kiosk mode's moving parts: full screen on the first tap, the idle clock and
 * the countdown. The decisions themselves are in kiosk.ts.
 * `secondsLeft` is a number while the countdown shows, otherwise null.
 */
export function useKiosk({ kiosk, agreed, finished, busy, onReset }: { kiosk: boolean; agreed: boolean; finished: boolean; busy: boolean; onReset: () => void }) {
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const clock = useRef<KioskClock>(freshClock(Date.now()));
  const reset = useRef(onReset);
  reset.current = onReset;

  // The look (a very large microphone) is CSS on <html class="kiosk">: styles/modes.css.
  useEffect(() => {
    if (!kiosk) return;
    document.documentElement.classList.add("kiosk");
    return () => document.documentElement.classList.remove("kiosk");
  }, [kiosk]);

  // Full screen needs a tap first (a browser rule). Best effort: a refusal is not shown to the customer.
  useEffect(() => {
    if (!kiosk) return;
    const onFirstTap = () => {
      const el = document.documentElement;
      if (document.fullscreenElement || !el.requestFullscreen) return;
      el.requestFullscreen().catch(() => undefined);
    };
    window.addEventListener("pointerdown", onFirstTap, { once: true });
    return () => window.removeEventListener("pointerdown", onFirstTap);
  }, [kiosk]);

  // The idle clock starts when the form is finished.
  useEffect(() => {
    clock.current = freshClock(Date.now());
    setSecondsLeft(null);
  }, [finished, agreed]);

  useEffect(() => {
    if (!kiosk) return;
    const touched = () => {
      clock.current = onActivity(clock.current, Date.now());
    };
    const delivered = () => {
      clock.current = onDelivered(clock.current, Date.now());
    };
    ACTIVITY.forEach((name) => window.addEventListener(name, touched, { capture: true, passive: true }));
    window.addEventListener(DELIVERED_EVENT, delivered);
    return () => {
      ACTIVITY.forEach((name) => window.removeEventListener(name, touched, { capture: true }));
      window.removeEventListener(DELIVERED_EVENT, delivered);
    };
  }, [kiosk]);

  useEffect(() => {
    if (!kiosk || !agreed || !finished) return;
    const tick = window.setInterval(() => {
      const decision = kioskDecision({ kiosk, agreed, finished, busy, ...clock.current, now: Date.now() });
      if (decision.kind === "reset") {
        clock.current = freshClock(Date.now());
        setSecondsLeft(null);
        reset.current();
      } else {
        setSecondsLeft(decision.kind === "countdown" ? decision.secondsLeft : null);
      }
    }, TICK_MS);
    return () => window.clearInterval(tick);
  }, [kiosk, agreed, finished, busy]);

  const stay = useCallback(() => {
    clock.current = onStay(clock.current, Date.now());
    setSecondsLeft(null);
  }, []);

  return { secondsLeft, stay };
}

/** "Are you still here?" with the seconds left. Stay is the big button; nothing is cleared without this warning. */
export function KioskCountdown({ secondsLeft, onStay: stay, onClearNow }: { secondsLeft: number; onStay: () => void; onClearNow: () => void }) {
  const { m, fmt, code } = useI18n();
  const k = m.kiosk;
  // Said aloud once, for a customer who is not looking at the screen.
  useEffect(() => {
    speak(k.countdownSay, code);
    return () => stopSpeaking();
    // Only when the dialog opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="fixed inset-0 z-[90] grid place-items-center bg-navy/70 p-4 backdrop-blur-sm" role="alertdialog" aria-modal="true" aria-labelledby="kiosk-title" aria-describedby="kiosk-body">
      <div className="pop-in grid w-full max-w-md justify-items-center gap-4 rounded-3xl bg-surface p-6 text-center text-ink shadow-lift sm:p-8">
        <span aria-hidden="true" className="grid h-24 w-24 place-items-center rounded-full bg-warn-soft font-display text-5xl font-bold text-warn">{fmt("{n}", { n: secondsLeft })}</span>
        <h2 id="kiosk-title" className="text-2xl font-bold sm:text-3xl">{k.countdownTitle}</h2>
        <p id="kiosk-body" className="text-[1.1rem] leading-relaxed text-ink-2">{fmt(k.countdownBody, { n: secondsLeft })}</p>
        <Button autoFocus variant="primary" size="lg" onClick={stay} className="min-h-20 w-full text-2xl">{k.stay}</Button>
        <button type="button" onClick={onClearNow} className="min-h-12 px-4 font-semibold text-ink-2 underline decoration-ink/30 underline-offset-4">{k.clearNow}</button>
      </div>
    </div>
  );
}

/** The kiosk's app bar: only the language, larger text and "start again". No way out of the desk. */
export function KioskBar({ title, progress, locked, onStartOver }: { title: string; progress: string | null; locked: boolean; onStartOver: () => void }) {
  const { m } = useI18n();
  const a11y = useA11y();
  return (
    <header inert={locked ? "" : undefined} className="flex items-center gap-x-2 border-b border-line bg-band px-3 py-2 text-band-fg sm:gap-x-3 sm:px-4 sm:py-2.5">
      <Logo withWordmark={false} className="shrink-0" />
      <b className="mr-auto min-w-0 truncate font-display text-lg sm:text-xl">{title}</b>
      {progress && <span className="shrink-0 text-sm font-semibold max-sm:hidden" aria-live="polite">{progress}</span>}
      <LangSwitch compact />
      <Button variant="onDark" size="md" aria-pressed={a11y.on} aria-label={m.a11y.toggle} title={m.a11y.toggle} onClick={a11y.toggle} className={cx("max-sm:!px-3", a11y.on && "!bg-band-fg !text-band")}>
        <span aria-hidden="true" className="font-bold">A+</span>
        <span aria-hidden="true" className="max-md:hidden">{m.a11y.short}</span>
      </Button>
      <Button variant="onDark" size="md" icon="restart" onClick={onStartOver} className="max-sm:!px-3">
        <span className="max-sm:sr-only">{m.kiosk.startOver}</span>
      </Button>
    </header>
  );
}
