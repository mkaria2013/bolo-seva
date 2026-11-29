import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { StatusResponse } from "@/lib/contracts";
import { setServerVoice } from "@/lib/speech";

/**
 * Which speech the server can do, from GET /api/status: Sarvam (or OpenAI)
 * when its key is set, otherwise null and the browser does the speech.
 * The voice switch in lib/speech.ts follows the answer.
 */
export interface ServerSpeech {
  /** The server's speech-to-text provider, or null for the browser's engine. */
  stt: string | null;
  /** The server's text-to-speech provider, or null for the browser's voice. */
  tts: string | null;
  /** The server could not listen after all: use the browser from now on. */
  dropStt: () => void;
}

/** A server provider for a capability, or null when the browser serves it (no key, or no server). */
export function serverProvider(status: StatusResponse | null, capability: "stt" | "tts"): string | null {
  const c = status?.capabilities.find((x) => x.capability === capability);
  if (!c || c.mode === "key_not_set" || !c.active_provider || c.active_provider === "browser") return null;
  return c.active_provider;
}

export function useServerSpeech(): ServerSpeech {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [sttDropped, setSttDropped] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    api.status(ctrl.signal).then(setStatus).catch(() => setStatus(null));
    return () => ctrl.abort();
  }, []);

  const tts = serverProvider(status, "tts");
  useEffect(() => {
    setServerVoice(tts !== null);
    return () => setServerVoice(false);
  }, [tts]);

  return { stt: sttDropped ? null : serverProvider(status, "stt"), tts, dropStt: () => setSttDropped(true) };
}
