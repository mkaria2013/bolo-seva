import type { ReactNode } from "react";

import { Link } from "@/app/router";
import { cx } from "@/lib/cx";
import { Icon } from "@/components/ui/Icon";
import { Magnetic } from "@/components/ui/Interactive";

/** Shared bits of the home page. */

export const REPO_URL = "https://github.com/mkaria2013/bolo-seva";

/** Printed-form typeface for the bank's own pages (a system font, so it works offline). */
export const PRINTED = "font-[Arial,Helvetica,sans-serif]";

/** The coral call-to-action link used across the page. */
export function CoralLink({ children, big = false }: { children: ReactNode; big?: boolean }) {
  return (
    <Magnetic>
      <Link
        to="/forms"
        className={cx(
          "inline-flex items-center gap-2.5 rounded-2xl bg-coral font-semibold text-navy shadow-[0_16px_40px_-14px_rgb(var(--c-coral))] transition hover:brightness-105",
          big ? "min-h-[56px] px-6 text-lg sm:min-h-[60px] sm:px-8 sm:text-xl" : "min-h-[52px] px-5 text-lg sm:px-6",
        )}
      >
        <Icon name="mic" />
        {children}
        <Icon name="arrowRight" size={18} />
      </Link>
    </Magnetic>
  );
}
