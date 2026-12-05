import { useEffect } from "react";

import { SmoothScrollProvider, useSmoothScroll } from "@/lib/smoothScroll";
import { PaperDefs } from "@/components/paper/Paper";
import { ImpactStrip } from "@/components/status/ImpactStrip";
import { NavBar } from "@/features/home/NavBar";
import { Hero } from "@/features/home/Hero";
import { FillStory, Statement } from "@/features/home/Story";
import { About, AudienceLedger, Closing, Faq, Footer, Forms, MarqueeBand, Problem, Safety } from "@/features/home/sections";
import { DeskDiagram } from "@/features/home/DeskDiagram";

/**
 * The public home page, designed as the paperwork it replaces: a form with
 * lettered parts (A–G), comb boxes in blue pen, red stamps and pen notes,
 * ending in a signature box and a tear-off counterfoil.
 * Lenis smooth scrolling runs only on this page.
 */

/** Development only: /?at=story jumps straight to a section, for reviews and screenshots. */
function DevJump() {
  const { scrollTo } = useSmoothScroll();
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const id = new URLSearchParams(window.location.search).get("at");
    if (!id) return;
    const t = window.setTimeout(() => scrollTo(`#${id}`, 0, true), 400);
    return () => window.clearTimeout(t);
  }, [scrollTo]);
  return null;
}

/** Development only: /?only=problem renders one section alone, for design review screenshots. */
const SECTION_PREVIEW: Record<string, () => JSX.Element> = {
  hero: Hero, statement: Statement, problem: Problem, story: FillStory, desk: DeskDiagram, safety: Safety,
  who: AudienceLedger, forms: Forms, about: About, faq: Faq, closing: Closing, footer: Footer,
};

export function HomePage() {
  const only = import.meta.env.DEV ? new URLSearchParams(window.location.search).get("only") : null;
  const Preview = only ? SECTION_PREVIEW[only] : undefined;
  if (Preview) {
    return (
      <>
        <PaperDefs />
        <Preview />
      </>
    );
  }
  return (
    <SmoothScrollProvider>
      <PaperDefs />
      <div aria-hidden="true" className="paper-grain" />
      <DevJump />
      <NavBar />
      <main id="main">
        <Hero />
        {/* Real counts from this server; nothing is shown until a form has been finished. */}
        <ImpactStrip />
        <MarqueeBand />
        <Statement />
        <Problem />
        <FillStory />
        <DeskDiagram />
        <Safety />
        <AudienceLedger />
        <Forms />
        <About />
        <Faq />
        <Closing />
      </main>
      <Footer />
    </SmoothScrollProvider>
  );
}
