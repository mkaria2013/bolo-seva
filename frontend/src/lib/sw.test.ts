import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

import { describe, expect, it } from "vitest";

/*
 * The service worker is one hand-written file (public/sw.js). These tests load
 * that very file with a stand-in for the browser's `self`, so the rules tested
 * here are the rules that ship: there is no second copy to drift.
 */
const SOURCE = readFileSync(fileURLToPath(new URL("../../public/sw.js", import.meta.url)), "utf8");
const ORIGIN = "https://bolo.example";

type Strategy = "bypass" | "shell" | "asset" | "static";
interface Worker {
  strategyFor: (request: { method: string; url: string; mode?: string }, origin: string) => Strategy;
  staleCaches: (names: string[]) => string[];
  keepable: (response: { status: number; type: string } | null | undefined) => boolean;
  assetUrlsFrom: (list: unknown[], origin: string) => string[];
  listeners: string[];
}

function load(source = SOURCE): Worker {
  const listeners: string[] = [];
  const self = { addEventListener: (name: string) => listeners.push(name), location: { origin: ORIGIN } };
  const context = vm.createContext({ self, URL });
  vm.runInContext(source, context);
  const g = context as unknown as Omit<Worker, "listeners">;
  return { strategyFor: g.strategyFor, staleCaches: g.staleCaches, keepable: g.keepable, assetUrlsFrom: g.assetUrlsFrom, listeners };
}

const sw = load();
const get = (path: string, mode = "cors") => sw.strategyFor({ method: "GET", url: ORIGIN + path, mode }, ORIGIN);

describe("service worker: which rule for which request", () => {
  it("page loads use the network first, with the kept shell behind it", () => {
    expect(get("/", "navigate")).toBe("shell");
    expect(get("/desk", "navigate")).toBe("shell");
    expect(get("/desk?kiosk=1&a11y=1", "navigate")).toBe("shell");
    expect(get("/verify", "navigate")).toBe("shell");
  });

  it("hashed build files are answered from the cache first", () => {
    expect(get("/assets/index-CG1DlZmn.js", "cors")).toBe("asset");
    expect(get("/assets/index-DyifZTY_.css", "no-cors")).toBe("asset");
    expect(get("/assets/mukta-vaani-gujarati-400-normal-Bh8Ik9c9.woff2")).toBe("asset");
  });

  it("icons, the manifest and the demo form are kept as an offline fallback", () => {
    expect(get("/manifest.webmanifest")).toBe("static");
    expect(get("/favicon.svg", "no-cors")).toBe("static");
    expect(get("/icons/icon-192.png", "no-cors")).toBe("static");
    expect(get("/demo/forms/index.json")).toBe("static");
    // Opened in its own tab, a file is still that file, never the app shell.
    expect(get("/demo/forms/mock_demo_form.pdf", "navigate")).toBe("static");
  });

  it("never touches /api/: answers, speech and PDFs always go to the network", () => {
    for (const path of ["/api/status", "/api/forms", "/api/sessions/abc", "/api/sessions/abc/render/preflight", "/api/forms/x/pdf", "/api", "/api/speech/tts"]) {
      expect(get(path)).toBe("bypass");
      expect(get(path, "navigate")).toBe("bypass");
    }
  });

  it("never touches /ws/", () => {
    expect(get("/ws/voice")).toBe("bypass");
    expect(get("/ws", "websocket")).toBe("bypass");
    expect(sw.strategyFor({ method: "GET", url: "wss://bolo.example/ws/voice", mode: "websocket" }, ORIGIN)).toBe("bypass");
  });

  it("never handles a POST, a DELETE or any other write, wherever it goes", () => {
    for (const method of ["POST", "PUT", "PATCH", "DELETE", "HEAD"]) {
      for (const path of ["/api/sessions", "/assets/index-CG1DlZmn.js", "/", "/desk"]) {
        expect(sw.strategyFor({ method, url: ORIGIN + path, mode: path === "/" ? "navigate" : "cors" }, ORIGIN)).toBe("bypass");
      }
    }
  });

  it("leaves other sites and unknown paths alone", () => {
    expect(sw.strategyFor({ method: "GET", url: "https://other.example/assets/a.js", mode: "cors" }, ORIGIN)).toBe("bypass");
    expect(sw.strategyFor({ method: "GET", url: "not a url", mode: "cors" }, ORIGIN)).toBe("bypass");
    expect(get("/sw.js")).toBe("bypass");
    expect(get("/sw.js", "navigate")).toBe("bypass");
    expect(get("/healthz")).toBe("bypass");
    // A look-alike folder is not /api/, and it is not kept either.
    expect(get("/apix/thing")).toBe("bypass");
  });
});

describe("service worker: what is kept, and for how long", () => {
  it("keeps only a complete answer from our own origin", () => {
    expect(sw.keepable({ status: 200, type: "basic" })).toBe(true);
    expect(sw.keepable({ status: 206, type: "basic" })).toBe(false);
    expect(sw.keepable({ status: 404, type: "basic" })).toBe(false);
    expect(sw.keepable({ status: 500, type: "basic" })).toBe(false);
    expect(sw.keepable({ status: 200, type: "opaque" })).toBe(false);
    expect(sw.keepable(null)).toBe(false);
  });

  it("from the page's list of loaded files, keeps only this origin's build files", () => {
    expect(
      sw.assetUrlsFrom(
        ["/assets/font-1.woff2", `${ORIGIN}/assets/index-abc.js`, "/assets/font-1.woff2", "/api/sessions/abc", "/ws/voice", "/desk", "https://other.example/assets/x.js", 7, null],
        ORIGIN,
      ),
    ).toEqual([`${ORIGIN}/assets/font-1.woff2`, `${ORIGIN}/assets/index-abc.js`]);
  });

  it("deletes the caches of older builds and nobody else's", () => {
    const built = load(SOURCE.replace('"__BUILD_ID__"', '"abc123"'));
    expect(built.staleCaches(["bolo-seva-abc123", "bolo-seva-old999", "bolo-seva-__BUILD_ID__", "another-app-v1"])).toEqual([
      "bolo-seva-old999",
      "bolo-seva-__BUILD_ID__",
    ]);
  });

  it("has the two markers the build fills in (vite.config.ts)", () => {
    expect(SOURCE).toContain('const BUILD_ID = "__BUILD_ID__";');
    expect(SOURCE).toContain("const BUILT_ASSETS = /*__BUILT_ASSETS__*/ [];");
  });

  it("listens for install, activate, fetch and the page's asset list", () => {
    expect(sw.listeners.sort()).toEqual(["activate", "fetch", "install", "message"]);
  });

  it("uses no library and writes nothing to the console", () => {
    expect(SOURCE).not.toMatch(/importScripts|workbox/i);
    expect(SOURCE).not.toMatch(/console\./);
  });
});
