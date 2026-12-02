import { motion } from "motion/react";
import { useId } from "react";

import type { Lang } from "@/lib/contracts";
import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";
import { useI18n, VISIBLE_LANGS } from "@/i18n";

const LABELS: Record<Lang, { full: string; short: string }> = {
  gu: { full: "ગુજરાતી", short: "ગુ" },
  hi: { full: "हिन्दी", short: "हि" },
  en: { full: "English", short: "EN" },
  mr: { full: "मराठी", short: "म" },
};

/** Language switch for dark bands. A thumb slides to the chosen language. */
export function LangSwitch({ compact = false, className }: { compact?: boolean; className?: string }) {
  const { lang, setLang, m } = useI18n();
  const layoutId = useId();
  return (
    <div role="group" aria-label={m.nav.language} className={cx("flex rounded-full border border-band-fg/20 p-0.5", className)}>
      {VISIBLE_LANGS.map((k) => {
        const active = k === lang;
        return (
          <button
            key={k}
            type="button"
            lang={k}
            aria-pressed={active}
            aria-label={LABELS[k].full}
            onClick={() => setLang(k)}
            className={cx("relative rounded-full px-3 py-1 text-sm transition-colors", active ? "font-semibold text-band" : "text-band-muted hover:text-band-fg")}
          >
            {active && <motion.span layoutId={layoutId} transition={spring} className="absolute inset-0 rounded-full bg-band-fg" />}
            <span className="relative">{compact ? LABELS[k].short : LABELS[k].full}</span>
          </button>
        );
      })}
    </div>
  );
}
