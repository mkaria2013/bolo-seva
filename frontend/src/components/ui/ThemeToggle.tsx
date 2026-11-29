import { Moon, Sun } from "lucide-react";

import { cx } from "@/lib/cx";
import { useTheme } from "@/lib/theme";
import { useI18n } from "@/i18n";

/** Sun / moon switch. The icon turns as it swaps (CSS, so it never sticks half-way). */
export function ThemeToggle({ className }: { className?: string }) {
  const { theme, toggle } = useTheme();
  const { m } = useI18n();
  const dark = theme === "dark";
  const label = dark ? m.theme.toLight : m.theme.toDark;
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={label}
      title={label}
      aria-pressed={dark}
      className={cx("relative grid h-10 w-10 place-items-center overflow-hidden rounded-xl border border-line bg-surface text-ink transition-colors hover:bg-surface-2", className)}
    >
      <span key={theme} className="grid place-items-center animate-[themeSpin_.45s_var(--ease-out)_both]">
        {dark ? <Moon size={18} strokeWidth={2} /> : <Sun size={18} strokeWidth={2} />}
      </span>
    </button>
  );
}
