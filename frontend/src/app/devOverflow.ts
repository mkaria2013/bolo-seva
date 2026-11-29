/**
 * Development only: /any-page?overflow=1 reports whether the page scrolls
 * sideways (work order C6.1: "No page needs a sideways scroll"), and which
 * elements stick out past the right edge. It writes a banner at the top.
 */
export function watchOverflow() {
  if (!import.meta.env.DEV || !new URLSearchParams(window.location.search).has("overflow")) return;
  const check = () => {
    const vw = document.documentElement.clientWidth;
    const sw = document.documentElement.scrollWidth;
    const offenders: string[] = [];
    document.querySelectorAll<HTMLElement>("body *").forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.right <= vw + 1) return;
      // Inside a box that clips or scrolls on its own: it cannot widen the page.
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const o = getComputedStyle(p).overflowX;
        if (o === "hidden" || o === "auto" || o === "scroll" || o === "clip") return;
      }
      if (offenders.length < 6) offenders.push(`${el.tagName.toLowerCase()}.${String(el.className).split(" ").slice(0, 3).join(".")} → ${Math.round(r.right)}px`);
    });
    let bar = document.getElementById("dev-overflow");
    if (!bar) {
      bar = document.createElement("pre");
      bar.id = "dev-overflow";
      bar.style.cssText = "position:fixed;left:0;right:0;top:0;z-index:99999;margin:0;padding:6px 8px;font:11px/1.4 monospace;white-space:pre-wrap;color:#fff";
      document.body.appendChild(bar);
    }
    const ok = sw <= vw && offenders.length === 0;
    bar.style.background = ok ? "#1d7a4c" : "#b42318";
    bar.textContent = ok ? `OK · no sideways scroll at ${vw}px` : `SIDEWAYS SCROLL · page ${sw}px > ${vw}px\n${offenders.join("\n")}`;
  };
  window.setTimeout(check, 2500);
}
