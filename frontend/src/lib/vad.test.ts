import { describe, expect, it } from "vitest";

import { createVad, rms } from "@/lib/vad";

/** Feed a level every 50 ms for `ms`; return the last state. */
function run(vad: ReturnType<typeof createVad>, level: number, ms: number, from: { t: number }) {
  let state = "waiting";
  for (let end = from.t + ms; from.t < end; from.t += 50) state = vad.feed(level, from.t);
  return state;
}

describe("vad", () => {
  it("is done after speech and then 1.2 s of quiet", () => {
    const vad = createVad();
    const t = { t: 0 };
    expect(run(vad, 0.001, 300, t)).toBe("waiting");
    expect(run(vad, 0.2, 800, t)).toBe("speaking");
    expect(run(vad, 0.001, 1000, t)).toBe("speaking"); // a pause between words
    expect(run(vad, 0.001, 400, t)).toBe("done");
  });

  it("keeps listening through short pauses", () => {
    const vad = createVad();
    const t = { t: 0 };
    run(vad, 0.2, 500, t);
    run(vad, 0.001, 700, t);
    expect(run(vad, 0.2, 500, t)).toBe("speaking");
  });

  it("ignores a click shorter than the speech time", () => {
    const vad = createVad();
    const t = { t: 0 };
    run(vad, 0.001, 300, t);
    run(vad, 0.3, 100, t);
    expect(vad.spoke).toBe(false);
    expect(run(vad, 0.001, 2000, t)).toBe("waiting");
  });

  it("gives up when nobody speaks", () => {
    const t = { t: 0 };
    expect(run(createVad({ noSpeechMs: 3000 }), 0.001, 3100, t)).toBe("done");
  });

  it("rises above the noise of a busy branch", () => {
    const vad = createVad();
    const t = { t: 0 };
    expect(run(vad, 0.05, 2000, t)).toBe("waiting"); // steady noise is not speech
    expect(run(vad, 0.3, 400, t)).toBe("speaking");
  });

  it("stops at the time limit", () => {
    const t = { t: 0 };
    expect(run(createVad({ maxMs: 3000 }), 0.3, 3100, t)).toBe("done");
  });

  it("measures RMS", () => {
    expect(rms(new Float32Array([0.5, -0.5, 0.5, -0.5]))).toBeCloseTo(0.5);
    expect(rms(new Float32Array())).toBe(0);
  });
});
