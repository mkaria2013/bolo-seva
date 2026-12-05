import { useEffect, useRef, useState, type PointerEvent, type RefObject } from "react";

import { api } from "@/lib/api";
import { createAudioQueue, readAudioChunk, speakInBrowser, type AudioQueue } from "@/lib/audioQueue";
import { recordCall } from "@/lib/callLog";
import type { LanguageCode, TurnResponse } from "@/lib/contracts";
import {
  createAudioContext, createPreRoll, createSegmenter, framesToWav, silenceMsFor, silenceStep, startPcmCapture, type CaptureError, type PcmCapture,
} from "@/lib/pcmCapture";
import { stopSpeaking } from "@/lib/speech";
import {
  createTurnCollector, createVoiceSocket, mustFallBack, newTurnId, stageLatencies, voiceSocketUrl,
  type InflightTurn, type ServerEvent, type TurnMarks, type VoiceSocket,
} from "@/lib/voiceSocket";

/**
 * The microphone over /ws/voice (V-1, V-2). Used by ChatPanel ONLY when the
 * page was opened with `?voice=ws`; without the flag this hook does nothing
 * and the REST microphone works exactly as before.
 *
 * Tap once: the microphone stays open. Each answer ends by itself (lib/vad.ts),
 * goes to the server as PCM, and the reply comes back as text and as audio.
 * While the agent speaks the microphone is closed (half-duplex); a tap
 * interrupts. Tap while it listens to switch it off.
 *
 * Anything that fails (the socket cannot be opened five times, the server has
 * no speech provider, the session is gone) sets `active` to false for good,
 * and ChatPanel uses the REST microphone again. An answer that was on its way
 * at that moment is sent once more over REST with the same turn id, so it is
 * neither lost nor taken twice.
 *
 * NOT VERIFIED WITH A REAL MICROPHONE. The decisions this hook makes come from
 * tested pure functions (lib/voiceSocket.ts, lib/audioQueue.ts,
 * lib/pcmCapture.ts); the wiring to the browser's audio is untested.
 */

export type WsMicProblem = "nosupport" | "denied" | "nospeech" | "paused" | null;

export interface WsMicOptions {
  /** The flag is on, the conversation is live, and the server has a speech provider. */
  enabled: boolean;
  /** A typed answer is on its way over REST: the microphone gives way. */
  busy: boolean;
  lang: LanguageCode;
  /** The live session id (read when needed; it changes with "next customer"). */
  session?: RefObject<string | null>;
  /**
   * One finished turn: what was heard, and the engine's reply. `spoken` is true
   * when this hook speaks the reply itself (the socket's audio), so the caller
   * must not speak it a second time.
   */
  onTurn: (heard: string, res: TurnResponse, spoken: boolean) => void;
}

type Phase = "idle" | "opening" | "listening" | "working" | "speaking";

/** No answer to a turn after this long: give the microphone back. */
const TURN_TIMEOUT_MS = 25_000;
/** No audio for a reply after this long: stop waiting for it. */
const AUDIO_TIMEOUT_MS = 12_000;
const NOTICE_MS = 8000;

interface LiveTurn {
  id: string;
  collector: ReturnType<typeof createTurnCollector>;
  marks: TurnMarks;
  /** The reply's words and language, for the browser's voice when the audio cannot play. */
  reply: { text: string; lang: LanguageCode } | null;
  heardAudio: boolean;
}

/** How long each stage of a turn took, into the call log (lib/callLog.ts). Timings only: never what was said. */
function logStages(marks: TurnMarks, ...stages: string[]): void {
  for (const s of stageLatencies(marks)) {
    if (stages.includes(s.stage)) recordCall({ method: "GET", path: `/ws/voice#${s.stage}`, status: 200, ms: s.ms, by: "backend" });
  }
}

const toBuffer = (pcm: Int16Array): ArrayBuffer => pcm.buffer.slice(pcm.byteOffset, pcm.byteOffset + pcm.byteLength) as ArrayBuffer;

/**
 * The socket is gone and an answer was on its way: transcribe it and run the
 * turn over REST, under the SAME turn id. If the server had already run it,
 * the stored reply comes back; the answer is never taken twice.
 */
async function rescueOverRest(sessionId: string, lang: LanguageCode, inflight: InflightTurn): Promise<{ heard: string; res: TurnResponse } | null> {
  try {
    const wav = new Blob([framesToWav(inflight.frames)], { type: "audio/wav" });
    const stt = await api.speechToText(wav, lang);
    const heard = stt.text?.trim();
    if (stt.useBrowser || !heard) return null;
    const res = await api.turn(sessionId, { text: heard, source: "voice", language_hint: lang, turn_id: inflight.id });
    return { heard, res };
  } catch {
    return null;
  }
}

export function useWsMic(o: WsMicOptions) {
  const [gaveUp, setGaveUp] = useState(false);
  const [listening, setListening] = useState(false);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<WsMicProblem>(null);
  /** True for a few seconds after the socket path was given up, so the desk can say so. */
  const [dropped, setDropped] = useState(false);

  const opts = useRef(o);
  opts.current = o;
  const phase = useRef<Phase>("idle");
  const sock = useRef<VoiceSocket | null>(null);
  const queue = useRef<AudioQueue | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const capture = useRef<PcmCapture | null>(null);
  const segmenter = useRef(createSegmenter());
  const preRoll = useRef(createPreRoll());
  const inUtterance = useRef(false);
  const turn = useRef<LiveTurn | null>(null);
  /** The id of the "are you still there?" line being played, if any. */
  const sayId = useRef<string | null>(null);
  const expect = useRef<string>("free");
  const lastActivity = useRef(0);
  const checkedIn = useRef(false);
  const turnTimer = useRef<number>();
  const audioTimer = useRef<number>();
  const active = o.enabled && !gaveUp;

  // Everything below reads refs and state setters only, so a handler kept from an
  // earlier render still does the right thing.
  const setPhase = (p: Phase) => {
    phase.current = p;
    setListening(p === "listening" || p === "opening");
    setWorking(p === "working");
  };

  const stopCapture = () => {
    capture.current?.stop();
    capture.current = null;
    inUtterance.current = false;
    preRoll.current.take();
  };

  /** Open the microphone for the next answer, if it is still switched on. */
  const listenAgain = () => {
    window.clearTimeout(audioTimer.current);
    if (!capture.current) {
      setPhase("idle");
      return;
    }
    inUtterance.current = false;
    preRoll.current.take();
    segmenter.current.setSilenceMs(silenceMsFor(expect.current));
    segmenter.current.reset();
    lastActivity.current = performance.now();
    setPhase("listening");
  };

  /** The agent's voice for `id` is over (played, spoken by the browser, interrupted or lost). */
  const playbackDone = (id: string) => {
    sock.current?.sendJson({ type: "playback_done", turn_id: id });
    if (sayId.current === id) sayId.current = null;
    if (turn.current?.id === id) turn.current = null;
    if (phase.current === "speaking") listenAgain();
  };

  const giveUp = () => {
    window.clearTimeout(turnTimer.current);
    window.clearTimeout(audioTimer.current);
    const wasInUse = phase.current !== "idle";
    const waiting = phase.current === "working" ? (sock.current?.takeTurn() ?? null) : null;
    const sessionId = opts.current.session?.current ?? null;
    stopCapture();
    queue.current?.stop();
    sock.current?.close();
    sock.current = null;
    turn.current = null;
    setGaveUp(true);
    if (wasInUse) {
      setDropped(true);
      window.setTimeout(() => setDropped(false), NOTICE_MS);
    }
    if (waiting?.ended && sessionId) {
      // The answer on its way goes over REST, under the same turn id. The reply is spoken the usual way.
      setWorking(true);
      phase.current = "idle";
      setListening(false);
      void rescueOverRest(sessionId, opts.current.lang, waiting).then((done) => {
        setWorking(false);
        if (done && opts.current.session?.current === sessionId) opts.current.onTurn(done.heard, done.res, false);
      });
    } else setPhase("idle");
  };

  const failTurn = (why: WsMicProblem) => {
    window.clearTimeout(turnTimer.current);
    const t = turn.current;
    if (t) sock.current?.clearTurn(t.id);
    turn.current = null;
    setProblem(why);
    listenAgain();
  };

  const endUtterance = () => {
    const s = sock.current;
    const id = s?.endTurn();
    inUtterance.current = false;
    if (!s || !id) {
      listenAgain();
      return;
    }
    turn.current = { id, collector: createTurnCollector(id), marks: { captureEnd: performance.now() }, reply: null, heardAudio: false };
    queue.current?.setTurn(id);
    setPhase("working");
    window.clearTimeout(turnTimer.current);
    turnTimer.current = window.setTimeout(() => {
      if (turn.current?.id === id && phase.current === "working") failTurn("nospeech");
    }, TURN_TIMEOUT_MS);
  };

  const onEvent = (e: ServerEvent) => {
    const id = typeof e.data.turn_id === "string" ? e.data.turn_id : null;
    const t = turn.current;
    if (e.event === "error") {
      const code = String(e.data.code ?? "");
      if (mustFallBack(code)) giveUp();
      else if (t && id === t.id && phase.current === "working") failTurn("nospeech");
      return;
    }
    if (e.event === "audio_chunk") {
      const chunk = readAudioChunk(e.data);
      if (!chunk) return;
      if (t && chunk.turn_id === t.id && !chunk.filler && !t.heardAudio) {
        t.heardAudio = true;
        t.marks.firstAudio = performance.now();
        window.clearTimeout(audioTimer.current);
        logStages(t.marks, "first_audio");
      }
      if (sayId.current === chunk.turn_id) window.clearTimeout(audioTimer.current);
      queue.current?.push(chunk); // the queue drops audio of any other turn
      return;
    }
    if (e.event === "speak_in_browser") {
      const text = typeof e.data.text === "string" ? e.data.text : "";
      const lang = (e.data.language as LanguageCode | undefined) ?? opts.current.lang;
      if (!id || (id !== t?.id && id !== sayId.current)) return; // an older turn
      if (e.data.filler === true) {
        if (phase.current === "working") speakInBrowser(text, lang);
        return;
      }
      window.clearTimeout(audioTimer.current);
      speakInBrowser(text, lang, () => playbackDone(id));
      return;
    }
    if (!t || id !== t.id) return;
    if (e.event === "final_transcript") t.marks.transcript = performance.now();
    if (e.event === "agent_text") t.marks.agentText = performance.now();
    const done = t.collector.add(e);
    if (!done) return;
    window.clearTimeout(turnTimer.current);
    sock.current?.clearTurn(t.id);
    t.reply = { text: done.response.agent_text, lang: done.response.language };
    logStages(t.marks, "transcript", "agent_text");
    expect.current = done.expect;
    opts.current.onTurn(done.heard, done.response, true);
    // The reply's audio follows. Until it has played, the microphone stays closed.
    setPhase("speaking");
    window.clearTimeout(audioTimer.current);
    audioTimer.current = window.setTimeout(() => playbackDone(t.id), AUDIO_TIMEOUT_MS);
  };

  const onBlock = (pcm: Int16Array, level: number) => {
    if (phase.current !== "listening") return; // closed while the agent works or speaks
    const s = sock.current;
    if (!s) return;
    const now = performance.now();
    const event = segmenter.current.feed(level, now);
    if (inUtterance.current) s.sendFrame(toBuffer(pcm));
    else {
      preRoll.current.push(pcm);
      if (event !== "started" && event !== "ended") return;
      inUtterance.current = true;
      checkedIn.current = false;
      lastActivity.current = now;
      setProblem(null);
      s.beginTurn();
      for (const block of preRoll.current.take()) s.sendFrame(toBuffer(block)); // the first syllable is in here
    }
    if (event === "ended") endUtterance();
  };

  const handlers = useRef({ onEvent, onBlock, giveUp, playbackDone });
  handlers.current = { onEvent, onBlock, giveUp, playbackDone };

  // The socket lives while the path is in use. It opens before the first tap, so a server
  // that cannot do this is found out early and the REST microphone is already back.
  useEffect(() => {
    if (!active) return;
    const s = createVoiceSocket({
      url: voiceSocketUrl(window.location),
      start: () => {
        const id = opts.current.session?.current;
        return id ? { session_id: id, language_hint: opts.current.lang } : null;
      },
      onEvent: (e) => handlers.current.onEvent(e),
      onGiveUp: () => handlers.current.giveUp(),
    });
    const q = createAudioQueue({
      onDone: (id, played) => {
        const t = turn.current;
        // The audio could not play (autoplay blocked, an unknown format): the browser's voice says it.
        if (!played && t && t.id === id && t.reply) speakInBrowser(t.reply.text, t.reply.lang, () => handlers.current.playbackDone(id));
        else handlers.current.playbackDone(id);
      },
    });
    sock.current = s;
    queue.current = q;
    s.connect();
    return () => {
      window.clearTimeout(turnTimer.current);
      window.clearTimeout(audioTimer.current);
      capture.current?.stop();
      capture.current = null;
      q.stop();
      s.close();
      if (sock.current === s) sock.current = null;
      queue.current = null;
      turn.current = null;
      phase.current = "idle";
      setListening(false);
      void ctx.current?.close().catch(() => undefined);
      ctx.current = null;
    };
  }, [active]);

  // A typed answer goes over REST and its reply is spoken the usual way: the open microphone gives way.
  const busy = o.busy;
  useEffect(() => {
    if (!active || !busy) return;
    if (phase.current !== "listening" && phase.current !== "opening") return;
    capture.current?.stop();
    capture.current = null;
    inUtterance.current = false;
    phase.current = "idle";
    setListening(false);
  }, [active, busy]);

  // V-2: a long silence. Ask once, then pause the microphone. The session is never touched.
  useEffect(() => {
    if (!active || !listening) return;
    const timer = window.setInterval(() => {
      if (phase.current !== "listening" || inUtterance.current) return;
      const step = silenceStep(performance.now() - lastActivity.current, checkedIn.current);
      if (step === "check_in") {
        checkedIn.current = true;
        const id = newTurnId();
        sayId.current = id;
        queue.current?.setTurn(id);
        phase.current = "speaking";
        setListening(false);
        sock.current?.sendJson({ type: "say", key: "still_there", turn_id: id });
        window.clearTimeout(audioTimer.current);
        audioTimer.current = window.setTimeout(() => handlers.current.playbackDone(id), AUDIO_TIMEOUT_MS);
      } else if (step === "pause") {
        capture.current?.stop();
        capture.current = null;
        phase.current = "idle";
        setListening(false);
        setProblem("paused");
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [active, listening]);

  const start = (e: PointerEvent) => {
    const cur = opts.current;
    if (!cur.enabled || !sock.current || cur.busy) return;
    e.preventDefault();
    const p = phase.current;
    if (p === "working" || p === "opening") return;
    if (p === "listening") {
      if (inUtterance.current) endUtterance(); // "done now": do not wait for the pause
      else {
        stopCapture(); // a tap while it listens switches the microphone off
        setPhase("idle");
      }
      return;
    }
    if (p === "speaking") {
      // Barge-in: the agent stops, the customer speaks. The turn itself is already saved.
      queue.current?.stop();
      stopSpeaking();
      sock.current.sendJson({ type: "barge_in" });
      turn.current = null;
      sayId.current = null;
      if (capture.current) {
        listenAgain();
        return;
      }
      setPhase("idle"); // the microphone was off: open it below
    }
    // Idle: open the microphone. The AudioContext is made here, inside the tap (iOS needs that).
    stopSpeaking();
    queue.current?.stop();
    setProblem(null);
    const audio = ctx.current ?? createAudioContext();
    ctx.current = audio;
    if (!audio) {
      setProblem("nosupport");
      return;
    }
    void audio.resume().catch(() => undefined);
    setPhase("opening");
    checkedIn.current = false;
    startPcmCapture(audio, (pcm, level) => handlers.current.onBlock(pcm, level))
      .then((c) => {
        if (phase.current !== "opening" || !sock.current) {
          c.stop(); // the desk closed, or the path was given up, while the microphone opened
          return;
        }
        capture.current = c;
        listenAgain();
      })
      .catch((err: CaptureError) => {
        if (phase.current === "opening") setPhase("idle");
        setProblem(err === "denied" ? "denied" : "nosupport");
      });
  };

  /** Releasing the button does nothing here: the answer ends by itself. */
  const stop = () => undefined;

  return { active, dropped, can: active && !working && !busy, listening, working, partial: "", problem, start, stop };
}
