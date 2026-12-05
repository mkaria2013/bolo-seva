import type { LanguageCode } from "@/lib/contracts";
import { SPEECH_RATE, applyBrowserVoice, speechRate } from "@/lib/speech";

/**
 * The agent's voice from /ws/voice (V-1). The server sends one reply's audio
 * as `audio_chunk` events; this file puts the chunks back together in order,
 * plays one reply at a time and says when the reply finished, so the
 * microphone can open again (half-duplex).
 *
 * The ordering rules are pure and unit-tested. Playing is behind `PlayClip`,
 * so the queue itself is tested with a fake player.
 */

export interface AudioChunk {
  turn_id: string;
  seq: number;
  mime: string;
  data_b64: string;
  last: boolean;
  /** The short "one moment" line, not the reply. */
  filler?: boolean;
}

/** An audio_chunk event's data, or null when a field is missing or wrong. */
export function readAudioChunk(data: Record<string, unknown>): AudioChunk | null {
  const { turn_id, seq, mime, data_b64, last, filler } = data;
  if (typeof turn_id !== "string" || typeof data_b64 !== "string" || typeof mime !== "string") return null;
  if (typeof seq !== "number" || !Number.isInteger(seq) || seq < 0 || typeof last !== "boolean") return null;
  return { turn_id, seq, mime, data_b64, last, filler: filler === true };
}

export interface Clip {
  turnId: string;
  filler: boolean;
  mime: string;
  /** The base64 pieces, in order. */
  parts: string[];
}

/**
 * Puts chunks back together. `add` returns the whole clip when its last piece
 * is in, and null before that. Chunks of another turn than `current` are
 * dropped: that reply was interrupted or is over. Pieces may arrive in any
 * order; a piece that arrives twice counts once.
 */
export function createChunkAssembler() {
  let current: string | null = null;
  const open = new Map<string, { mime: string; parts: Map<number, string>; total: number | null }>();
  return {
    /** The turn whose audio is wanted now. Everything else is forgotten. */
    setTurn(turnId: string | null) {
      current = turnId;
      for (const key of [...open.keys()]) if (!turnId || !key.startsWith(`${turnId}|`)) open.delete(key);
    },
    get turn() {
      return current;
    },
    add(c: AudioChunk): Clip | null {
      if (current === null || c.turn_id !== current) return null; // stale
      const key = `${c.turn_id}|${c.filler ? "f" : "r"}`;
      const stream = open.get(key) ?? { mime: c.mime, parts: new Map<number, string>(), total: null };
      open.set(key, stream);
      if (!stream.parts.has(c.seq)) stream.parts.set(c.seq, c.data_b64);
      if (c.last) stream.total = c.seq + 1;
      if (stream.total === null || stream.parts.size < stream.total) return null;
      const parts: string[] = [];
      for (let i = 0; i < stream.total; i++) {
        const part = stream.parts.get(i);
        if (part === undefined) return null; // a piece beyond the end arrived, one inside is missing
        parts.push(part);
      }
      open.delete(key);
      return { turnId: c.turn_id, filler: c.filler === true, mime: stream.mime, parts };
    },
  };
}

/** Base64 pieces to bytes. Every piece is complete base64 by itself (the server cuts at 3 bytes). */
export function clipBytes(parts: string[]): Uint8Array {
  const decoded = parts.map((p) => atob(p));
  const out = new Uint8Array(decoded.reduce((n, s) => n + s.length, 0));
  let at = 0;
  for (const s of decoded) for (let i = 0; i < s.length; i++) out[at++] = s.charCodeAt(i);
  return out;
}

/** Plays one clip. `done` resolves true when it played to the end, false when it could not play. */
export type PlayClip = (bytes: Uint8Array, mime: string) => { done: Promise<boolean>; stop: () => void };

export interface AudioQueueOptions {
  /** The reply of this turn finished playing (or could not play: `played` false). */
  onDone: (turnId: string, played: boolean) => void;
  play?: PlayClip;
}

export interface AudioQueue {
  /** The turn whose audio is wanted. Audio of any other turn stops and is dropped. */
  setTurn(turnId: string | null): void;
  push(chunk: AudioChunk): void;
  /** Stop now (barge-in). `onDone` is not called. */
  stop(): void;
  readonly playing: boolean;
}

export function createAudioQueue(o: AudioQueueOptions): AudioQueue {
  const play = o.play ?? playWithAudioElement;
  const assembler = createChunkAssembler();
  let waiting: Clip[] = [];
  let now: { clip: Clip; stop: () => void } | null = null;
  /** Turns whose reply has started: their filler has no place any more. */
  let replyStarted: string | null = null;
  let run = 0;

  const next = () => {
    if (now) return;
    const clip = waiting.shift();
    if (!clip) return;
    const mine = ++run;
    let handle: { done: Promise<boolean>; stop: () => void };
    try {
      handle = play(clipBytes(clip.parts), clip.mime);
    } catch {
      handle = { done: Promise.resolve(false), stop: () => undefined };
    }
    now = { clip, stop: handle.stop };
    void handle.done
      .catch(() => false)
      .then((played) => {
        if (mine !== run) return; // stopped, or another turn took over
        now = null;
        if (!clip.filler) o.onDone(clip.turnId, played);
        next();
      });
  };

  const stop = () => {
    run += 1;
    waiting = [];
    const playing = now;
    now = null;
    playing?.stop();
  };

  return {
    setTurn(turnId) {
      if (assembler.turn === turnId) return;
      stop();
      replyStarted = null;
      assembler.setTurn(turnId);
    },
    push(chunk) {
      const clip = assembler.add(chunk);
      if (!clip) return;
      if (clip.filler && replyStarted === clip.turnId) return; // "one moment" after the answer: pointless
      if (!clip.filler) replyStarted = clip.turnId;
      waiting.push(clip);
      next();
    },
    stop,
    get playing() {
      return now !== null || waiting.length > 0;
    },
  };
}

/* ---------- browser adapters (not unit-tested: they need a real browser) ---------- */

/** Play bytes with an <audio> element, the same way lib/speech.ts plays the REST voice. */
const playWithAudioElement: PlayClip = (bytes, mime) => {
  const url = URL.createObjectURL(new Blob([bytes], { type: mime || "audio/wav" }));
  const audio = new Audio(url);
  audio.playbackRate = speechRate() / SPEECH_RATE.normal;
  let settle: (played: boolean) => void = () => undefined;
  const done = new Promise<boolean>((resolve) => {
    settle = resolve;
  });
  const finish = (played: boolean) => {
    URL.revokeObjectURL(url);
    settle(played);
  };
  audio.onended = () => finish(true);
  audio.onerror = () => finish(false);
  audio.play().catch(() => finish(false)); // autoplay blocked, or the format is not supported
  return {
    done,
    stop: () => {
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      finish(false);
    },
  };
};

/**
 * The browser's own voice, for `speak_in_browser`. `onEnd` is called once,
 * when the line ended, was cancelled, or could not be spoken at all.
 */
export function speakInBrowser(text: string, lang: LanguageCode, onEnd?: () => void): void {
  let ended = false;
  const end = () => {
    if (ended) return;
    ended = true;
    onEnd?.();
  };
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    end();
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    applyBrowserVoice(u, lang);
    u.rate = speechRate();
    u.onend = end;
    u.onerror = end;
    window.speechSynthesis.speak(u);
  } catch {
    end();
  }
}
