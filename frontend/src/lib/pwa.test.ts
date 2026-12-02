import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { loadedAssetUrls } from "@/lib/pwa";

const file = (fromFrontend: string) => fileURLToPath(new URL(`../../${fromFrontend}`, import.meta.url));

interface ManifestIcon { src: string; sizes: string; type: string; purpose?: string }
interface Manifest {
  name: string;
  short_name: string;
  start_url: string;
  scope: string;
  display: string;
  lang: string;
  theme_color: string;
  background_color: string;
  icons: ManifestIcon[];
}

const manifest = JSON.parse(readFileSync(file("public/manifest.webmanifest"), "utf8")) as Manifest;

/** Width and height from a PNG's first chunk, or null when the file is not a PNG. */
function pngSize(path: string): { width: number; height: number } | null {
  const bytes = readFileSync(path);
  const signature = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  if (!signature.every((b, i) => bytes[i] === b) || bytes.toString("ascii", 12, 16) !== "IHDR") return null;
  return { width: bytes.readUInt32BE(16), height: bytes.readUInt32BE(20) };
}

describe("manifest.webmanifest", () => {
  it("has what a browser needs to offer 'Install app'", () => {
    expect(manifest.name).toBe("Bolo Seva");
    expect(manifest.short_name.length).toBeGreaterThan(0);
    expect(manifest.short_name.length).toBeLessThanOrEqual(12);
    expect(manifest.start_url).toBe("/desk");
    expect(manifest.scope).toBe("/");
    expect(manifest.display).toBe("standalone");
    expect(manifest.lang).toBe("gu");
  });

  it("uses the app's own paper colour, the same as index.html", () => {
    expect(manifest.theme_color).toBe("#F5F0E6");
    expect(manifest.background_color).toBe("#F5F0E6");
    expect(readFileSync(file("index.html"), "utf8")).toContain('<meta name="theme-color" content="#F5F0E6" />');
  });

  it("lists a 192, a 512 and a maskable 512 icon", () => {
    const any = manifest.icons.filter((i) => (i.purpose ?? "any") === "any").map((i) => i.sizes);
    expect(any).toContain("192x192");
    expect(any).toContain("512x512");
    expect(manifest.icons.some((i) => i.purpose === "maskable" && i.sizes === "512x512")).toBe(true);
  });

  it("every icon file exists, is a PNG and has the size it claims", () => {
    expect(manifest.icons.length).toBeGreaterThanOrEqual(3);
    for (const icon of manifest.icons) {
      expect(icon.type).toBe("image/png");
      const path = file(`public${icon.src}`);
      expect(existsSync(path)).toBe(true);
      const [width, height] = icon.sizes.split("x").map(Number);
      expect(pngSize(path)).toEqual({ width, height });
    }
  });
});

describe("the installable app is wired up", () => {
  it("index.html links the manifest", () => {
    expect(readFileSync(file("index.html"), "utf8")).toContain('<link rel="manifest" href="/manifest.webmanifest" />');
  });

  it("the worker is registered only in a production build, and only where it is supported", () => {
    const main = readFileSync(file("src/main.tsx"), "utf8");
    expect(main).toContain('if (import.meta.env.PROD && "serviceWorker" in navigator) registerServiceWorker();');
  });

  it("the worker keeps every icon the manifest names", () => {
    const sw = readFileSync(file("public/sw.js"), "utf8");
    for (const icon of manifest.icons) expect(sw).toContain(`"${icon.src}"`);
  });

  it("nginx serves the worker and the manifest fresh, with the right types", () => {
    const conf = file("../nginx/nginx.conf");
    if (!existsSync(conf)) return; // the frontend folder checked out on its own
    const nginx = readFileSync(conf, "utf8");
    expect(nginx).toContain("location = /sw.js {");
    expect(nginx).toContain("location = /manifest.webmanifest {");
    const all = nginx.slice(nginx.indexOf("location = /sw.js {"), nginx.indexOf("# The single-page application."));
    expect(all.match(/add_header Cache-Control "no-cache";/g)?.length).toBe(2);
    expect(all.match(/try_files \$uri =404;/g)?.length).toBe(2);
    expect(all).toContain("default_type text/javascript;");
    expect(all).toContain("default_type application/manifest+json;");
  });

  it("the static host does not answer /sw.js or the manifest with index.html", () => {
    const vercel = JSON.parse(readFileSync(file("vercel.json"), "utf8")) as { rewrites: { source: string; destination: string }[] };
    const spa = vercel.rewrites.find((r) => r.destination === "/index.html");
    expect(spa).toBeDefined();
    // Vercel anchors a source pattern to the whole path.
    const pattern = new RegExp(`^${spa!.source}$`);
    for (const path of ["/sw.js", "/manifest.webmanifest", "/icons/icon-192.png", "/assets/a.js", "/api/status"]) {
      expect(pattern.test(path)).toBe(false);
    }
    for (const path of ["/desk", "/forms", "/verify", "/"]) expect(pattern.test(path)).toBe(true);
  });
});

describe("loadedAssetUrls", () => {
  const origin = "https://bolo.example";
  it("picks this origin's build files, once each, as paths", () => {
    expect(
      loadedAssetUrls(
        [
          `${origin}/assets/index-abc.js`,
          `${origin}/assets/index-abc.js`,
          `${origin}/assets/font-def.woff2?v=1`,
          `${origin}/api/forms`,
          `${origin}/favicon.svg`,
          "https://other.example/assets/x.js",
          "not a url",
        ],
        origin,
      ),
    ).toEqual(["/assets/index-abc.js", "/assets/font-def.woff2"]);
  });
  it("never passes an /api/ address to the worker", () => {
    expect(loadedAssetUrls([`${origin}/api/sessions/abc`, `${origin}/ws/voice`], origin)).toEqual([]);
  });
});
