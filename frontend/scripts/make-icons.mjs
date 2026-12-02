/*
 * Draws the app icons for the installable app (public/manifest.webmanifest).
 * Run once, by hand, from the frontend folder:   node scripts/make-icons.mjs
 * The PNG files it writes are committed, so the build never needs this script.
 *
 * Only Node built-ins are used: the picture is the favicon's two form boxes
 * (public/favicon.svg), drawn pixel by pixel and written with a small PNG encoder.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const NAVY = [0x17, 0x23, 0x4d];
const CREAM = [0xf5, 0xf0, 0xe6];
const CORAL = [0xf0, 0x5b, 0x3a];

/** The favicon, on its own 32 x 32 grid. Returns [r, g, b, alpha] for one point. */
function favicon(x, y, rounded) {
  if (rounded) {
    // Corner radius 7, as in favicon.svg. Outside the corner the icon is clear.
    const cx = Math.min(Math.max(x, 7), 25);
    const cy = Math.min(Math.max(y, 7), 25);
    if ((x - cx) ** 2 + (y - cy) ** 2 > 49) return [0, 0, 0, 0];
  }
  // Right box: filled coral (17..26 by 9..23, plus half of the 2-unit outline).
  if (x >= 16 && x <= 27 && y >= 8 && y <= 24) return [...CORAL, 255];
  // Left box: a cream outline 2 units wide around 6..15 by 9..23.
  const inOuter = x >= 5 && x <= 16 && y >= 8 && y <= 24;
  const inInner = x > 7 && x < 14 && y > 10 && y < 22;
  if (inOuter && !inInner) return [...CREAM, 255];
  return [...NAVY, 255];
}

/**
 * One icon as RGBA bytes. `maskable` icons fill the whole square (the phone
 * cuts its own shape) and keep the picture inside the middle 80 percent.
 */
function draw(size, maskable) {
  const SS = 4; // 4 x 4 samples per pixel, for smooth edges
  const scale = maskable ? 0.78 : 1;
  const out = Buffer.alloc(size * size * 4);
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      let r = 0, g = 0, b = 0, a = 0;
      for (let sy = 0; sy < SS; sy++) {
        for (let sx = 0; sx < SS; sx++) {
          // Pixel centre → the favicon's 32-unit grid, scaled about the middle.
          const u = ((px + (sx + 0.5) / SS) / size - 0.5) / scale + 0.5;
          const v = ((py + (sy + 0.5) / SS) / size - 0.5) / scale + 0.5;
          const inside = u >= 0 && u <= 1 && v >= 0 && v <= 1;
          const c = inside ? favicon(u * 32, v * 32, !maskable) : [...NAVY, 255];
          r += c[0] * c[3];
          g += c[1] * c[3];
          b += c[2] * c[3];
          a += c[3];
        }
      }
      const i = (py * size + px) * 4;
      out[i] = a ? Math.round(r / a) : 0;
      out[i + 1] = a ? Math.round(g / a) : 0;
      out[i + 2] = a ? Math.round(b / a) : 0;
      out[i + 3] = Math.round(a / (SS * SS));
    }
  }
  return out;
}

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(buf) {
  let c = 0xffffffff;
  for (const byte of buf) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function chunk(type, data) {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(data.length, 0);
  head.write(type, 4, "ascii");
  const tail = Buffer.alloc(4);
  tail.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), data])), 0);
  return Buffer.concat([head, data, tail]);
}

/** RGBA bytes → a PNG file (8-bit colour with alpha, no filtering). */
function png(size, rgba) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header[8] = 8; // bits per channel
  header[9] = 6; // colour type: RGBA
  const rows = Buffer.alloc(size * (size * 4 + 1));
  for (let y = 0; y < size; y++) {
    rgba.copy(rows, y * (size * 4 + 1) + 1, y * size * 4, (y + 1) * size * 4); // filter byte 0 stays first
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(rows, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

const outDir = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "icons");
mkdirSync(outDir, { recursive: true });
for (const [name, size, maskable] of [
  ["icon-192.png", 192, false],
  ["icon-512.png", 512, false],
  ["icon-maskable-512.png", 512, true],
]) {
  writeFileSync(join(outDir, name), png(size, draw(size, maskable)));
}
process.stdout.write("Wrote 3 icons.\n");
