import { describe, expect, it } from "vitest";

import {
  CHECK_IN_AFTER_MS, MAX_UTTERANCE_MS, PAUSE_AFTER_MS, SILENCE_MS, createPreRoll, createSegmenter, floatToPcm16, framesToWav, silenceMsFor, silenceStep,
  toSpeechPcm, type SegmentEvent,
} from "@/lib/pcmCapture";

const QUIET = 0.001;
const LOUD = 0.2;

/** Feed a level every 50 ms for `ms`; return every event seen. */
function run(seg: ReturnType<typeof createSegmenter>, level: number, ms: number, clock: { t: number }): SegmentEvent[] {
  const seen: SegmentEvent[] = [];
  for (let end = clock.t + ms; clock.t < end; clock.t += 50) seen.push(seg.feed(level, clock.t));
  return seen;
}

describe("floatToPcm16", () => {
  it("scales and clamps", () => {
    expect([...floatToPcm16(new Float32Array([0, 1, -1, 0.5, 2, -2]))]).toEqual([0, 32767, -32768, 16383, 32767, -32768]);
  });

  it("makes 16 kHz PCM from a 48 kHz block", () => {
    const block = new Float32Array(4800).fill(0.25);
    const pcm = toSpeechPcm(block, 48_000);
    expect(pcm).toHaveLength(1600);
    expect(pcm[100]).toBe(8191);
    expect(toSpeechPcm(new Float32Array(160), 16_000)).toHaveLength(160);
  });
});

describe("framesToWav", () => {
  it("writes a 16 kHz mono 16-bit header and the frames in order", () => {
    const a = new Int16Array([1, 2]).buffer;
    const b = new Int16Array([3]).buffer;
    const wav = framesToWav([a, b]);
    const view = new DataView(wav.buffer);
    expect(String.fromCharCode(...wav.slice(0, 4))).toBe("RIFF");
    expect(String.fromCharCode(...wav.slice(8, 12))).toBe("WAVE");
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint32(24, true)).toBe(16_000);
    expect(view.getUint16(34, true)).toBe(16);
    expect(view.getUint32(40, true)).toBe(6);
    expect(wav).toHaveLength(50);
    expect([view.getInt16(44, true), view.getInt16(46, true), view.getInt16(48, true)]).toEqual([1, 2, 3]);
  });
});

describe("silenceMsFor: per-field end of speech (V-2)", () => {
  it("maps what the agent expects to a pause length", () => {
    expect(silenceMsFor("digits")).toBe(900);
    expect(silenceMsFor("name")).toBe(1500);
    expect(silenceMsFor("address")).toBe(2000);
    expect(silenceMsFor("yes_no")).toBe(800);
    expect(silenceMsFor("free")).toBe(1500);
    expect(SILENCE_MS).toEqual({ digits: 900, name: 1500, address: 2000, yes_no: 800, free: 1500 });
  });

  it("treats a missing or unknown hint as free", () => {
    for (const hint of [null, undefined, "", "something new"]) expect(silenceMsFor(hint)).toBe(1500);
  });
});

describe("createSegmenter: one answer after another", () => {
  it("says started, then ended after the pause", () => {
    const seg = createSegmenter(800);
    const clock = { t: 0 };
    expect(new Set(run(seg, QUIET, 400, clock))).toEqual(new Set(["waiting"]));
    const speech = run(seg, LOUD, 600, clock);
    expect(speech.filter((e) => e === "started")).toHaveLength(1);
    expect(speech[speech.length - 1]).toBe("speaking");
    expect(seg.speaking).toBe(true);
    expect(run(seg, QUIET, 700, clock).every((e) => e === "speaking")).toBe(true); // 700 ms: not over yet
    expect(run(seg, QUIET, 200, clock)).toContain("ended");
    expect(seg.feed(LOUD, clock.t)).toBe("ended"); // stays ended until reset
  });

  it("uses the pause it was given: an address waits longer than a yes", () => {
    const untilEnd = (silenceMs: number) => {
      const seg = createSegmenter(silenceMs);
      const clock = { t: 0 };
      run(seg, QUIET, 300, clock);
      run(seg, LOUD, 500, clock);
      const from = clock.t;
      while (seg.feed(QUIET, clock.t) !== "ended") clock.t += 50;
      return clock.t - from;
    };
    expect(untilEnd(silenceMsFor("yes_no"))).toBeLessThan(untilEnd(silenceMsFor("address")));
    expect(untilEnd(2000)).toBeGreaterThanOrEqual(2000);
    expect(untilEnd(800)).toBeLessThan(1000);
  });

  it("waits through a long silence without ending anything", () => {
    const seg = createSegmenter();
    const clock = { t: 0 };
    expect(new Set(run(seg, QUIET, 90_000, clock))).toEqual(new Set(["waiting"]));
    expect(run(seg, LOUD, 500, clock)).toContain("started"); // and still hears the answer after it
  });

  it("gives a full-length answer even after a long wait", () => {
    const seg = createSegmenter();
    const clock = { t: 0 };
    run(seg, QUIET, 19_000, clock);
    const speech = run(seg, LOUD, 10_000, clock);
    expect(speech).toContain("started");
    expect(speech).not.toContain("ended"); // the 20 s limit counts from the answer, not from the wait
  });

  it("ends an answer that never stops at the limit", () => {
    const seg = createSegmenter();
    const clock = { t: 0 };
    run(seg, QUIET, 200, clock);
    expect(run(seg, LOUD, MAX_UTTERANCE_MS + 500, clock)).toContain("ended");
  });

  it("listens for the next answer after reset", () => {
    const seg = createSegmenter(800);
    const clock = { t: 0 };
    run(seg, LOUD, 500, clock);
    run(seg, QUIET, 1000, clock);
    seg.reset();
    expect(seg.speaking).toBe(false);
    expect(run(seg, QUIET, 300, clock).every((e) => e === "waiting")).toBe(true);
    expect(run(seg, LOUD, 500, clock)).toContain("started");
  });

  it("applies a new pause length to the next answer only", () => {
    const seg = createSegmenter(2000);
    const clock = { t: 0 };
    run(seg, LOUD, 500, clock);
    seg.setSilenceMs(800); // mid-answer: this answer keeps 2000 ms
    expect(run(seg, QUIET, 1500, clock)).not.toContain("ended");
    expect(run(seg, QUIET, 600, clock)).toContain("ended");
    seg.reset();
    run(seg, LOUD, 500, clock);
    expect(run(seg, QUIET, 900, clock)).toContain("ended");
  });

  it("ignores a click", () => {
    const seg = createSegmenter();
    const clock = { t: 0 };
    run(seg, QUIET, 300, clock);
    expect(run(seg, 0.3, 100, clock)).not.toContain("started");
    expect(run(seg, QUIET, 2000, clock).every((e) => e === "waiting")).toBe(true);
  });
});

describe("createPreRoll", () => {
  it("keeps about the last half second", () => {
    const pre = createPreRoll(8000);
    for (let i = 0; i < 10; i++) pre.push(new Int16Array(2048).fill(i));
    const kept = pre.take();
    const samples = kept.reduce((n, b) => n + b.length, 0);
    expect(samples).toBeGreaterThanOrEqual(8000);
    expect(samples).toBeLessThan(8000 + 2048);
    expect(kept[kept.length - 1]![0]).toBe(9); // newest last
    expect(pre.take()).toEqual([]);
  });

  it("keeps one block even when it is longer than the window", () => {
    const pre = createPreRoll(100);
    pre.push(new Int16Array(4096));
    expect(pre.take()).toHaveLength(1);
  });
});

describe("silenceStep: a long silence (V-2)", () => {
  it("asks once after 75 s", () => {
    expect(silenceStep(74_999, false)).toBe("none");
    expect(silenceStep(CHECK_IN_AFTER_MS, false)).toBe("check_in");
    expect(silenceStep(200_000, false)).toBe("check_in");
  });

  it("pauses the microphone 45 s after asking, and not before", () => {
    expect(silenceStep(44_999, true)).toBe("none");
    expect(silenceStep(PAUSE_AFTER_MS, true)).toBe("pause");
    expect(CHECK_IN_AFTER_MS).toBe(75_000);
    expect(PAUSE_AFTER_MS).toBe(45_000);
  });
});
