import type { AgentState, FieldValue, FormUpdate, LanguageCode, Progress, TurnResponse } from "@/lib/contracts";

/**
 * The client of /ws/voice (V-1): one socket for a conversation, the microphone
 * going up as 16 kHz PCM16 and the agent's voice coming down in chunks.
 * The protocol is in backend/app/ws/voice.py.
 *
 * This path is opt-in (`?voice=ws`). When it fails, the desk goes back to the
 * REST microphone, which is the default and is not touched by this file.
 *
 * The decisions (which transport, the retry schedule, what is sent again after
 * a reconnect, how a reply is put together) are pure functions and are
 * unit-tested. The socket itself sits behind `SocketLike`, so the reconnect
 * logic is tested with a fake socket too.
 */

/* ---------- which transport ---------- */

export type VoiceTransport = "ws" | "rest";
export const VOICE_FLAG_KEY = "bolo-seva.voice";

/**
 * The voice transport for this page. REST unless asked: `?voice=ws` in the
 * address, or localStorage["bolo-seva.voice"] = "ws". `?voice=rest` wins over
 * the stored value. A static host (Vercel) has no socket server: always REST.
 */
export function voiceTransport(search: string, stored: string | null, hostname: string): VoiceTransport {
  if (/(^|\.)vercel\.app$/i.test(hostname)) return "rest";
  const asked = new URLSearchParams(search).get("voice");
  if (asked === "ws") return "ws";
  if (asked !== null) return "rest";
  return stored === "ws" ? "ws" : "rest";
}

/** Read the flag from the page. Any failure (no window, storage blocked) means REST. */
export function readVoiceTransport(): VoiceTransport {
  if (typeof window === "undefined" || typeof WebSocket === "undefined") return "rest";
  let stored: string | null = null;
  try {
    stored = window.localStorage.getItem(VOICE_FLAG_KEY);
  } catch {
    stored = null;
  }
  try {
    return voiceTransport(window.location.search, stored, window.location.hostname);
  } catch {
    return "rest";
  }
}

/** ws:// or wss:// on the page's own host: nginx and the dev server proxy /ws to the backend. */
export function voiceSocketUrl(loc: { protocol: string; host: string }): string {
  return `${loc.protocol === "https:" ? "wss" : "ws"}://${loc.host}/ws/voice`;
}

/* ---------- retry ---------- */

/** The wait before the next attempt, after 1, 2, 3 and 4 failures in a row. */
export const BACKOFF_MS = [500, 1000, 2000, 4000] as const;
export const MAX_ATTEMPTS = 5;

/** How long to wait after `failures` failed attempts in a row, or null: give up, use REST. */
export function backoffDelay(failures: number): number | null {
  if (failures < 1) return 0;
  if (failures >= MAX_ATTEMPTS) return null;
  return BACKOFF_MS[failures - 1] ?? null;
}

/** Error codes that mean this socket cannot serve the conversation: go back to REST. */
export function mustFallBack(code: string): boolean {
  return code === "use_browser_stt" || code === "not_found";
}

/* ---------- turn ids ---------- */

/** A fresh id for one turn. The server keeps the reply under it, so a resend is not a second answer. */
export function newTurnId(random: { randomUUID?: () => string } | undefined = globalThis.crypto): string {
  try {
    if (random?.randomUUID) return random.randomUUID();
  } catch {
    /* an insecure page has no randomUUID: fall through */
  }
  const part = () => Math.floor(Math.random() * 0x1_0000_0000).toString(16).padStart(8, "0");
  return `t-${Date.now().toString(36)}-${part()}${part()}`;
}

/* ---------- messages ---------- */

export interface StartInfo {
  session_id: string;
  language_hint: LanguageCode;
}

/** What the agent waits for next (backend app/ws/hints.py). */
export type ExpectKind = "digits" | "name" | "address" | "yes_no" | "free";

export interface ServerEvent {
  event: string;
  data: Record<string, unknown>;
}

/** One message from the server, or null when it is not one of ours. */
export function parseServerEvent(raw: unknown): ServerEvent | null {
  if (typeof raw !== "string") return null;
  let msg: unknown;
  try {
    msg = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof msg !== "object" || msg === null) return null;
  const { event, data } = msg as { event?: unknown; data?: unknown };
  if (typeof event !== "string") return null;
  return { event, data: typeof data === "object" && data !== null ? (data as Record<string, unknown>) : {} };
}

export const startMessage = (info: StartInfo): string =>
  JSON.stringify({ type: "start", session_id: info.session_id, language_hint: info.language_hint, tts: true, audio: "pcm16_16k" });

/** The turn the client is waiting for: its audio is kept until the server answered it. */
export interface InflightTurn {
  id: string;
  frames: ArrayBuffer[];
  bytes: number;
  /** The customer finished speaking: `audio_end` was (or will be) sent. */
  ended: boolean;
}

/** 30 seconds of 16 kHz PCM16: the server's limit for one turn. */
export const MAX_TURN_BYTES = 30 * 16_000 * 2;

/**
 * Everything to send when a socket opens, in order: `start`, a ping (its pong
 * proves the server is there), and the turn in flight again with the SAME id.
 * The server answers a repeated id with the stored reply, so the customer's
 * answer is never taken twice.
 */
export function resendPlan(start: StartInfo | null, inflight: InflightTurn | null): (string | ArrayBuffer)[] {
  if (!start) return [];
  const out: (string | ArrayBuffer)[] = [startMessage(start), JSON.stringify({ type: "ping" })];
  if (inflight) {
    out.push(...inflight.frames);
    if (inflight.ended) out.push(JSON.stringify({ type: "audio_end", turn_id: inflight.id }));
  }
  return out;
}

/* ---------- a reply, put together from its events ---------- */

export interface CollectedTurn {
  /** What the server heard. Empty when the reply was a stored one (a resend). */
  heard: string;
  response: TurnResponse;
  expect: ExpectKind;
}

const EXPECT: readonly string[] = ["digits", "name", "address", "yes_no", "free"];

/**
 * Collects the events of one turn. `add` returns the finished turn at
 * `state_change`, and null before. Events of another turn are ignored.
 */
export function createTurnCollector(turnId: string) {
  let heard = "";
  let agent: Record<string, unknown> | null = null;
  const updates: FormUpdate[] = [];
  return {
    add(e: ServerEvent): CollectedTurn | null {
      if (e.data.turn_id !== turnId) return null;
      if (e.event === "final_transcript") heard = typeof e.data.text === "string" ? e.data.text : "";
      else if (e.event === "agent_text") agent = e.data;
      else if (e.event === "form_update" && typeof e.data.field_id === "string") {
        updates.push({ field_id: e.data.field_id, value: (e.data.value ?? null) as FieldValue, source: String(e.data.source ?? "voice") });
      } else if (e.event === "state_change" && agent) {
        const expect = typeof agent.expect === "string" && EXPECT.includes(agent.expect) ? (agent.expect as ExpectKind) : "free";
        return {
          heard,
          expect,
          response: {
            state: e.data.state as AgentState,
            language: e.data.language as LanguageCode,
            agent_text: String(agent.text ?? ""),
            current_field: (e.data.current_field as string | null | undefined) ?? null,
            form_updates: updates,
            progress: e.data.progress as Progress,
            needs_confirm: e.data.needs_confirm === true,
            error: null,
          },
        };
      }
      return null;
    },
  };
}

/* ---------- latency, numbers only ---------- */

export interface TurnMarks {
  /** The customer stopped speaking (`audio_end` sent). */
  captureEnd: number;
  transcript?: number;
  agentText?: number;
  firstAudio?: number;
}

/** Each stage's time since the one before it, in ms. Never any content. */
export function stageLatencies(m: TurnMarks): { stage: "transcript" | "agent_text" | "first_audio"; ms: number }[] {
  const out: { stage: "transcript" | "agent_text" | "first_audio"; ms: number }[] = [];
  const ms = (from: number, to: number) => Math.max(0, Math.round(to - from));
  if (m.transcript !== undefined) out.push({ stage: "transcript", ms: ms(m.captureEnd, m.transcript) });
  if (m.agentText !== undefined) out.push({ stage: "agent_text", ms: ms(m.transcript ?? m.captureEnd, m.agentText) });
  if (m.firstAudio !== undefined) out.push({ stage: "first_audio", ms: ms(m.agentText ?? m.captureEnd, m.firstAudio) });
  return out;
}

/* ---------- the socket ---------- */

/** The part of WebSocket this client uses. A test passes a fake. */
export interface SocketLike {
  binaryType: string;
  readonly readyState: number;
  onopen: ((e: unknown) => void) | null;
  onmessage: ((e: { data: unknown }) => void) | null;
  onclose: ((e: unknown) => void) | null;
  onerror: ((e: unknown) => void) | null;
  send(data: string | ArrayBuffer): void;
  close(): void;
}

export interface Timers {
  set: (fn: () => void, ms: number) => unknown;
  clear: (handle: unknown) => void;
}

const OPEN = 1;
const CONNECT_TIMEOUT_MS = 6000;
const PING_EVERY_MS = 25_000;

export interface VoiceSocketOptions {
  url: string;
  /** The session and language now, or null when there is no session yet. */
  start: () => StartInfo | null;
  onEvent: (e: ServerEvent) => void;
  /** Five attempts failed: the caller goes back to the REST microphone. */
  onGiveUp: () => void;
  open?: (url: string) => SocketLike;
  timers?: Timers;
}

export interface VoiceSocket {
  connect(): void;
  /** True while the socket is open. */
  readonly isOpen: boolean;
  /** Send `start` again when the session or the language changed. Call between turns only. */
  ensureStart(): void;
  /** A new utterance begins: a fresh turn id. Its frames are kept until `clearTurn`. */
  beginTurn(): string;
  sendFrame(pcm: ArrayBuffer): void;
  /** The customer stopped speaking. Returns the turn id. */
  endTurn(): string | null;
  /** The server answered this turn (or refused it): forget its audio. */
  clearTurn(id: string): void;
  /** Hand over the turn in flight (to send it another way) and forget it here. */
  takeTurn(): InflightTurn | null;
  /** A control message (barge_in, playback_done, say). Dropped while the socket is down. */
  sendJson(msg: Record<string, unknown>): void;
  close(): void;
}

export function createVoiceSocket(o: VoiceSocketOptions): VoiceSocket {
  const open = o.open ?? ((url: string) => new WebSocket(url) as unknown as SocketLike);
  const timers: Timers = o.timers ?? {
    set: (fn, ms) => globalThis.setTimeout(fn, ms),
    clear: (h) => globalThis.clearTimeout(h as ReturnType<typeof setTimeout>),
  };
  let ws: SocketLike | null = null;
  let failures = 0;
  let closedByUs = false;
  let gaveUp = false;
  let started: StartInfo | null = null;
  let inflight: InflightTurn | null = null;
  let retry: unknown = null;
  let connectTimer: unknown = null;
  let pingTimer: unknown = null;

  const isOpen = () => ws !== null && ws.readyState === OPEN;
  const raw = (data: string | ArrayBuffer) => {
    if (!isOpen()) return;
    try {
      ws!.send(data);
    } catch {
      /* the close handler deals with a dead socket */
    }
  };
  const ping = () => {
    raw(JSON.stringify({ type: "ping" }));
    pingTimer = timers.set(ping, PING_EVERY_MS);
  };

  const connect = () => {
    if (closedByUs || gaveUp) return;
    retry = null;
    let dead = false;
    let sock: SocketLike;
    const lost = () => {
      if (dead) return; // error and close can both arrive
      dead = true;
      timers.clear(connectTimer);
      timers.clear(pingTimer);
      if (ws === sock) ws = null;
      started = null;
      if (closedByUs || gaveUp) return;
      failures += 1;
      const wait = backoffDelay(failures);
      if (wait === null) {
        gaveUp = true;
        o.onGiveUp();
      } else retry = timers.set(connect, wait);
    };
    try {
      sock = open(o.url);
    } catch {
      sock = null as unknown as SocketLike;
      lost();
      return;
    }
    ws = sock;
    sock.binaryType = "arraybuffer";
    connectTimer = timers.set(() => {
      try {
        sock.close();
      } catch {
        /* already closed */
      }
      lost();
    }, CONNECT_TIMEOUT_MS);
    sock.onopen = () => {
      timers.clear(connectTimer);
      started = o.start();
      for (const m of resendPlan(started, inflight)) raw(m);
      pingTimer = timers.set(ping, PING_EVERY_MS);
    };
    sock.onmessage = (e) => {
      const event = parseServerEvent(e.data);
      if (!event) return;
      failures = 0; // the server answered: this connection works
      o.onEvent(event);
    };
    sock.onclose = lost;
    sock.onerror = () => {
      try {
        sock.close();
      } catch {
        /* already closed */
      }
      lost();
    };
  };

  const ensureStart = () => {
    const now = o.start();
    if (!now || !isOpen()) return;
    if (started && started.session_id === now.session_id && started.language_hint === now.language_hint) return;
    started = now;
    raw(startMessage(now));
  };

  return {
    connect,
    get isOpen() {
      return isOpen();
    },
    ensureStart,
    beginTurn() {
      ensureStart();
      inflight = { id: newTurnId(), frames: [], bytes: 0, ended: false };
      return inflight.id;
    },
    sendFrame(pcm) {
      if (!inflight || inflight.ended || inflight.bytes + pcm.byteLength > MAX_TURN_BYTES) return;
      inflight.frames.push(pcm);
      inflight.bytes += pcm.byteLength;
      raw(pcm);
    },
    endTurn() {
      if (!inflight || inflight.ended) return inflight?.id ?? null;
      inflight.ended = true;
      raw(JSON.stringify({ type: "audio_end", turn_id: inflight.id }));
      return inflight.id;
    },
    clearTurn(id) {
      if (inflight?.id === id) inflight = null;
    },
    takeTurn() {
      const turn = inflight;
      inflight = null;
      return turn;
    },
    sendJson(msg) {
      raw(JSON.stringify(msg));
    },
    close() {
      closedByUs = true;
      timers.clear(retry);
      timers.clear(connectTimer);
      timers.clear(pingTimer);
      inflight = null;
      try {
        ws?.close();
      } catch {
        /* already closed */
      }
      ws = null;
    },
  };
}
