import { describe, expect, it } from "vitest";

import { encodeWav, resample, SPEECH_RATE, toMono } from "@/lib/wav";

const ascii = (b: Uint8Array, at: number, n: number) => String.fromCharCode(...b.slice(at, at + n));

describe("wav", () => {
  it("writes a valid 16 kHz mono 16-bit PCM header", () => {
    const b = encodeWav(new Float32Array(100));
    const v = new DataView(b.buffer);
    expect(ascii(b, 0, 4)).toBe("RIFF");
    expect(ascii(b, 8, 4)).toBe("WAVE");
    expect(ascii(b, 36, 4)).toBe("data");
    expect(v.getUint16(20, true)).toBe(1); // PCM
    expect(v.getUint16(22, true)).toBe(1); // mono
    expect(v.getUint32(24, true)).toBe(SPEECH_RATE);
    expect(v.getUint16(34, true)).toBe(16);
    expect(v.getUint32(40, true)).toBe(200); // 100 samples × 2 bytes
    expect(b.length).toBe(244);
  });

  it("clamps samples and keeps their sign", () => {
    const v = new DataView(encodeWav(new Float32Array([2, -2, 0.5])).buffer);
    expect(v.getInt16(44, true)).toBe(32767);
    expect(v.getInt16(46, true)).toBe(-32768);
    expect(v.getInt16(48, true)).toBe(Math.trunc(0.5 * 0x7fff));
  });

  it("resamples 48 kHz to 16 kHz (one third of the samples)", () => {
    const out = resample(new Float32Array(48_000).fill(0.25), 48_000, 16_000);
    expect(out.length).toBe(16_000);
    expect(out[100]).toBeCloseTo(0.25);
  });

  it("mixes stereo to mono", () => {
    expect([...toMono([new Float32Array([1, 0]), new Float32Array([0, 1])])]).toEqual([0.5, 0.5]);
  });
});
