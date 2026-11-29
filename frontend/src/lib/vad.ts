/**
 * Voice activity detection (C3.3): has the customer finished speaking?
 * Pure logic, fed one loudness level (RMS, 0..1) at a time, so it is unit-tested.
 *
 * - Speech starts when the level stays above `speechLevel` for `speechMs`.
 * - After speech, `silenceMs` below the level means done.
 * - No speech within `noSpeechMs`, or `maxMs` in all, also means done.
 * The noise floor of the first quiet frames raises the level in a noisy room.
 */
export interface VadOptions {
  speechLevel: number;
  speechMs: number;
  silenceMs: number;
  noSpeechMs: number;
  maxMs: number;
}

export const VAD_DEFAULTS: VadOptions = { speechLevel: 0.02, speechMs: 150, silenceMs: 1200, noSpeechMs: 7000, maxMs: 20000 };

export type VadState = "waiting" | "speaking" | "done";

export function createVad(options: Partial<VadOptions> = {}) {
  const o = { ...VAD_DEFAULTS, ...options };
  let start = -1;
  let loudSince = -1;
  let quietSince = -1;
  let spoke = false;
  let floor = 0;
  let floorFrames = 0;
  let state: VadState = "waiting";

  return {
    get spoke() {
      return spoke;
    },
    /** Feed one level at time `now` (ms). Returns the state after it. */
    feed(level: number, now: number): VadState {
      if (state === "done") return state;
      if (start < 0) start = now;
      // Only quiet frames teach the noise floor: a customer who speaks at once is not noise.
      if (floorFrames < 5 && !spoke && level < o.speechLevel * 4) {
        floor = (floor * floorFrames + level) / (floorFrames + 1);
        floorFrames += 1;
      }
      const threshold = Math.max(o.speechLevel, floor * 2.5);
      const loud = level >= threshold;
      if (loud) {
        quietSince = -1;
        if (loudSince < 0) loudSince = now;
        if (!spoke && now - loudSince >= o.speechMs) spoke = true;
      } else {
        loudSince = -1;
        if (quietSince < 0) quietSince = now;
      }
      if (spoke) state = !loud && now - quietSince >= o.silenceMs ? "done" : "speaking";
      else if (now - start >= o.noSpeechMs) state = "done";
      if (now - start >= o.maxMs) state = "done";
      return state;
    },
  };
}

/** The RMS level of one block of samples. */
export function rms(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i]! * samples[i]!;
  return samples.length ? Math.sqrt(sum / samples.length) : 0;
}
