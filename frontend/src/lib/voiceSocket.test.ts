import { describe, expect, it } from "vitest";

import {
  BACKOFF_MS, MAX_ATTEMPTS, MAX_TURN_BYTES, backoffDelay, createTurnCollector, createVoiceSocket, mustFallBack, newTurnId, parseServerEvent,
  resendPlan, stageLatencies, startMessage, voiceSocketUrl, voiceTransport,
  type InflightTurn, type ServerEvent, type SocketLike, type StartInfo,
} from "@/lib/voiceSocket";

const START: StartInfo = { session_id: "abc123", language_hint: "gu-IN" };

describe("voiceTransport: REST unless asked", () => {
  it("is REST by default", () => {
    expect(voiceTransport("", null, "localhost")).toBe("rest");
    expect(voiceTransport("?kiosk=1", null, "localhost")).toBe("rest");
    expect(voiceTransport("", "rest", "localhost")).toBe("rest");
    expect(voiceTransport("", "yes", "localhost")).toBe("rest");
  });

  it("is the socket with ?voice=ws or the stored flag", () => {
    expect(voiceTransport("?voice=ws", null, "localhost")).toBe("ws");
    expect(voiceTransport("?kiosk=1&voice=ws", null, "desk.example.in")).toBe("ws");
    expect(voiceTransport("", "ws", "localhost")).toBe("ws");
  });

  it("lets the address switch a stored flag off", () => {
    expect(voiceTransport("?voice=rest", "ws", "localhost")).toBe("rest");
    expect(voiceTransport("?voice=", "ws", "localhost")).toBe("rest");
  });

  it("is always REST on Vercel, which has no socket server", () => {
    expect(voiceTransport("?voice=ws", "ws", "bolo-seva.vercel.app")).toBe("rest");
    expect(voiceTransport("?voice=ws", null, "vercel.app")).toBe("rest");
    expect(voiceTransport("?voice=ws", null, "notvercel.app.example.in")).toBe("ws");
  });

  it("builds the socket address from the page's own host", () => {
    expect(voiceSocketUrl({ protocol: "http:", host: "localhost:8080" })).toBe("ws://localhost:8080/ws/voice");
    expect(voiceSocketUrl({ protocol: "https:", host: "desk.example.in" })).toBe("wss://desk.example.in/ws/voice");
  });
});

describe("backoff", () => {
  it("waits 0.5, 1, 2 and 4 seconds, then gives up at the fifth failure", () => {
    expect([1, 2, 3, 4].map(backoffDelay)).toEqual([500, 1000, 2000, 4000]);
    expect(backoffDelay(5)).toBeNull();
    expect(backoffDelay(9)).toBeNull();
    expect(BACKOFF_MS).toHaveLength(MAX_ATTEMPTS - 1);
  });

  it("falls back at once on the errors that mean the socket cannot serve", () => {
    expect(mustFallBack("use_browser_stt")).toBe(true);
    expect(mustFallBack("not_found")).toBe(true);
    for (const code of ["empty_transcript", "no_audio", "turn_in_progress", "internal_error", "audio_too_long", ""]) expect(mustFallBack(code)).toBe(false);
  });
});

describe("turn ids", () => {
  it("uses randomUUID when the browser has it", () => {
    expect(newTurnId({ randomUUID: () => "uuid-1" })).toBe("uuid-1");
  });

  it("makes its own id on an insecure page, short enough for the server", () => {
    const a = newTurnId({});
    const b = newTurnId({
      randomUUID: () => {
        throw new Error("insecure context");
      },
    });
    expect(a).not.toBe(b);
    for (const id of [a, b]) {
      expect(id.length).toBeGreaterThan(8);
      expect(id.length).toBeLessThanOrEqual(64);
    }
  });
});

describe("resendPlan: what goes out when a socket opens", () => {
  const frame = (n: number) => new Uint8Array(n).buffer;

  it("sends nothing before there is a session", () => {
    expect(resendPlan(null, null)).toEqual([]);
  });

  it("sends start and a ping", () => {
    const plan = resendPlan(START, null);
    expect(plan.map((m) => (typeof m === "string" ? JSON.parse(m).type : "frame"))).toEqual(["start", "ping"]);
    expect(JSON.parse(plan[0] as string)).toEqual({ type: "start", session_id: "abc123", language_hint: "gu-IN", tts: true, audio: "pcm16_16k" });
    expect(plan[0]).toBe(startMessage(START));
  });

  it("sends the turn in flight again, with the SAME turn id", () => {
    const inflight: InflightTurn = { id: "turn-7", frames: [frame(4), frame(6)], bytes: 10, ended: true };
    const plan = resendPlan(START, inflight);
    expect(plan.map((m) => (typeof m === "string" ? JSON.parse(m).type : "frame"))).toEqual(["start", "ping", "frame", "frame", "audio_end"]);
    expect(JSON.parse(plan[4] as string)).toEqual({ type: "audio_end", turn_id: "turn-7" });
    expect(plan[2]).toBe(inflight.frames[0]);
  });

  it("does not end an answer the customer is still speaking", () => {
    const plan = resendPlan(START, { id: "turn-8", frames: [frame(4)], bytes: 4, ended: false });
    expect(plan.filter((m) => typeof m === "string" && m.includes("audio_end"))).toEqual([]);
    expect(plan).toHaveLength(3);
  });
});

describe("parseServerEvent", () => {
  it("reads an event and tolerates missing data", () => {
    expect(parseServerEvent('{"event":"pong","data":{"t":1}}')).toEqual({ event: "pong", data: { t: 1 } });
    expect(parseServerEvent('{"event":"pong"}')).toEqual({ event: "pong", data: {} });
  });

  it("gives null for anything else", () => {
    for (const raw of ["not json", "[]", "null", '{"data":{}}', '{"event":5}', new ArrayBuffer(2), undefined]) expect(parseServerEvent(raw)).toBeNull();
  });
});

describe("createTurnCollector: one reply from its events", () => {
  const ev = (event: string, data: Record<string, unknown>, turn_id = "t1"): ServerEvent => ({ event, data: { ...data, turn_id } });
  const progress = { filled: 1, required: 4, skipped: 2 };

  it("builds the same TurnResponse the REST call returns", () => {
    const c = createTurnCollector("t1");
    expect(c.add(ev("provider_used", { stage: "stt", provider: "sarvam", latency_ms: 300 }))).toBeNull();
    expect(c.add(ev("final_transcript", { text: "રમેશભાઈ પટેલ", language: "gu-IN", source: "voice" }))).toBeNull();
    expect(c.add(ev("agent_text", { text: "RAMESHBHAI PATEL. બરાબર?", language: "gu-IN", current_field: "full_name", needs_confirm: true, expect: "yes_no" }))).toBeNull();
    expect(c.add(ev("form_update", { field_id: "full_name", value: "RAMESHBHAI PATEL", source: "voice" }))).toBeNull();
    const done = c.add(ev("state_change", { state: "FILLING", language: "gu-IN", current_field: "full_name", needs_confirm: true, progress }));
    expect(done).toEqual({
      heard: "રમેશભાઈ પટેલ",
      expect: "yes_no",
      response: {
        state: "FILLING",
        language: "gu-IN",
        agent_text: "RAMESHBHAI PATEL. બરાબર?",
        current_field: "full_name",
        form_updates: [{ field_id: "full_name", value: "RAMESHBHAI PATEL", source: "voice" }],
        progress,
        needs_confirm: true,
        error: null,
      },
    });
  });

  it("ignores the events of another turn", () => {
    const c = createTurnCollector("t1");
    c.add(ev("agent_text", { text: "old", language: "gu-IN" }, "t0"));
    expect(c.add(ev("state_change", { state: "FILLING", language: "gu-IN", progress }, "t0"))).toBeNull();
    expect(c.add(ev("state_change", { state: "FILLING", language: "gu-IN", progress }))).toBeNull(); // no agent_text of t1 yet
  });

  it("takes a stored reply (a resend) that has no transcript, and a cleared box", () => {
    const c = createTurnCollector("t1");
    c.add(ev("agent_text", { text: "ફરી કહો", language: "gu-IN", replayed: true, expect: "something new" }));
    c.add(ev("form_update", { field_id: "mobile", value: null, source: "voice" }));
    const done = c.add(ev("state_change", { state: "FILLING", language: "gu-IN", current_field: "mobile", needs_confirm: false, progress }));
    expect(done?.heard).toBe("");
    expect(done?.expect).toBe("free"); // an unknown hint is "free"
    expect(done?.response.form_updates).toEqual([{ field_id: "mobile", value: null, source: "voice" }]);
  });
});

describe("stageLatencies: numbers only", () => {
  it("gives each stage's time since the one before", () => {
    expect(stageLatencies({ captureEnd: 1000, transcript: 1400, agentText: 1650, firstAudio: 2500 })).toEqual([
      { stage: "transcript", ms: 400 },
      { stage: "agent_text", ms: 250 },
      { stage: "first_audio", ms: 850 },
    ]);
  });

  it("skips a stage that did not happen and never goes negative", () => {
    expect(stageLatencies({ captureEnd: 1000 })).toEqual([]);
    expect(stageLatencies({ captureEnd: 1000, agentText: 900 })).toEqual([{ stage: "agent_text", ms: 0 }]);
  });
});

/* ---------- the socket, with a fake WebSocket and a hand-driven clock ---------- */

class FakeSocket implements SocketLike {
  binaryType = "";
  readyState = 0;
  onopen: ((e: unknown) => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: ((e: unknown) => void) | null = null;
  onerror: ((e: unknown) => void) | null = null;
  sent: (string | ArrayBuffer)[] = [];
  send(data: string | ArrayBuffer) {
    this.sent.push(data);
  }
  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.onclose?.({});
  }
  accept() {
    this.readyState = 1;
    this.onopen?.({});
  }
  receive(event: string, data: Record<string, unknown> = {}) {
    this.onmessage?.({ data: JSON.stringify({ event, data }) });
  }
  types() {
    return this.sent.map((m) => (typeof m === "string" ? (JSON.parse(m).type as string) : "frame"));
  }
}

function harness(start: () => StartInfo | null = () => START) {
  const sockets: FakeSocket[] = [];
  const pending: { fn: () => void; ms: number; handle: number }[] = [];
  const waits: number[] = [];
  const events: ServerEvent[] = [];
  let handle = 0;
  let gaveUp = 0;
  const socket = createVoiceSocket({
    url: "ws://test/ws/voice",
    start,
    onEvent: (e) => events.push(e),
    onGiveUp: () => {
      gaveUp += 1;
    },
    open: () => {
      const s = new FakeSocket();
      sockets.push(s);
      return s;
    },
    timers: {
      set: (fn, ms) => {
        handle += 1;
        pending.push({ fn, ms, handle });
        return handle;
      },
      clear: (h) => {
        const i = pending.findIndex((p) => p.handle === h);
        if (i >= 0) pending.splice(i, 1);
      },
    },
  });
  /** Run the retry timer (the only timer under 5 s) and note how long it waited. */
  const retry = () => {
    const i = pending.findIndex((p) => p.ms < 5000);
    if (i < 0) return false;
    const [p] = pending.splice(i, 1);
    waits.push(p!.ms);
    p!.fn();
    return true;
  };
  return { socket, sockets, waits, events, retry, gaveUp: () => gaveUp, last: () => sockets[sockets.length - 1]! };
}

describe("createVoiceSocket", () => {
  const pcm = (n: number) => new Int16Array(n).buffer;

  it("sends start and a ping when it opens", () => {
    const h = harness();
    h.socket.connect();
    expect(h.socket.isOpen).toBe(false);
    h.last().accept();
    expect(h.socket.isOpen).toBe(true);
    expect(h.last().types()).toEqual(["start", "ping"]);
    expect(h.last().binaryType).toBe("arraybuffer");
  });

  it("streams an answer and ends it with a fresh turn id each time", () => {
    const h = harness();
    h.socket.connect();
    h.last().accept();
    const first = h.socket.beginTurn();
    h.socket.sendFrame(pcm(160));
    h.socket.sendFrame(pcm(160));
    expect(h.socket.endTurn()).toBe(first);
    expect(h.last().types()).toEqual(["start", "ping", "frame", "frame", "audio_end"]);
    expect(JSON.parse(h.last().sent[4] as string)).toEqual({ type: "audio_end", turn_id: first });
    h.socket.clearTurn(first);
    expect(h.socket.beginTurn()).not.toBe(first);
  });

  it("after a reconnect, resends start and the turn in flight with the SAME turn id", () => {
    const h = harness();
    h.socket.connect();
    h.last().accept();
    const id = h.socket.beginTurn();
    h.socket.sendFrame(pcm(160));
    h.socket.endTurn();
    h.last().close(); // the network dropped before the reply
    expect(h.retry()).toBe(true);
    expect(h.waits).toEqual([500]);
    expect(h.sockets).toHaveLength(2);
    h.last().accept();
    expect(h.last().types()).toEqual(["start", "ping", "frame", "audio_end"]);
    expect(JSON.parse(h.last().sent[3] as string)).toEqual({ type: "audio_end", turn_id: id });
  });

  it("does not resend a turn the server already answered", () => {
    const h = harness();
    h.socket.connect();
    h.last().accept();
    const id = h.socket.beginTurn();
    h.socket.sendFrame(pcm(160));
    h.socket.endTurn();
    h.socket.clearTurn(id);
    h.last().close();
    h.retry();
    h.last().accept();
    expect(h.last().types()).toEqual(["start", "ping"]);
  });

  it("keeps an answer spoken while the socket was down, and sends it when it is back", () => {
    const h = harness();
    h.socket.connect(); // still connecting
    const id = h.socket.beginTurn();
    h.socket.sendFrame(pcm(160));
    h.socket.endTurn();
    expect(h.last().sent).toEqual([]);
    h.last().accept();
    expect(h.last().types()).toEqual(["start", "ping", "frame", "audio_end"]);
    expect(JSON.parse(h.last().sent[3] as string).turn_id).toBe(id);
  });

  it("gives up after five failures in a row: 0.5, 1, 2, 4 s between them", () => {
    const h = harness();
    h.socket.connect();
    h.last().close(); // 1
    for (let i = 0; i < 4; i++) {
      expect(h.gaveUp()).toBe(0);
      expect(h.retry()).toBe(true);
      h.last().close(); // 2..5
    }
    expect(h.waits).toEqual([500, 1000, 2000, 4000]);
    expect(h.sockets).toHaveLength(5);
    expect(h.gaveUp()).toBe(1);
    expect(h.retry()).toBe(false); // no sixth attempt
  });

  it("counts an error and its close as one failure", () => {
    const h = harness();
    h.socket.connect();
    h.last().onerror?.({});
    expect(h.retry()).toBe(true);
    expect(h.waits).toEqual([500]);
  });

  it("starts the count again once the server has answered", () => {
    const h = harness();
    h.socket.connect();
    h.last().close();
    h.retry();
    h.last().close();
    h.retry();
    h.last().accept();
    h.last().receive("pong");
    expect(h.events).toEqual([{ event: "pong", data: {} }]);
    h.last().close();
    h.retry();
    expect(h.waits).toEqual([500, 1000, 500]);
  });

  it("does not reconnect after close()", () => {
    const h = harness();
    h.socket.connect();
    h.last().accept();
    h.socket.close();
    expect(h.retry()).toBe(false);
    expect(h.gaveUp()).toBe(0);
  });

  it("sends start again when the language or the session changed", () => {
    let info: StartInfo = START;
    const h = harness(() => info);
    h.socket.connect();
    h.last().accept();
    h.socket.ensureStart();
    expect(h.last().types()).toEqual(["start", "ping"]);
    info = { session_id: "abc123", language_hint: "hi-IN" };
    h.socket.beginTurn();
    expect(h.last().types()).toEqual(["start", "ping", "start"]);
    expect(JSON.parse(h.last().sent[2] as string).language_hint).toBe("hi-IN");
  });

  it("drops control messages while the socket is down, and audio over 30 seconds", () => {
    const h = harness();
    h.socket.connect();
    h.socket.sendJson({ type: "barge_in" });
    h.last().accept();
    expect(h.last().types()).toEqual(["start", "ping"]);
    h.socket.beginTurn();
    h.socket.sendFrame(new ArrayBuffer(MAX_TURN_BYTES));
    h.socket.sendFrame(new ArrayBuffer(2));
    expect(h.last().types()).toEqual(["start", "ping", "frame"]);
  });

  it("hands over the turn in flight for the REST fallback", () => {
    const h = harness();
    h.socket.connect();
    h.last().accept();
    const id = h.socket.beginTurn();
    h.socket.sendFrame(pcm(160));
    h.socket.endTurn();
    const taken = h.socket.takeTurn();
    expect(taken).toMatchObject({ id, ended: true, bytes: 320 });
    expect(h.socket.takeTurn()).toBeNull();
  });
});
