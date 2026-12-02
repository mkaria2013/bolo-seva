import { useCallback, useEffect, useState } from "react";

import { setSpeechRate, SPEECH_RATE } from "@/lib/speech";

/**
 * Accessibility mode ("easy to read"): text 1.4 times larger, stronger
 * contrast, larger buttons and a slower voice. One switch in the desk's menu,
 * remembered on this device; a link can also choose it with ?a11y=1 (or ?a11y=0).
 *
 * The look is CSS only: the class `a11y` on <html> (styles/a11y.css). The
 * first paint is set by the small script in index.html, with the same key.
 */
export const A11Y_KEY = "bolo-seva.a11y";
export const A11Y_CLASS = "a11y";
const CHANGE_EVENT = "bolo-seva:a11y";

type ReadStore = Pick<Storage, "getItem">;
type WriteStore = Pick<Storage, "setItem" | "removeItem">;

/** What the link asks for: true, false, or null when it does not say. */
export function a11yFromQuery(search: string): boolean | null {
  const q = new URLSearchParams(search).get("a11y");
  if (q === "1") return true;
  if (q === "0") return false;
  return null;
}

/** The saved choice. Blocked or broken storage counts as "off". */
export function readA11y(store: ReadStore | null | undefined): boolean {
  try {
    return store?.getItem(A11Y_KEY) === "1";
  } catch {
    return false;
  }
}

/** Save the choice. Returns false when storage is blocked (the choice then lasts for this visit). */
export function writeA11y(store: WriteStore | null | undefined, on: boolean): boolean {
  try {
    if (!store) return false;
    if (on) store.setItem(A11Y_KEY, "1");
    else store.removeItem(A11Y_KEY);
    return true;
  } catch {
    return false;
  }
}

/** The link wins over the saved choice. */
export function initialA11y(search: string, store: ReadStore | null | undefined): boolean {
  return a11yFromQuery(search) ?? readA11y(store);
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function apply(on: boolean): void {
  document.documentElement.classList.toggle(A11Y_CLASS, on);
  setSpeechRate(on ? SPEECH_RATE.slow : SPEECH_RATE.normal);
}

/** Called once when the app starts (main.tsx). */
export function initA11y(): void {
  const fromLink = a11yFromQuery(window.location.search);
  const on = fromLink ?? readA11y(storage());
  if (fromLink !== null) writeA11y(storage(), fromLink);
  apply(on);
}

export function setA11y(on: boolean): void {
  writeA11y(storage(), on);
  apply(on);
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

export const isA11yOn = (): boolean => document.documentElement.classList.contains(A11Y_CLASS);

/** The current choice and a way to flip it, for the switch in the desk. */
export function useA11y(): { on: boolean; toggle: () => void } {
  const [on, setOn] = useState(isA11yOn);
  useEffect(() => {
    const sync = () => setOn(isA11yOn());
    window.addEventListener(CHANGE_EVENT, sync);
    return () => window.removeEventListener(CHANGE_EVENT, sync);
  }, []);
  const toggle = useCallback(() => setA11y(!isA11yOn()), []);
  return { on, toggle };
}
