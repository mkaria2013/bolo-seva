import type { ExpectKind } from "@/lib/voiceSocket";
import { createVad, rms, VAD_DEFAULTS } from "@/lib/vad";
import { resample, SPEECH_RATE } from "@/lib/wav";

/**
 * The microphone for /ws/voice (V-1): raw audio as 16 kHz PCM16 mono blocks,
 * while the customer speaks, with the loudness of each block for lib/vad.ts.
 *
 * The numbers and the "has the customer started / finished" logic are pure and
 * unit-tested. `startPcmCapture` is the browser part (AudioWorklet, with a
 * ScriptProcessor fallback) and has not been run against a real microphone.
 */

/* ---------- pure: samples ---------- */

/** Float samples in [-1, 1] to 16-bit PCM. Out-of-range samples are clamped. */
export function floatToPcm16(samples: Float32Array): Int16Array {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]!));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

/** One block from the browser (any rate) to 16 kHz PCM16, as the server wants it. */
export function toSpeechPcm(block: Float32Array, fromRate: number): Int16Array {
  return floatToPcm16(resample(block, fromRate, SPEECH_RATE));
}

/**
 * PCM16 frames (as sent on the socket) as one 16 kHz mono WAV file, for the
 * REST speech endpoint when the socket is gone.
 */
export function framesToWav(frames: ArrayBuffer[], rate: number = SPEECH_RATE): Uint8Array {
  const size = frames.reduce((n, f) => n + f.byteLength, 0);
  const bytes = new Uint8Array(44 + size);
  const view = new DataView(bytes.buffer);
  const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + size, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, size, true);
  let at = 44;
  for (const f of frames) {
    bytes.set(new Uint8Array(f), at);
    at += f.byteLength;
  }
  return bytes;
}

/* ---------- pure: how long a pause ends the answer (V-2) ---------- */

/**
 * End-of-speech silence for what the agent asked. A number is said fast and
 * ends sharply; an address has pauses in it; "yes" is one word.
 */
export const SILENCE_MS: Record<ExpectKind, number> = { digits: 900, name: 1500, address: 2000, yes_no: 800, free: 1500 };

export function silenceMsFor(expect: string | null | undefined): number {
  return (expect && (SILENCE_MS as Record<string, number>)[expect]) || SILENCE_MS.free;
}

/* ---------- pure: one utterance after another ---------- */

export type SegmentEvent = "waiting" | "started" | "speaking" | "ended";

/** One answer is never longer than this (the server's limit is 30 s). */
export const MAX_UTTERANCE_MS = 20_000;
/** While nobody speaks, the detector starts fresh this often, so its clock and noise floor stay current. */
const REARM_MS = 3000;

/**
 * Hands-free listening on top of lib/vad.ts. The microphone stays open; this
 * says when an answer starts and when it has ended. After "ended", call
 * `reset()` to listen for the next answer.
 */
export function createSegmenter(silenceMs: number = SILENCE_MS.free) {
  let silence = silenceMs;
  let vad = createVad({ silenceMs: silence, noSpeechMs: Number.POSITIVE_INFINITY, maxMs: MAX_UTTERANCE_MS });
  let armedAt = -1;
  let speaking = false;
  let ended = false;
  const arm = () => {
    vad = createVad({ silenceMs: silence, noSpeechMs: Number.POSITIVE_INFINITY, maxMs: MAX_UTTERANCE_MS });
    armedAt = -1;
    speaking = false;
    ended = false;
  };
  return {
    get speaking() {
      return speaking;
    },
    /** Applies to the next answer; an answer being spoken keeps its own value. */
    setSilenceMs(ms: number) {
      silence = ms;
      if (!speaking) arm();
    },
    reset: arm,
    feed(level: number, now: number): SegmentEvent {
      if (ended) return "ended";
      if (armedAt < 0) armedAt = now;
      // Quiet for a while and nothing said: start fresh, so the 20 s limit counts from the first word.
      if (!speaking && now - armedAt >= REARM_MS && level < VAD_DEFAULTS.speechLevel) {
        arm();
        armedAt = now;
      }
      const state = vad.feed(level, now);
      if (!speaking) {
        if (vad.spoke) {
          speaking = true;
          if (state === "done") ended = true;
          return ended ? "ended" : "started";
        }
        if (state === "done") arm(); // the limit passed with nothing said: listen again
        return "waiting";
      }
      if (state === "done") {
        ended = true;
        return "ended";
      }
      return "speaking";
    },
  };
}

/** The last half second before speech was detected: the first syllable is in it. */
export function createPreRoll(maxSamples: number = SPEECH_RATE / 2) {
  let blocks: Int16Array[] = [];
  let total = 0;
  return {
    push(block: Int16Array) {
      blocks.push(block);
      total += block.length;
      while (blocks.length > 1 && total - blocks[0]!.length >= maxSamples) total -= blocks.shift()!.length;
    },
    /** The kept blocks, oldest first. The buffer is empty after. */
    take(): Int16Array[] {
      const out = blocks;
      blocks = [];
      total = 0;
      return out;
    },
  };
}

/* ---------- pure: a long silence (V-2) ---------- */

/** No speech for this long: ask "are you still there?". */
export const CHECK_IN_AFTER_MS = 75_000;
/** Still nothing this long after the question: pause the microphone. The session stays. */
export const PAUSE_AFTER_MS = 45_000;

/** What to do after `idleMs` without speech. `checkedIn`: the question was already asked. */
export function silenceStep(idleMs: number, checkedIn: boolean): "none" | "check_in" | "pause" {
  if (!checkedIn) return idleMs >= CHECK_IN_AFTER_MS ? "check_in" : "none";
  return idleMs >= PAUSE_AFTER_MS ? "pause" : "none";
}

/* ---------- browser adapters (not unit-tested: they need a real microphone) ---------- */

export type CaptureError = "denied" | "no_mic" | "unsupported";

export interface PcmCapture {
  stop: () => void;
}

type AudioContextCtor = new () => AudioContext;

/**
 * A new AudioContext. Call it inside the tap handler: iOS only starts audio
 * from a user gesture. Null when the browser has none.
 */
export function createAudioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor };
  const Ctor = w.AudioContext ?? w.webkitAudioContext;
  if (!Ctor) return null;
  try {
    const ctx = new Ctor();
    void ctx.resume().catch(() => undefined);
    return ctx;
  } catch {
    return null;
  }
}

export const canCapturePcm = (): boolean =>
  typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;

/** The worklet: collects the microphone into blocks of 2048 samples and posts them. */
const WORKLET = `
class BoloPcm extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(2048); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) {
        this.buf[this.n++] = ch[i];
        if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor("bolo-pcm", BoloPcm);
`;

/**
 * Open the microphone and call `onBlock` with each block as 16 kHz PCM16 and
 * its loudness (RMS, 0..1). `ctx` must come from `createAudioContext()` in the
 * tap handler. Rejects with a CaptureError.
 */
export async function startPcmCapture(ctx: AudioContext, onBlock: (pcm: Int16Array, level: number) => void): Promise<PcmCapture> {
  if (!canCapturePcm()) throw "unsupported" as CaptureError;
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    const name = err instanceof DOMException ? err.name : "";
    throw (name === "NotAllowedError" || name === "SecurityError" ? "denied" : "no_mic") as CaptureError;
  }
  let stopped = false;
  const handle = (block: Float32Array) => {
    if (stopped) return;
    onBlock(toSpeechPcm(block, ctx.sampleRate), rms(block));
  };
  const nodes: AudioNode[] = [];
  try {
    if (ctx.state === "suspended") await ctx.resume();
    const source = ctx.createMediaStreamSource(stream);
    // Nothing of the microphone may reach the loudspeaker: a silent gain keeps the graph running.
    const mute = ctx.createGain();
    mute.gain.value = 0;
    mute.connect(ctx.destination);
    nodes.push(source, mute);
    let tap: AudioNode | null = null;
    if (ctx.audioWorklet && typeof AudioWorkletNode !== "undefined") {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
        const node = new AudioWorkletNode(ctx, "bolo-pcm");
        node.port.onmessage = (e: MessageEvent) => handle(e.data as Float32Array);
        tap = node;
      } catch {
        tap = null; // no worklet here (an old browser, a strict policy): the older API below
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    if (!tap) {
      const node = ctx.createScriptProcessor(4096, 1, 1);
      node.onaudioprocess = (e) => handle(new Float32Array(e.inputBuffer.getChannelData(0)));
      tap = node;
    }
    nodes.push(tap);
    source.connect(tap);
    tap.connect(mute);
  } catch {
    stream.getTracks().forEach((t) => t.stop());
    nodes.forEach((n) => n.disconnect());
    throw "unsupported" as CaptureError;
  }
  return {
    stop: () => {
      if (stopped) return;
      stopped = true;
      nodes.forEach((n) => {
        try {
          n.disconnect();
        } catch {
          /* already disconnected */
        }
      });
      stream.getTracks().forEach((t) => t.stop());
    },
  };
}
