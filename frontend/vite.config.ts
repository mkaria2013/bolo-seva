import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

// In development the API runs behind nginx on :8080 (docker compose up).
// Override with BOLO_API=http://localhost:8000 to talk to uvicorn directly.
const api = process.env.BOLO_API ?? "http://localhost:8080";

/**
 * After a build, write this build's id and its JS and CSS file names into
 * dist/sw.js (public/sw.js has two markers for them). Each build then has its
 * own cache name, so the service worker deletes the previous build's files.
 * Fonts and the large pdf.js worker are left out: they are kept when first used.
 */
const stampServiceWorker = (): Plugin => ({
  name: "bolo-seva-stamp-sw",
  apply: "build",
  closeBundle() {
    const dist = fileURLToPath(new URL("./dist", import.meta.url));
    const sw = join(dist, "sw.js");
    if (!existsSync(sw) || !existsSync(join(dist, "assets"))) return;
    const assets = readdirSync(join(dist, "assets")).filter((f) => /\.(js|css)$/.test(f)).sort().map((f) => `/assets/${f}`);
    const id = createHash("sha256").update(readFileSync(join(dist, "index.html"))).update(assets.join("|")).digest("hex").slice(0, 12);
    const stamped = readFileSync(sw, "utf8").replace('"__BUILD_ID__"', JSON.stringify(id)).replace("/*__BUILT_ASSETS__*/ []", JSON.stringify(assets));
    writeFileSync(sw, stamped);
  },
});

export default defineConfig({
  plugins: [react(), stampServiceWorker()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: api, changeOrigin: true },
      "/ws": { target: api.replace(/^http/, "ws"), ws: true },
    },
  },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 900 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
