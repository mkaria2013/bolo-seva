import { api } from "@/lib/api";
import type { LanguageCode } from "@/lib/contracts";

/**
 * Browser speech: the keyless path (docs/design-rules.md).
 * Speech out uses speechSynthesis. Speech in uses webkitSpeechRecognition,
 * which works in Chrome and Edge. Every call degrades quietly when the browser
 * lacks the API, so the caller can fall back to tapping an answer.
 */

/*
 * Server voice (Sarvam). When the server says it has a voice provider, speak()
 * plays the server's audio, and falls back to the browser's voice if that call
 * fails. Every speak() replaces the one before; stopSpeaking() stops both kinds.
 */
let serverVoice = false;
let playing: HTMLAudioElement | null = null;
let playingUrl: string | null = null;
let turn = 0;

/** Called by the desk once it knows whether the server has a voice provider. */
export function setServerVoice(on: boolean): void {
  serverVoice = on;
}

function stopServerAudio(): void {
  playing?.pause();
  playing = null;
  if (playingUrl) URL.revokeObjectURL(playingUrl);
  playingUrl = null;
}

async function speakViaServer(text: string, lang: LanguageCode, mine: number): Promise<void> {
  const res = await api.textToSpeech(text, lang).catch(() => null);
  if (mine !== turn) return; // a newer speak() or a stop happened meanwhile
  if (!res) {
    browserSpeak(text, lang);
    return;
  }
  playingUrl = URL.createObjectURL(res.audio);
  playing = new Audio(playingUrl);
  playing.onended = stopServerAudio;
  await playing.play().catch(() => browserSpeak(text, lang)); // autoplay blocked: use the browser voice
}

export function speak(text: string, lang: LanguageCode): boolean {
  const mine = ++turn;
  stopServerAudio();
  if (serverVoice) {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      /* nothing is speaking */
    }
    void speakViaServer(text, lang, mine);
    return true;
  }
  return browserSpeak(text, lang);
}

function browserSpeak(text: string, lang: LanguageCode): boolean {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    u.rate = 0.95;
    window.speechSynthesis.speak(u);
    return true;
  } catch {
    return false;
  }
}

/** Stop any speech now. Called when the customer presses the mic (barge-in). */
export function stopSpeaking(): void {
  turn += 1;
  stopServerAudio();
  try {
    window.speechSynthesis?.cancel();
  } catch {
    /* nothing is speaking */
  }
}

interface RecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
}

type RecognitionCtor = new () => RecognitionLike;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const canListen = (): boolean => recognitionCtor() !== null;

export interface Listener {
  stop: () => void;
  abort: () => void;
}

/** Start listening. Partial text streams to onPartial; the final text goes to onFinal once. */
export function listen(
  lang: LanguageCode,
  handlers: { onPartial: (text: string) => void; onFinal: (text: string) => void; onError: (code: string) => void },
): Listener | null {
  const Ctor = recognitionCtor();
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.lang = lang;
  rec.interimResults = true;
  rec.continuous = false;
  let finalText = "";
  rec.onresult = (e) => {
    let interim = "";
    for (let i = 0; i < e.results.length; i++) {
      const r = e.results[i]!;
      if (r.isFinal) finalText += r[0]!.transcript;
      else interim += r[0]!.transcript;
    }
    handlers.onPartial(finalText + interim);
  };
  rec.onerror = (e) => handlers.onError(e.error);
  rec.onend = () => handlers.onFinal(finalText.trim());
  try {
    rec.start();
  } catch {
    return null;
  }
  return { stop: () => rec.stop(), abort: () => rec.abort() };
}
