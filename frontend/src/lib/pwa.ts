/**
 * The installable app: registers the hand-written service worker
 * (public/sw.js), which keeps the app shell so the app opens with no internet.
 * Nothing under /api/ or /ws/ is ever kept; see the rules in sw.js.
 */

/** Of the files this page has loaded, the hashed build files on our own origin. */
export function loadedAssetUrls(names: readonly string[], origin: string): string[] {
  const out = new Set<string>();
  for (const name of names) {
    try {
      const url = new URL(name);
      if (url.origin === origin && url.pathname.startsWith("/assets/")) out.add(url.pathname);
    } catch {
      /* not a URL: skip it */
    }
  }
  return [...out];
}

/**
 * Register the worker once the page has loaded, then tell it which build files
 * the page already fetched (fonts, lazy code), so they are kept as well.
 * The caller checks for a production build and for browser support.
 */
export function registerServiceWorker(): void {
  const start = () => {
    navigator.serviceWorker
      .register("/sw.js")
      .then(() => navigator.serviceWorker.ready)
      .then((registration) => {
        const names = performance.getEntriesByType("resource").map((entry) => entry.name);
        registration.active?.postMessage({ type: "keep-assets", urls: loadedAssetUrls(names, window.location.origin) });
      })
      .catch(() => undefined); // no worker (private window, blocked): the app works as before, online only
  };
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, { once: true });
}
