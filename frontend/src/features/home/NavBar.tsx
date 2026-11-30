import { motion, useMotionValueEvent, useScroll, useSpring } from "motion/react";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n";
import { Link } from "@/app/router";
import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";
import { useSmoothScroll } from "@/lib/smoothScroll";
import { Logo } from "@/components/ui/Logo";
import { LangSwitch } from "@/components/ui/LangSwitch";
import { Icon } from "@/components/ui/Icon";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { PARTS } from "@/features/home/parts";

const NAV_PARTS = PARTS.filter((p) => p.nav !== null);

/** Which section is in the middle of the screen. */
function useActiveSection(ids: readonly string[]) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (hit) setActive(hit.target.id);
      },
      { rootMargin: "-45% 0px -50% 0px", threshold: [0, 0.25, 0.5] },
    );
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    });
    return () => io.disconnect();
  }, [ids]);
  return active;
}

/**
 * A slim bar like the head of a form. Links carry their part letter; an ink
 * underline slides to the part you are reading; a thin line shows progress.
 */
export function NavBar() {
  const { m } = useI18n();
  const { scrollTo } = useSmoothScroll();
  const { scrollY, scrollYProgress } = useScroll();
  const progress = useSpring(scrollYProgress, { stiffness: 200, damping: 40 });
  const [scrolled, setScrolled] = useState(false);
  useMotionValueEvent(scrollY, "change", (y) => setScrolled(y > 24));
  const active = useActiveSection(PARTS.map((p) => p.id));

  return (
    <header className="fixed inset-x-0 top-0 z-50" style={{ paddingTop: "env(safe-area-inset-top, 0px)" }}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-10 focus:rounded-lg focus:bg-coral focus:px-3 focus:py-2 focus:text-navy">
        {m.nav.skip}
      </a>
      <div className={cx("border-b transition-colors duration-300", scrolled ? "border-line bg-bg/85 backdrop-blur-xl" : "border-transparent bg-transparent")}>
        <div className="page-x flex h-16 items-center gap-2 sm:gap-3">
          <a href="/" aria-label="Bolo Seva" onClick={(e) => { e.preventDefault(); scrollTo(0); }} className="mr-auto">
            <Logo />
          </a>
          <nav aria-label="Sections" className="hidden items-center lg:flex">
            {NAV_PARTS.map((p) => {
              const on = active === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  aria-current={on ? "true" : undefined}
                  onClick={() => scrollTo(`#${p.id}`)}
                  className={cx("relative flex h-16 items-center gap-1.5 px-3 text-[.95rem] transition-colors", on ? "text-ink" : "text-ink-3 hover:text-ink")}
                >
                  <span className="font-mono text-[.7rem] font-semibold opacity-70">{p.letter}</span>
                  {p.nav && m.nav[p.nav]}
                  {on && <motion.span layoutId="nav-mark" transition={spring} className="absolute inset-x-3 bottom-3 h-[2px] rounded-full bg-ink" />}
                </button>
              );
            })}
          </nav>
          <ThemeToggle />
          <LangSwitch compact />
          <Link to="/forms" className="inline-flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-xl bg-coral px-4 font-semibold text-navy transition hover:brightness-105">
            <Icon name="mic" size={18} />
            <span className="max-sm:sr-only">{m.nav.tryDemo}</span>
          </Link>
        </div>
      </div>
      <motion.div aria-hidden="true" style={{ scaleX: progress }} className="h-[2px] origin-left bg-coral" />
    </header>
  );
}
