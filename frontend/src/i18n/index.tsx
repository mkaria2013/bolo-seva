import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import type { Lang, LanguageCode, LocalizedText } from "@/lib/contracts";
import { en, type DeepPartial, type Messages } from "@/i18n/en";
import { gu } from "@/i18n/gu";
import { hi } from "@/i18n/hi";
import { mr } from "@/i18n/mr";

export const LANGS: readonly Lang[] = ["gu", "hi", "en", "mr"];
/**
 * Languages offered in the switch. Hindi is hidden for now (product decision,
 * 29 Nov); its translations stay in i18n/hi.ts. Add "hi" back here to show it.
 * Marathi is wired the same way and hidden the same way: its translations are
 * in i18n/mr.ts, and adding "mr" here shows it. Showing a language to the
 * public is the owner's decision.
 */
export const VISIBLE_LANGS: readonly Lang[] = ["gu", "en"];
export const LANG_CODE: Record<Lang, LanguageCode> = { gu: "gu-IN", hi: "hi-IN", en: "en-IN", mr: "mr-IN" };
const STORAGE_KEY = "bolo-seva.lang";

/** Deep merge: keys missing from a translation fall back to English. Arrays are replaced whole. */
function withFallback<T>(base: T, over: DeepPartial<T> | undefined): T {
  if (over === undefined) return base;
  if (typeof base !== "object" || base === null || Array.isArray(base)) return (over as T) ?? base;
  const out: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const [k, v] of Object.entries(over as Record<string, unknown>)) {
    out[k] = withFallback((base as Record<string, unknown>)[k], v as never);
  }
  return out as T;
}

const CATALOG: Record<Lang, Messages> = { en, gu: withFallback(en, gu), hi: withFallback(en, hi), mr: withFallback(en, mr) };

const GU_DIGITS = "૦૧૨૩૪૫૬૭૮૯";
/** Devanagari digits: Hindi and Marathi share them. */
const HI_DIGITS = "०१२३४५६७८९";

interface I18n {
  lang: Lang;
  code: LanguageCode;
  m: Messages;
  setLang: (lang: Lang) => void;
  /** Pick the session language from a LocalizedText, falling back to English. */
  pick: (text: LocalizedText | undefined | null) => string;
  /** Fill "{name}" slots and show digits in the session script (Gujarati or Devanagari). */
  fmt: (template: string, values?: Record<string, string | number>) => string;
  digits: (value: string | number) => string;
}

const I18nContext = createContext<I18n | null>(null);

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && (VISIBLE_LANGS as readonly string[]).includes(saved)) return saved as Lang;
  } catch {
    /* storage blocked: use the default */
  }
  return "gu";
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* storage blocked: keep it for this visit only */
    }
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo<I18n>(() => {
    const digits = (v: string | number) => {
      const s = String(v);
      if (lang === "gu") return s.replace(/\d/g, (d) => GU_DIGITS[Number(d)]!);
      if (lang === "hi" || lang === "mr") return s.replace(/\d/g, (d) => HI_DIGITS[Number(d)]!);
      return s;
    };
    return {
      lang,
      code: LANG_CODE[lang],
      m: CATALOG[lang],
      setLang,
      pick: (t) => (t ? (t[lang] ?? t.en) : ""),
      fmt: (template, values = {}) =>
        template.replace(/\{(\w+)\}/g, (_, k: string) => (k in values ? digits(values[k]!) : `{${k}}`)),
      digits,
    };
  }, [lang, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18n {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside <I18nProvider>");
  return ctx;
}
