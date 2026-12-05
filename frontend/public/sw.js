/*
 * Bolo Seva service worker. Hand-written, no library.
 *
 * What it does:
 *  - keeps the app shell (index.html, the built JS and CSS, fonts, icons, the
 *    small demo form) so the app still opens with no internet;
 *  - page loads: the network first, the kept index.html only when it fails;
 *  - /assets/ files have a content hash in their name, so a kept copy is always right.
 *
 * What it never does: touch /api/ or /ws/ (answers, speech, PDFs), or any
 * request that is not a GET. Those go straight to the network, and nothing a
 * customer says or types is ever written to a cache.
 *
 * The two markers below are filled in by the build (vite.config.ts), so every
 * build gets its own cache and the old one is deleted. Unfilled (a dev copy)
 * the worker still runs; it is only registered in production builds.
 */
const BUILD_ID = "__BUILD_ID__";
const BUILT_ASSETS = /*__BUILT_ASSETS__*/ [];

const CACHE_PREFIX = "bolo-seva-";
const CACHE_NAME = CACHE_PREFIX + BUILD_ID;
const SHELL_URL = "/index.html";
const SHELL_FILES = [
  SHELL_URL,
  "/manifest.webmanifest",
  "/favicon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
  "/demo/forms/index.json",
  "/demo/forms/mock_demo_form.json",
  "/demo/forms/mock_demo_form.pdf",
];
/** Files outside /assets/ that may be kept: exact paths, or everything under a folder. */
const STATIC_PATHS = ["/favicon.svg", "/manifest.webmanifest"];
const STATIC_FOLDERS = ["/icons/", "/demo/"];
/** Never kept, never answered from a cache. */
const PRIVATE_FOLDERS = ["/api", "/ws"];

/**
 * Which rule applies to a request. Pure: the unit tests load this file and call it.
 *   "bypass" : not ours; the browser handles it as if there were no worker
 *   "shell"  : a page load; network first, the kept index.html when offline
 *   "asset"  : a hashed build file; kept copy first, else network (then keep it)
 *   "static" : icons, manifest, demo files; network first, kept copy when offline
 */
function strategyFor(request, origin) {
  if (request.method !== "GET") return "bypass";
  let url;
  try {
    url = new URL(request.url);
  } catch (e) {
    return "bypass";
  }
  if (url.origin !== origin) return "bypass";
  const path = url.pathname;
  for (const folder of PRIVATE_FOLDERS) {
    if (path === folder || path.startsWith(folder + "/")) return "bypass";
  }
  if (path === "/sw.js") return "bypass";
  // Files first: a PDF or icon opened in its own tab is still that file, not the app.
  if (path.startsWith("/assets/")) return "asset";
  if (STATIC_PATHS.includes(path) || STATIC_FOLDERS.some((folder) => path.startsWith(folder))) return "static";
  if (request.mode === "navigate") return "shell";
  return "bypass";
}

/**
 * From a list the page sent (paths or full addresses), the ones that are hashed
 * build files on our own origin, as full addresses. Everything else is dropped,
 * so a page can never make the worker keep an /api/ answer.
 */
function assetUrlsFrom(list, origin) {
  const out = [];
  for (const item of list) {
    if (typeof item !== "string") continue;
    let url;
    try {
      url = new URL(item, origin).href;
    } catch (e) {
      continue;
    }
    if (strategyFor({ method: "GET", url: url, mode: "cors" }, origin) === "asset" && !out.includes(url)) out.push(url);
  }
  return out;
}

/** Caches from an older build: ours by name, but not the current one. */
function staleCaches(names) {
  return names.filter((name) => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME);
}

/** Only a complete, same-origin answer is kept (never an error page, never a partial file). */
function keepable(response) {
  return Boolean(response) && response.status === 200 && response.type === "basic";
}

/** Fetch and keep one file. A file that fails is skipped; the rest still install. */
function keep(cache, url) {
  return fetch(url, { cache: "no-cache" })
    .then((response) => (keepable(response) ? cache.put(url, response) : undefined))
    .catch(() => undefined);
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => Promise.all(SHELL_FILES.concat(BUILT_ASSETS).map((url) => keep(cache, url))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(staleCaches(names).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  );
});

/** A page load is kept as the shell only when it really is the app's HTML page. */
function isHtml(response) {
  return (response.headers.get("content-type") || "").indexOf("text/html") !== -1;
}

function networkFirst(request, fallbackUrl) {
  return fetch(request)
    .then((response) => {
      if (keepable(response) && (!fallbackUrl || isHtml(response))) {
        const copy = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(fallbackUrl || request, copy)).catch(() => undefined);
      }
      return response;
    })
    .catch(() =>
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(fallbackUrl || request).then((hit) => hit || Response.error()),
      ),
    );
}

function cacheFirst(request) {
  return caches.open(CACHE_NAME).then((cache) =>
    cache.match(request).then((hit) => {
      if (hit) return hit;
      return fetch(request).then((response) => {
        if (keepable(response)) cache.put(request, response.clone()).catch(() => undefined);
        return response;
      });
    }),
  );
}

self.addEventListener("fetch", (event) => {
  const strategy = strategyFor(event.request, self.location.origin);
  if (strategy === "bypass") return; // no respondWith: the request goes to the network untouched
  if (strategy === "shell") event.respondWith(networkFirst(event.request, SHELL_URL));
  else if (strategy === "asset") event.respondWith(cacheFirst(event.request));
  else event.respondWith(networkFirst(event.request));
});

/*
 * The page tells the worker which build files it has already loaded (fonts,
 * the desk's code), because those were fetched before the worker was in charge.
 * Only "asset" URLs are accepted; anything else in the list is ignored.
 */
self.addEventListener("message", (event) => {
  const data = event.data;
  if (!data || data.type !== "keep-assets" || !Array.isArray(data.urls)) return;
  const urls = assetUrlsFrom(data.urls, self.location.origin);
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.all(
        urls.map((url) => cache.match(url).then((hit) => (hit ? undefined : keep(cache, url)))),
      ),
    ),
  );
});
